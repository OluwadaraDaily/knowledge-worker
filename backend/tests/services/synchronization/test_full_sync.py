from datetime import UTC, datetime
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.db.models.sync_state import SyncState
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDriveFolder
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.google_connections import GoogleDriveDocumentsResult
from app.services.ingestion.document_ingestion import DocumentIngestionResult
from app.services.synchronization import batch_processing, document_sync, drive_scope, full_sync
from app.services.synchronization.full_sync import run_initial_sync
from app.services.synchronization.run_lifecycle import (
    COMPLETED,
    FAILED,
    GOOGLE_UNAVAILABLE_MESSAGE,
    PARTIALLY_FAILED,
)
from tests.services.synchronization.fakes import (
    FakeProvider,
    FakeSession,
    connection,
    drive_file,
    new_run,
    pick,
    processing_plan,
)

ONE_FOLDER = [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)]


def _sync(session: FakeSession, owner: GoogleConnection, run: SyncRun | None = None) -> SyncRun:
    return run_initial_sync(
        cast(Session, session), Settings(), owner, cast(EmbeddingProvider, FakeProvider()), run
    )


def _start_with(
    monkeypatch: pytest.MonkeyPatch,
    owner: GoogleConnection,
    folders: list[IndexedFolder],
    discovery: GoogleDriveDocumentsResult,
) -> SyncRun:
    run = new_run(owner.user_id)
    monkeypatch.setattr(full_sync, "create_sync_run", lambda _session, _user_id: run)
    monkeypatch.setattr(full_sync, "list_selected_folders", lambda *_args: folders)
    monkeypatch.setattr(full_sync, "discover_selected_google_docs", lambda *_args: discovery)
    return run


def _use_test_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        batch_processing, "get_active_processing_plan", lambda _session: processing_plan()
    )
    monkeypatch.setattr(batch_processing, "_chunker_for", lambda _plan: object())


def test_initial_sync_tracks_document_progress_and_partial_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    document = Document(
        id=UUID(int=20),
        user_id=owner.user_id,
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
    _start_with(
        monkeypatch,
        owner,
        ONE_FOLDER,
        GoogleDriveDocumentsResult(
            (drive_file("doc-1"), drive_file("doc-2")), complete=True, other_files=3
        ),
    )
    _use_test_plan(monkeypatch)
    monkeypatch.setattr(document_sync, "unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        document_sync,
        "ingest_google_document",
        lambda _session, _settings, _connection, file, _folders: DocumentIngestionResult(
            file.id,
            "succeeded" if file.id == "doc-1" else "failed",
            None if file.id == "doc-1" else "transient",
        ),
    )
    monkeypatch.setattr(document_sync, "create_document_chunk_set", lambda *_args: (None, ()))

    result = _sync(session, owner)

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


def test_initial_sync_completes_empty_baseline_without_processing_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    session = FakeSession([])
    _start_with(monkeypatch, owner, [], GoogleDriveDocumentsResult((), complete=True))

    result = _sync(session, owner)

    assert result.status == COMPLETED
    assert result.files_unsupported == 0
    assert result.documents_discovered == 0
    assert result.documents_failed == 0
    assert session.rollbacks == 0


def test_initial_sync_lists_folders_once_and_passes_them_to_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    listings: list[object] = []
    received: list[object] = []

    def list_folders(*_args: object, refresh: bool = False) -> tuple[GoogleDriveFolder, ...]:
        listings.append(refresh)
        return (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),)

    def discover(*args: object) -> GoogleDriveDocumentsResult:
        received.append(args[4])
        return GoogleDriveDocumentsResult((), complete=True)

    _start_with(monkeypatch, owner, ONE_FOLDER, GoogleDriveDocumentsResult((), complete=True))
    monkeypatch.setattr(drive_scope, "cached_google_drive_folders", list_folders)
    monkeypatch.setattr(full_sync, "discover_selected_google_docs", discover)

    result = _sync(FakeSession([]), owner)

    assert result.status == COMPLETED
    # Once, and fresh: a full sync must see new and moved folders.
    assert listings == [True]
    assert received == [{"sub": ("folder",)}]


def test_initial_sync_updates_metadata_of_a_moved_document_without_reindexing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    session = FakeSession([])
    _start_with(
        monkeypatch,
        owner,
        ONE_FOLDER,
        GoogleDriveDocumentsResult((drive_file("doc-1"),), complete=True),
    )
    _use_test_plan(monkeypatch)
    # Same content (unchanged modified time) but renamed and moved to another subfolder.
    stored = Document(
        user_id=owner.user_id,
        google_file_id="doc-1",
        title="Old title",
        parent_folder_ids=["old-folder"],
    )
    monkeypatch.setattr(document_sync, "unchanged_indexed_document", lambda *_args: stored)

    result = _sync(session, owner)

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
    owner = connection()
    _start_with(
        monkeypatch, owner, [], GoogleDriveDocumentsResult((drive_file("doc-1"),), complete=True)
    )
    monkeypatch.setattr(
        batch_processing,
        "get_active_processing_plan",
        lambda _session: (_ for _ in ()).throw(ValueError("configuration unavailable")),
    )

    result = _sync(FakeSession([]), owner)

    assert result.status == FAILED
    assert result.error_message == "The synchronization run could not be completed"
    assert "configuration unavailable" not in (result.error_message or "")


def _empty_sync(
    monkeypatch: pytest.MonkeyPatch,
    session: FakeSession,
    owner: GoogleConnection,
    *,
    complete: bool = True,
) -> SyncRun:
    _start_with(monkeypatch, owner, [], GoogleDriveDocumentsResult((), complete=complete))
    return _sync(session, owner)


def test_completed_sync_saves_the_change_token_for_incremental_syncs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    session = FakeSession([None])  # no sync state yet
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "token-42")

    result = _empty_sync(monkeypatch, session, owner)

    assert result.status == COMPLETED
    [state] = [item for item in session.added if isinstance(item, SyncState)]
    assert state.change_page_token == "token-42"
    assert state.google_connection_id == owner.id
    assert state.user_id == owner.user_id
    assert state.last_synced_at is not None


def test_completed_sync_replaces_an_older_change_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    state = SyncState(user_id=owner.user_id, google_connection_id=owner.id, change_page_token="old")
    session = FakeSession([state])
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "new")

    _empty_sync(monkeypatch, session, owner)

    assert state.change_page_token == "new"
    assert session.added == []


def test_partial_sync_keeps_the_previous_change_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = connection()
    session = FakeSession([])  # a state lookup would fail: nothing may be saved
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "token-42")

    result = _empty_sync(monkeypatch, session, owner, complete=False)

    assert result.status == PARTIALLY_FAILED
    assert session.added == []
    # An incomplete listing must never delete indexed documents.
    assert session.executed == []


def test_sync_still_completes_when_the_change_token_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    owner = connection()
    session = FakeSession([])

    def unavailable(*_args: object) -> str:
        raise GoogleApiError("Google API request failed", kind="transient")

    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", unavailable)

    result = _empty_sync(monkeypatch, session, owner)

    assert result.status == COMPLETED
    assert session.added == []
    assert "Could not fetch the Drive change token: GoogleApiError" in caplog.text


def test_sync_says_google_is_unavailable_instead_of_asking_to_reconnect(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def outage(*_args: object) -> object:
        raise GoogleApiError(
            "Google access-token refresh is temporarily unavailable", kind="transient"
        )

    owner = connection()
    monkeypatch.setattr(full_sync, "list_selected_folders", outage)

    result = _sync(FakeSession([]), owner, new_run(owner.user_id))

    assert result.status == FAILED
    assert result.error_message == GOOGLE_UNAVAILABLE_MESSAGE
    assert "Traceback" not in caplog.text


@pytest.mark.parametrize("pick_readable", [True, False])
def test_full_sync_removes_unpicked_docs_but_never_after_a_failed_pick(
    monkeypatch: pytest.MonkeyPatch, pick_readable: bool
) -> None:
    owner = connection()
    session = FakeSession([])
    run = _start_with(
        monkeypatch,
        owner,
        ONE_FOLDER,
        GoogleDriveDocumentsResult((drive_file("in-folder"),), complete=True),
    )
    # "still-picked" stays picked; "unpicked" was picked before and is now gone from the list.
    monkeypatch.setattr(drive_scope, "list_picked_documents", lambda *_args: [pick("still-picked")])
    monkeypatch.setattr(
        drive_scope,
        "fetch_picked_google_docs",
        lambda *_args: GoogleDriveDocumentsResult(
            (drive_file("still-picked"),) if pick_readable else (), complete=pick_readable
        ),
    )
    monkeypatch.setattr(full_sync, "process_documents", lambda *_args: None)

    _sync(session, owner, run)

    removals = [sql for sql in session.executed if sql.startswith("DELETE FROM documents")]
    if pick_readable:
        # Everything indexed except these two leaves the index, including "unpicked".
        [parameters] = session.parameters
        assert set(parameters["google_file_id_1"]) == {"in-folder", "still-picked"}  # type: ignore[call-overload]
    else:
        # The pick couldn't be read, so the listing is incomplete: nothing is removed.
        assert removals == []
