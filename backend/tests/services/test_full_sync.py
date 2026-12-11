from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session
from sqlalchemy.sql import ClauseElement

from app.core.config import Settings
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.db.models.sync_state import SyncState
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import (
    GoogleDocsDocument,
    GoogleDriveChange,
    GoogleDriveFile,
    GoogleDriveFolder,
)
from app.services.auth.credentials import GoogleCredentialError
from app.services.document_processing.chunking import FixedTokenChunker
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.google_connections import GoogleDriveDocumentsResult
from app.services.ingestion.document_ingestion import DocumentIngestionResult
from app.services.synchronization import full_sync
from app.services.synchronization.full_sync import (
    COMPLETED,
    FAILED,
    PARTIALLY_FAILED,
    SyncAlreadyRunningError,
    create_sync_run,
    run_initial_sync,
)
from app.services.synchronization.prefetch import PrefetchedDocument


class FakeSession:
    def __init__(self, scalar_values: list[object]) -> None:
        self.scalar_values = scalar_values
        self.commits = 0
        self.rollbacks = 0
        self.added: list[object] = []
        self.executed: list[str] = []
        self.parameters: list[dict[str, object]] = []
        self.rows_deleted = 0

    def execute(self, statement: ClauseElement) -> SimpleNamespace:
        self.executed.append(str(statement))
        self.parameters.append(statement.compile().params)
        return SimpleNamespace(rowcount=self.rows_deleted)

    def scalar(self, _statement: object) -> object:
        return self.scalar_values.pop(0)

    def add(self, value: object) -> None:
        self.added.append(value)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


@pytest.fixture(autouse=True)
def no_change_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests off the real Drive token call; token tests override this."""
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: None)
    monkeypatch.setattr(full_sync, "cached_google_drive_folders", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(full_sync, "list_picked_documents", lambda *_args: [])
    # Settings() reads the environment: process one by one unless a test opts in.
    monkeypatch.setenv("SYNC_CONCURRENCY", "1")


class FakeProvider:
    model = "test-model"
    dimensions = 2


def _connection() -> GoogleConnection:
    return GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="account",
        email="user@example.com",
        scopes=[],
    )


def _file(document_id: str, modified_at: datetime | None = None) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=document_id,
        name=document_id,
        mime_type="application/vnd.google-apps.document",
        parents=("folder",),
        created_at=None,
        modified_at=modified_at,
        web_url=f"https://docs.google.com/document/d/{document_id}/edit",
    )


def _config() -> ProcessingPlan:
    return ProcessingPlan(
        id=UUID(int=10),
        name="fixed-500-50",
        chunking_method=ChunkingMethod(
            id=UUID(int=11),
            name="fixed-500-50",
            method="fixed_tokens",
            chunk_size=500,
            chunk_overlap=50,
        ),
        embedding_method=EmbeddingMethod(
            id=UUID(int=12), name="test-model", model="test-model", dimensions=2
        ),
    )


def test_new_sync_run_serializes_start_and_rejects_an_active_run() -> None:
    active_run = SyncRun(
        user_id=uuid4(),
        status="running",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
        updated_at=datetime.now(UTC),
    )
    session = FakeSession([object(), active_run])

    with pytest.raises(SyncAlreadyRunningError, match="already in progress"):
        create_sync_run(cast(Session, session), uuid4())

    assert session.commits == 0


def test_new_sync_run_replaces_a_run_interrupted_by_a_restart() -> None:
    stale_run = SyncRun(
        user_id=uuid4(),
        status="running",
        sync_type="initial",
        documents_discovered=5,
        documents_ingested=2,
        documents_indexed=2,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
        updated_at=datetime.now(UTC) - timedelta(minutes=16),
    )
    session = FakeSession([object(), stale_run])

    run = create_sync_run(cast(Session, session), uuid4())

    assert stale_run.status == FAILED
    assert stale_run.error_message == "The synchronization run was interrupted"
    assert run.status == "pending"
    assert session.commits == 1


def test_initial_sync_tracks_document_progress_and_partial_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    first = _file("doc-1")
    second = _file("doc-2")
    document = Document(
        id=UUID(int=20),
        user_id=connection.user_id,
        google_file_id="doc-1",
        indexed_at=datetime.now(UTC),
        content_hash="hash-1",
    )
    content = DocumentContent(
        document_id=document.id,
        content="one two",
        content_hash="hash-1",
        extracted_at=datetime.now(UTC),
    )
    session = FakeSession([document, content])
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )

    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(
        full_sync,
        "list_selected_folders",
        lambda *_args: [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)],
    )
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((first, second), complete=True, other_files=3),
    )
    monkeypatch.setattr(full_sync, "get_active_processing_plan", lambda _session: _config())
    monkeypatch.setattr(full_sync, "_chunker_for", lambda _config: object())
    monkeypatch.setattr(full_sync, "_unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        full_sync,
        "ingest_google_document",
        lambda _session, _settings, _connection, drive_file, _folders: DocumentIngestionResult(
            drive_file.id,
            "succeeded" if drive_file.id == "doc-1" else "failed",
            None if drive_file.id == "doc-1" else "transient",
        ),
    )
    monkeypatch.setattr(full_sync, "create_document_chunk_set", lambda *_args: (None, ()))

    result = run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert result.status == PARTIALLY_FAILED
    assert result.files_unsupported == 3
    assert result.documents_discovered == 2
    assert result.documents_ingested == 1
    assert result.documents_indexed == 1
    assert result.documents_skipped == 0
    assert result.documents_deleted == 0
    assert result.documents_failed == 1
    assert result.completed_at is not None
    [failure] = [item for item in session.added if isinstance(item, SyncRunFailure)]
    assert (failure.google_file_id, failure.stage, failure.reason) == (
        "doc-2",
        "ingestion",
        "transient",
    )
    assert session.commits >= 5


def _sync_one(drive_file: GoogleDriveFile, session: FakeSession) -> full_sync.DocumentSyncResult:
    return full_sync._sync_document(
        cast(Session, session),
        Settings(),
        _connection(),
        drive_file,
        {},
        _config(),
        cast(FixedTokenChunker, object()),
        cast(EmbeddingProvider, FakeProvider()),
    )


def test_document_ingestion_failure_logs_which_document_and_why(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(full_sync, "_unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        full_sync,
        "ingest_google_document",
        lambda *_args: DocumentIngestionResult("doc-2", "failed", "rate_limit"),
    )

    drive_file = replace(_file("doc-2"), name="Salary review 2026")

    result = _sync_one(drive_file, FakeSession([]))

    assert result == full_sync.DocumentSyncResult("failed", stage="ingestion", reason="rate_limit")
    assert "Document doc-2 failed ingestion: rate_limit" in caplog.text
    assert "Salary review" not in caplog.text  # titles are private


def test_document_indexing_crash_logs_traceback_and_rolls_back(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    document = Document(id=UUID(int=20), google_file_id="doc-3")
    content = DocumentContent(document_id=document.id, content="text", content_hash="hash")
    session = FakeSession([document, content])
    monkeypatch.setattr(full_sync, "_unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        full_sync,
        "ingest_google_document",
        lambda *_args: DocumentIngestionResult("doc-3", "succeeded"),
    )

    def explode(*_args: object) -> None:
        raise RuntimeError("embedding service exploded")

    monkeypatch.setattr(full_sync, "create_document_chunk_set", explode)

    result = _sync_one(replace(_file("doc-3"), name="Salary review 2026"), session)

    # Unknown errors get a generic code; their text stays in the log only.
    assert result == full_sync.DocumentSyncResult(
        "failed", ingested=True, stage="indexing", reason="unexpected"
    )
    assert session.rollbacks == 1
    assert "Document doc-3 failed indexing" in caplog.text
    assert "Salary review" not in caplog.text  # titles are private
    assert "embedding service exploded" in caplog.text


def test_initial_sync_completes_empty_baseline_without_processing_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([])
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )

    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(full_sync, "list_selected_folders", lambda *_args: [])
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((), complete=True),
    )

    result = run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert result.status == COMPLETED
    assert result.files_unsupported == 0
    assert result.documents_discovered == 0
    assert result.documents_failed == 0
    assert session.rollbacks == 0


def test_initial_sync_lists_folders_once_and_passes_them_to_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([])
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    listings: list[object] = []
    received: list[object] = []

    def list_folders(*_args: object, refresh: bool = False) -> tuple[GoogleDriveFolder, ...]:
        listings.append(refresh)
        return (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),)

    def discover(*args: object) -> GoogleDriveDocumentsResult:
        received.append(args[4])
        return GoogleDriveDocumentsResult((), complete=True)

    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(
        full_sync,
        "list_selected_folders",
        lambda *_args: [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)],
    )
    monkeypatch.setattr(full_sync, "cached_google_drive_folders", list_folders)
    monkeypatch.setattr(full_sync, "discover_selected_google_docs", discover)

    result = run_initial_sync(
        cast(Session, session), Settings(), connection, cast(EmbeddingProvider, FakeProvider())
    )

    assert result.status == COMPLETED
    # Once, and fresh: a full sync must see new and moved folders.
    assert listings == [True]
    assert received == [{"sub": ("folder",)}]


def test_initial_sync_updates_metadata_of_a_moved_document_without_reindexing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([])
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(
        full_sync,
        "list_selected_folders",
        lambda *_args: [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)],
    )
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((_file("doc-1"),), complete=True),
    )
    monkeypatch.setattr(full_sync, "get_active_processing_plan", lambda _session: _config())
    monkeypatch.setattr(full_sync, "_chunker_for", lambda _config: object())
    # Same content (unchanged modified time) but renamed and moved to another subfolder.
    stored = Document(
        user_id=connection.user_id,
        google_file_id="doc-1",
        title="Old title",
        parent_folder_ids=["old-folder"],
    )
    monkeypatch.setattr(full_sync, "_unchanged_indexed_document", lambda *_args: stored)

    result = run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert result.status == COMPLETED
    assert result.documents_skipped == 1
    assert result.documents_ingested == 0
    assert result.documents_indexed == 0
    assert stored.title == "doc-1"
    assert stored.parent_folder_ids == ["folder"]
    # A complete listing removes indexed documents it no longer found.
    [cleanup] = session.executed
    assert cleanup.startswith("DELETE FROM documents")
    assert "NOT IN" in cleanup


def test_initial_sync_records_fatal_configuration_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([])
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(full_sync, "list_selected_folders", lambda *_args: [])
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((_file("doc-1"),), complete=True),
    )
    monkeypatch.setattr(
        full_sync,
        "get_active_processing_plan",
        lambda _session: (_ for _ in ()).throw(ValueError("configuration unavailable")),
    )

    result = run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert result.status == FAILED
    assert result.error_message == "The synchronization run could not be completed"
    assert "configuration unavailable" not in (result.error_message or "")


def _empty_sync(
    monkeypatch: pytest.MonkeyPatch,
    session: FakeSession,
    connection: GoogleConnection,
    *,
    complete: bool = True,
) -> SyncRun:
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(full_sync, "list_selected_folders", lambda *_args: [])
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((), complete=complete),
    )
    return run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
    )


def test_completed_sync_saves_the_change_token_for_incremental_syncs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([None])  # no sync state yet
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "token-42")

    result = _empty_sync(monkeypatch, session, connection)

    assert result.status == COMPLETED
    [state] = [item for item in session.added if isinstance(item, SyncState)]
    assert state.change_page_token == "token-42"
    assert state.google_connection_id == connection.id
    assert state.user_id == connection.user_id
    assert state.last_synced_at is not None


def test_completed_sync_replaces_an_older_change_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    state = SyncState(
        user_id=connection.user_id, google_connection_id=connection.id, change_page_token="old"
    )
    session = FakeSession([state])
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "new")

    _empty_sync(monkeypatch, session, connection)

    assert state.change_page_token == "new"
    assert session.added == []


def test_partial_sync_keeps_the_previous_change_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    session = FakeSession([])  # a state lookup would fail: nothing may be saved
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "token-42")

    result = _empty_sync(monkeypatch, session, connection, complete=False)

    assert result.status == PARTIALLY_FAILED
    assert session.added == []
    # An incomplete listing must never delete indexed documents.
    assert session.executed == []


def test_sync_still_completes_when_the_change_token_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    connection = _connection()
    session = FakeSession([])

    def unavailable(*_args: object) -> str:
        raise GoogleApiError("Google API request failed", kind="transient")

    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", unavailable)

    result = _empty_sync(monkeypatch, session, connection)

    assert result.status == COMPLETED
    assert session.added == []
    assert "Could not fetch the Drive change token: GoogleApiError" in caplog.text


def _incremental_setup(
    monkeypatch: pytest.MonkeyPatch,
    changes: tuple[GoogleDriveChange, ...] | Exception,
    processed: list[str],
    *,
    fail: set[str] = frozenset(),  # type: ignore[assignment]
    fail_reason: str | None = None,
) -> tuple[GoogleConnection, SyncRun, SyncState]:
    connection = _connection()
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    state = SyncState(
        user_id=connection.user_id, google_connection_id=connection.id, change_page_token="old"
    )

    def list_changes(*_args: object) -> tuple[tuple[GoogleDriveChange, ...], str]:
        if isinstance(changes, Exception):
            raise changes
        return changes, "new"

    def sync_document(*args: object) -> full_sync.DocumentSyncResult:
        drive_file = cast(GoogleDriveFile, args[3])
        processed.append(drive_file.id)
        if drive_file.id in fail:
            return full_sync.DocumentSyncResult("failed", reason=fail_reason)
        return full_sync.DocumentSyncResult("indexed", ingested=True)

    monkeypatch.setattr(full_sync, "list_all_drive_changes", list_changes)
    monkeypatch.setattr(full_sync, "_previous_unsupported_count", lambda *_args: 0)
    monkeypatch.setattr(
        full_sync,
        "list_selected_folders",
        lambda *_args: [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)],
    )
    monkeypatch.setattr(
        full_sync,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),),
    )
    monkeypatch.setattr(full_sync, "get_active_processing_plan", lambda _session: _config())
    monkeypatch.setattr(full_sync, "_chunker_for", lambda _plan: object())
    monkeypatch.setattr(full_sync, "_sync_document", sync_document)
    return connection, run, state


def _outside(document_id: str) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=document_id,
        name=document_id,
        mime_type="application/vnd.google-apps.document",
        parents=("elsewhere",),
        created_at=None,
        modified_at=None,
        web_url=None,
    )


def test_run_sync_does_a_full_sync_without_a_saved_bookmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(full_sync, "run_initial_sync", lambda *_args: calls.append("full"))
    monkeypatch.setattr(
        full_sync, "run_incremental_sync", lambda *_args: calls.append("incremental")
    )
    connection = _connection()
    run = SyncRun(id=uuid4())

    full_sync.run_sync(
        cast(Session, FakeSession([None])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )
    full_sync.run_sync(
        cast(Session, FakeSession([SyncState(change_page_token="bookmark")])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )

    assert calls == ["full", "incremental"]


def test_incremental_sync_processes_only_changed_docs_in_selected_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nested = replace(_file("nested"), parents=("sub",))  # sub is inside a selected folder
    processed: list[str] = []
    changes = (
        GoogleDriveChange("doc-1", _file("doc-1")),
        GoogleDriveChange("doc-1", _file("doc-1")),  # listed twice: processed once
        GoogleDriveChange("nested", nested),
        GoogleDriveChange("outside", _outside("outside")),
        GoogleDriveChange("removed", None),
    )
    connection, run, state = _incremental_setup(monkeypatch, changes, processed)
    session = FakeSession([state])
    session.rows_deleted = 1  # "outside" was indexed before it moved away

    result = full_sync.run_incremental_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert processed == ["doc-1", "nested"]
    assert result.status == COMPLETED
    assert result.sync_type == "incremental"
    assert result.documents_discovered == 2
    assert state.change_page_token == "new"
    # Docs moved out of the selected folders, binned, or deleted leave the index.
    [removal] = session.executed
    assert removal.startswith("DELETE FROM documents")
    [parameters] = session.parameters
    assert set(parameters["google_file_id_1"]) == {"outside", "removed"}  # type: ignore[call-overload]
    assert result.documents_deleted == 1


def test_incremental_sync_keeps_the_bookmark_when_a_document_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    changes = (
        GoogleDriveChange("doc-1", _file("doc-1")),
        GoogleDriveChange("doc-2", _file("doc-2")),
    )
    connection, run, state = _incremental_setup(monkeypatch, changes, processed, fail={"doc-2"})

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert result.status == PARTIALLY_FAILED
    assert result.documents_failed == 1
    assert state.change_page_token == "old"


@pytest.mark.parametrize("incremental", [False, True])
@pytest.mark.parametrize("reason", ["rate_limit", "embedding_rate_limit", "embedding_quota"])
def test_sync_stops_at_a_rate_limit_or_no_credit_and_leaves_the_rest_for_next_time(
    monkeypatch: pytest.MonkeyPatch, reason: str, incremental: bool
) -> None:
    processed: list[str] = []
    files = tuple(_file(f"doc-{number}") for number in range(1, 5))
    changes = tuple(GoogleDriveChange(file.id, file) for file in files)
    connection, run, state = _incremental_setup(
        monkeypatch, changes, processed, fail={"doc-2"}, fail_reason=reason
    )
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "new")
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult(files, complete=True),
    )
    monkeypatch.setattr(full_sync, "_remove_unlisted_documents", lambda *_args: None)
    session = FakeSession([])

    if incremental:
        result = full_sync.run_incremental_sync(
            cast(Session, session),
            Settings(),
            connection,
            cast(EmbeddingProvider, FakeProvider()),
            run,
            state,
        )
    else:
        result = run_initial_sync(
            cast(Session, session),
            Settings(),
            connection,
            cast(EmbeddingProvider, FakeProvider()),
            run,
        )

    # doc-3 and doc-4 are never requested: they would fail the same way.
    assert processed == ["doc-1", "doc-2"]
    assert result.status == PARTIALLY_FAILED
    assert result.error_message == full_sync.STOP_MESSAGES[reason]
    assert (result.documents_indexed, result.documents_failed) == (1, 1)
    # The bookmark stays put, so the next sync picks up the unprocessed documents.
    assert state.change_page_token == "old"


def test_sync_keeps_going_after_a_non_rate_limit_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    processed: list[str] = []
    changes = tuple(GoogleDriveChange(f"doc-{n}", _file(f"doc-{n}")) for n in range(1, 4))
    connection, run, state = _incremental_setup(
        monkeypatch, changes, processed, fail={"doc-1"}, fail_reason="transient"
    )

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert processed == ["doc-1", "doc-2", "doc-3"]
    assert result.error_message == "One or more documents could not be synchronized"


def test_incremental_sync_with_no_changes_still_advances_the_bookmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    connection, run, state = _incremental_setup(monkeypatch, (), processed)

    def must_not_list(*_args: object) -> object:
        raise AssertionError("an empty change feed must not list Drive")

    monkeypatch.setattr(full_sync, "cached_google_drive_folders", must_not_list)
    monkeypatch.setattr(full_sync, "_previous_unsupported_count", lambda *_args: 7)

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([state])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert result.status == COMPLETED
    assert processed == []
    assert result.files_unsupported == 7
    assert state.change_page_token == "new"


def test_incremental_sync_falls_back_to_a_full_sync_when_the_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    connection, run, state = _incremental_setup(
        monkeypatch, GoogleApiError("expired token", status_code=404), processed
    )
    full_runs: list[SyncRun] = []

    def full_sync_stub(*args: object) -> SyncRun:
        given = cast(SyncRun, args[4])
        full_runs.append(given)
        return given

    monkeypatch.setattr(full_sync, "run_initial_sync", full_sync_stub)

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert full_runs == [run]
    assert result.sync_type == "initial"


def test_startup_recovery_fails_runs_left_running_by_a_previous_process() -> None:
    session = FakeSession([])
    session.rows_deleted = 2  # rowcount of the UPDATE

    assert full_sync.fail_interrupted_sync_runs(cast(Session, session)) == 2

    [statement] = session.executed
    assert statement.startswith("UPDATE sync_runs SET status")
    assert session.commits == 1


def test_sync_says_google_is_unavailable_instead_of_asking_to_reconnect(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def outage(*_args: object) -> object:
        raise GoogleApiError(
            "Google access-token refresh is temporarily unavailable", kind="transient"
        )

    processed: list[str] = []
    connection, run, _state = _incremental_setup(monkeypatch, (), processed)
    monkeypatch.setattr(full_sync, "list_selected_folders", outage)

    result = run_initial_sync(
        cast(Session, FakeSession([])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )

    assert result.status == FAILED
    assert result.error_message == full_sync.GOOGLE_UNAVAILABLE_MESSAGE
    assert "Traceback" not in caplog.text


@pytest.mark.parametrize("incremental", [False, True])
def test_sync_asks_to_reconnect_when_google_access_has_lapsed(
    monkeypatch: pytest.MonkeyPatch, incremental: bool
) -> None:
    def lapsed(*_args: object) -> object:
        raise GoogleCredentialError("Google refresh token is unavailable")

    processed: list[str] = []
    connection, run, state = _incremental_setup(monkeypatch, (), processed)
    monkeypatch.setattr(full_sync, "list_all_drive_changes", lapsed)
    monkeypatch.setattr(full_sync, "list_selected_folders", lapsed)

    if incremental:
        result = full_sync.run_incremental_sync(
            cast(Session, FakeSession([])),
            Settings(),
            connection,
            cast(EmbeddingProvider, FakeProvider()),
            run,
            state,
        )
    else:
        result = run_initial_sync(
            cast(Session, FakeSession([])),
            Settings(),
            connection,
            cast(EmbeddingProvider, FakeProvider()),
            run,
        )

    assert result.status == FAILED
    assert result.error_message == full_sync.RECONNECT_MESSAGE
    assert state.change_page_token == "old"


def _prefetch_setup(
    monkeypatch: pytest.MonkeyPatch,
    files: tuple[GoogleDriveFile, ...],
    *,
    unchanged: set[str] = frozenset(),  # type: ignore[assignment]
    prefetch_fails: set[str] = frozenset(),  # type: ignore[assignment]
    stop_at: str | None = None,
) -> tuple[list[str], dict[str, object]]:
    prefetched_ids: list[str] = []
    handed_over: dict[str, object] = {}

    def prefetch(*args: object) -> PrefetchedDocument:
        document_id = cast(str, args[-1])
        prefetched_ids.append(document_id)
        if document_id in prefetch_fails:
            raise GoogleApiError("Google API request failed", kind="transient")
        return PrefetchedDocument(
            GoogleDocsDocument(document_id=document_id, title="t", body_content=()), {}
        )

    def sync_document(*args: object) -> full_sync.DocumentSyncResult:
        drive_file = cast(GoogleDriveFile, args[3])
        handed_over[drive_file.id] = args[8]
        if drive_file.id == stop_at:
            return full_sync.DocumentSyncResult("failed", reason="embedding_rate_limit")
        return full_sync.DocumentSyncResult("indexed", ingested=True)

    monkeypatch.setattr(full_sync, "get_active_processing_plan", lambda _session: _config())
    monkeypatch.setattr(full_sync, "_chunker_for", lambda _plan: object())
    monkeypatch.setattr(
        full_sync,
        "_unchanged_indexed_document",
        lambda _session, _user, file, _plan: object() if file.id in unchanged else None,
    )
    monkeypatch.setattr(full_sync, "get_valid_google_access_token", lambda *_args: "token")
    monkeypatch.setattr(full_sync, "prefetch_document", prefetch)
    monkeypatch.setattr(full_sync, "_sync_document", sync_document)
    return prefetched_ids, handed_over


def _process(files: tuple[GoogleDriveFile, ...], workers: int = 4) -> tuple[str | None, SyncRun]:
    connection = _connection()
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_failed=0,
    )
    message = full_sync._process_documents(
        cast(Session, FakeSession([])),
        Settings(sync_concurrency=workers),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        files,
        [],
    )
    return message, run


def test_sync_prefetches_changed_docs_in_parallel_and_hands_results_over_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = tuple(_file(f"doc-{number}") for number in range(12))
    prefetched_ids, handed_over = _prefetch_setup(monkeypatch, files, unchanged={"doc-3"})

    message, run = _process(files)

    assert message is None
    assert run.documents_indexed == 12
    # Unchanged Docs are never downloaded or embedded again.
    assert sorted(prefetched_ids) == sorted(f.id for f in files if f.id != "doc-3")
    assert list(handed_over) == [f.id for f in files]
    assert handed_over["doc-3"] is None
    assert cast(PrefetchedDocument, handed_over["doc-0"]).document.document_id == "doc-0"


def test_a_failed_prefetch_falls_back_to_the_normal_path_for_that_doc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = (_file("doc-1"), _file("doc-2"))
    _prefetched, handed_over = _prefetch_setup(monkeypatch, files, prefetch_fails={"doc-1"})

    message, run = _process(files)

    assert message is None
    assert run.documents_indexed == 2
    assert handed_over["doc-1"] is None
    assert handed_over["doc-2"] is not None


def test_parallel_sync_still_stops_at_a_rate_limit_and_skips_later_prefetches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = tuple(_file(f"doc-{number}") for number in range(30))
    prefetched_ids, handed_over = _prefetch_setup(monkeypatch, files, stop_at="doc-1")

    message, run = _process(files, workers=2)

    assert message == full_sync.STOP_MESSAGES["embedding_rate_limit"]
    assert list(handed_over) == ["doc-0", "doc-1"]
    assert run.documents_failed == 1
    # At most a bounded window was fetched ahead, not all 30 Docs.
    assert len(prefetched_ids) <= 2 + 2 * 2


def test_one_worker_processes_docs_one_by_one_without_prefetching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = (_file("doc-1"), _file("doc-2"))
    prefetched_ids, handed_over = _prefetch_setup(monkeypatch, files)

    _message, run = _process(files, workers=1)

    assert prefetched_ids == []
    assert run.documents_indexed == 2
    assert handed_over == {"doc-1": None, "doc-2": None}


@pytest.mark.parametrize(
    ("change", "lists_fresh"),
    [
        (GoogleDriveChange("doc-1", _file("doc-1")), False),
        # A folder was created, moved or renamed: the cached tree may be out of date.
        (GoogleDriveChange("sub-2", None, is_folder=True), True),
        # The Doc sits in a folder the cached tree doesn't know (e.g. a brand-new one).
        (GoogleDriveChange("doc-2", replace(_file("doc-2"), parents=("new-folder",))), True),
    ],
)
def test_incremental_sync_lists_folders_fresh_only_when_the_cached_tree_may_be_stale(
    monkeypatch: pytest.MonkeyPatch, change: GoogleDriveChange, lists_fresh: bool
) -> None:
    processed: list[str] = []
    connection, run, state = _incremental_setup(monkeypatch, (change,), processed)
    refreshes: list[bool] = []

    def folders(*_args: object, refresh: bool = False) -> tuple[GoogleDriveFolder, ...]:
        refreshes.append(refresh)
        return (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),)

    monkeypatch.setattr(full_sync, "cached_google_drive_folders", folders)

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([state])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert result.status == COMPLETED
    assert refreshes == ([False, True] if lists_fresh else [False])


def test_my_drive_label_is_not_used_as_a_topic_for_its_docs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = (_file("doc-1"),)
    _prefetched, _handed = _prefetch_setup(monkeypatch, files)
    names: list[object] = []

    def sync_document(*args: object) -> full_sync.DocumentSyncResult:
        names.append(args[4])
        return full_sync.DocumentSyncResult("indexed", ingested=True)

    monkeypatch.setattr(full_sync, "_sync_document", sync_document)
    connection = _connection()
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_failed=0,
    )

    full_sync._process_documents(
        cast(Session, FakeSession([])),
        Settings(sync_concurrency=1),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        files,
        [
            IndexedFolder(google_folder_id="my-drive", name="My Drive (top level)", enabled=True),
            IndexedFolder(google_folder_id="folder", name="Research", enabled=True),
        ],
        "my-drive",
    )

    assert names == [{"folder": "Research"}]


def _pick(file_id: str) -> SimpleNamespace:
    return SimpleNamespace(google_file_id=file_id)


@pytest.mark.parametrize("picked_complete", [True, False])
def test_full_sync_adds_picked_docs_the_folders_did_not_cover(
    monkeypatch: pytest.MonkeyPatch, picked_complete: bool
) -> None:
    in_folder = _file("in-folder")
    fetched: list[object] = []

    def fetch_picked(*args: object) -> GoogleDriveDocumentsResult:
        fetched.append(args[-1])
        return GoogleDriveDocumentsResult((_file("picked"),), complete=picked_complete)

    monkeypatch.setattr(
        full_sync,
        "list_picked_documents",
        lambda *_args: [_pick("in-folder"), _pick("picked")],
    )
    monkeypatch.setattr(full_sync, "fetch_picked_google_docs", fetch_picked)
    discovery = GoogleDriveDocumentsResult((in_folder,), complete=True)

    result = full_sync._with_picked_docs(
        cast(Session, FakeSession([])), Settings(), _connection(), discovery
    )

    # Picks the folder listing already found are not fetched again.
    assert fetched == [["picked"]]
    assert [file.id for file in result.files] == ["in-folder", "picked"]
    assert result.complete is picked_complete


def test_full_sync_without_picks_makes_no_extra_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def must_not_fetch(*_args: object) -> GoogleDriveDocumentsResult:
        raise AssertionError("no picks, no requests")

    monkeypatch.setattr(full_sync, "fetch_picked_google_docs", must_not_fetch)
    discovery = GoogleDriveDocumentsResult((_file("doc"),), complete=True)

    result = full_sync._with_picked_docs(
        cast(Session, FakeSession([])), Settings(), _connection(), discovery
    )

    assert result is discovery


def test_incremental_sync_processes_a_changed_pick_outside_the_selected_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    changes = (
        GoogleDriveChange("picked", _outside("picked")),
        GoogleDriveChange("other", _outside("other")),
    )
    connection, run, state = _incremental_setup(monkeypatch, changes, processed)
    monkeypatch.setattr(full_sync, "list_picked_documents", lambda *_args: [_pick("picked")])

    result = full_sync.run_incremental_sync(
        cast(Session, FakeSession([state])),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )

    assert result.status == COMPLETED
    assert processed == ["picked"]


@pytest.mark.parametrize("pick_readable", [True, False])
def test_full_sync_removes_unpicked_docs_but_never_after_a_failed_pick(
    monkeypatch: pytest.MonkeyPatch, pick_readable: bool
) -> None:
    connection = _connection()
    session = FakeSession([])
    monkeypatch.setattr(
        full_sync,
        "list_selected_folders",
        lambda *_args: [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)],
    )
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult((_file("in-folder"),), complete=True),
    )
    # "still-picked" stays picked; "unpicked" was picked before and is now gone from the list.
    monkeypatch.setattr(full_sync, "list_picked_documents", lambda *_args: [_pick("still-picked")])
    monkeypatch.setattr(
        full_sync,
        "fetch_picked_google_docs",
        lambda *_args: GoogleDriveDocumentsResult(
            (_file("still-picked"),) if pick_readable else (), complete=pick_readable
        ),
    )
    monkeypatch.setattr(full_sync, "_process_documents", lambda *_args: None)
    run = SyncRun(
        id=uuid4(),
        user_id=connection.user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )

    full_sync.run_initial_sync(
        cast(Session, session),
        Settings(),
        connection,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )

    removals = [sql for sql in session.executed if sql.startswith("DELETE FROM documents")]
    if pick_readable:
        # Everything indexed except these two leaves the index, including "unpicked".
        [parameters] = session.parameters
        assert set(parameters["google_file_id_1"]) == {"in-folder", "still-picked"}  # type: ignore[call-overload]
    else:
        # The pick couldn't be read, so the listing is incomplete: nothing is removed.
        assert removals == []
