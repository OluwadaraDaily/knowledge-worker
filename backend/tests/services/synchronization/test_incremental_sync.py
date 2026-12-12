from dataclasses import replace
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDriveChange, GoogleDriveFile, GoogleDriveFolder
from app.services.auth.credentials import GoogleCredentialError
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.google_connections import GoogleDriveDocumentsResult
from app.services.synchronization import (
    batch_processing,
    drive_scope,
    full_sync,
    incremental_sync,
)
from app.services.synchronization.batch_processing import STOP_MESSAGES
from app.services.synchronization.document_sync import DocumentSyncResult
from app.services.synchronization.full_sync import run_initial_sync
from app.services.synchronization.incremental_sync import run_incremental_sync, run_sync
from app.services.synchronization.run_lifecycle import (
    COMPLETED,
    FAILED,
    PARTIALLY_FAILED,
    RECONNECT_MESSAGE,
)
from tests.services.synchronization.fakes import (
    FakeProvider,
    FakeSession,
    connection,
    drive_file,
    new_run,
    outside_file,
    pick,
    processing_plan,
)


def _incremental(
    session: FakeSession, owner: GoogleConnection, run: SyncRun, state: SyncState
) -> SyncRun:
    return run_incremental_sync(
        cast(Session, session),
        Settings(),
        owner,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        state,
    )


def _incremental_setup(
    monkeypatch: pytest.MonkeyPatch,
    changes: tuple[GoogleDriveChange, ...] | Exception,
    processed: list[str],
    *,
    fail: set[str] = frozenset(),  # type: ignore[assignment]
    fail_reason: str | None = None,
) -> tuple[GoogleConnection, SyncRun, SyncState]:
    owner = connection()
    run = new_run(owner.user_id)
    state = SyncState(user_id=owner.user_id, google_connection_id=owner.id, change_page_token="old")

    def list_changes(*_args: object) -> tuple[tuple[GoogleDriveChange, ...], str]:
        if isinstance(changes, Exception):
            raise changes
        return changes, "new"

    def sync_document(*args: object) -> DocumentSyncResult:
        file = cast(GoogleDriveFile, args[3])
        processed.append(file.id)
        if file.id in fail:
            return DocumentSyncResult("failed", reason=fail_reason)
        return DocumentSyncResult("indexed", ingested=True)

    def selected(*_args: object) -> list[IndexedFolder]:
        return [IndexedFolder(google_folder_id="folder", name="Folder", enabled=True)]

    monkeypatch.setattr(incremental_sync, "list_all_drive_changes", list_changes)
    monkeypatch.setattr(incremental_sync, "previous_unsupported_count", lambda *_args: 0)
    # Some tests run a full sync with this setup too, so both read the same selection.
    monkeypatch.setattr(incremental_sync, "list_selected_folders", selected)
    monkeypatch.setattr(full_sync, "list_selected_folders", selected)
    monkeypatch.setattr(
        drive_scope,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),),
    )
    monkeypatch.setattr(
        batch_processing, "get_active_processing_plan", lambda _session: processing_plan()
    )
    monkeypatch.setattr(batch_processing, "_chunker_for", lambda _plan: object())
    monkeypatch.setattr(batch_processing, "sync_document", sync_document)
    return owner, run, state


def test_run_sync_does_a_full_sync_without_a_saved_bookmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(incremental_sync, "run_initial_sync", lambda *_args: calls.append("full"))
    monkeypatch.setattr(
        incremental_sync, "run_incremental_sync", lambda *_args: calls.append("incremental")
    )
    owner = connection()
    run = SyncRun(id=uuid4())

    run_sync(
        cast(Session, FakeSession([None])),
        Settings(),
        owner,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )
    run_sync(
        cast(Session, FakeSession([SyncState(change_page_token="bookmark")])),
        Settings(),
        owner,
        cast(EmbeddingProvider, FakeProvider()),
        run,
    )

    assert calls == ["full", "incremental"]


def test_incremental_sync_processes_only_changed_docs_in_selected_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nested = replace(drive_file("nested"), parents=("sub",))  # sub is inside a selected folder
    processed: list[str] = []
    changes = (
        GoogleDriveChange("doc-1", drive_file("doc-1")),
        GoogleDriveChange("doc-1", drive_file("doc-1")),  # listed twice: processed once
        GoogleDriveChange("nested", nested),
        GoogleDriveChange("outside", outside_file("outside")),
        GoogleDriveChange("removed", None),
    )
    owner, run, state = _incremental_setup(monkeypatch, changes, processed)
    session = FakeSession([state])
    session.rows_deleted = 1  # "outside" was indexed before it moved away

    result = _incremental(session, owner, run, state)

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
        GoogleDriveChange("doc-1", drive_file("doc-1")),
        GoogleDriveChange("doc-2", drive_file("doc-2")),
    )
    owner, run, state = _incremental_setup(monkeypatch, changes, processed, fail={"doc-2"})

    result = _incremental(FakeSession([]), owner, run, state)

    assert result.status == PARTIALLY_FAILED
    assert result.documents_failed == 1
    assert state.change_page_token == "old"


@pytest.mark.parametrize("incremental", [False, True])
@pytest.mark.parametrize("reason", ["rate_limit", "embedding_rate_limit", "embedding_quota"])
def test_sync_stops_at_a_rate_limit_or_no_credit_and_leaves_the_rest_for_next_time(
    monkeypatch: pytest.MonkeyPatch, reason: str, incremental: bool
) -> None:
    processed: list[str] = []
    files = tuple(drive_file(f"doc-{number}") for number in range(1, 5))
    changes = tuple(GoogleDriveChange(file.id, file) for file in files)
    owner, run, state = _incremental_setup(
        monkeypatch, changes, processed, fail={"doc-2"}, fail_reason=reason
    )
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: "new")
    monkeypatch.setattr(
        full_sync,
        "discover_selected_google_docs",
        lambda *_args: GoogleDriveDocumentsResult(files, complete=True),
    )
    monkeypatch.setattr(full_sync, "remove_unlisted_documents", lambda *_args: None)
    session = FakeSession([])

    if incremental:
        result = _incremental(session, owner, run, state)
    else:
        result = run_initial_sync(
            cast(Session, session),
            Settings(),
            owner,
            cast(EmbeddingProvider, FakeProvider()),
            run,
        )

    # doc-3 and doc-4 are never requested: they would fail the same way.
    assert processed == ["doc-1", "doc-2"]
    assert result.status == PARTIALLY_FAILED
    assert result.error_message == STOP_MESSAGES[reason]
    assert (result.documents_indexed, result.documents_failed) == (1, 1)
    # The bookmark stays put, so the next sync picks up the unprocessed documents.
    assert state.change_page_token == "old"


def test_sync_keeps_going_after_a_non_rate_limit_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    processed: list[str] = []
    changes = tuple(GoogleDriveChange(f"doc-{n}", drive_file(f"doc-{n}")) for n in range(1, 4))
    owner, run, state = _incremental_setup(
        monkeypatch, changes, processed, fail={"doc-1"}, fail_reason="transient"
    )

    result = _incremental(FakeSession([]), owner, run, state)

    assert processed == ["doc-1", "doc-2", "doc-3"]
    assert result.error_message == "One or more documents could not be synchronized"


def test_incremental_sync_with_no_changes_still_advances_the_bookmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    owner, run, state = _incremental_setup(monkeypatch, (), processed)

    def must_not_list(*_args: object) -> object:
        raise AssertionError("an empty change feed must not list Drive")

    monkeypatch.setattr(drive_scope, "cached_google_drive_folders", must_not_list)
    monkeypatch.setattr(incremental_sync, "previous_unsupported_count", lambda *_args: 7)

    result = _incremental(FakeSession([state]), owner, run, state)

    assert result.status == COMPLETED
    assert processed == []
    assert result.files_unsupported == 7
    assert state.change_page_token == "new"


def test_incremental_sync_falls_back_to_a_full_sync_when_the_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    owner, run, state = _incremental_setup(
        monkeypatch, GoogleApiError("expired token", status_code=404), processed
    )
    full_runs: list[SyncRun] = []

    def full_sync_stub(*args: object) -> SyncRun:
        given = cast(SyncRun, args[4])
        full_runs.append(given)
        return given

    monkeypatch.setattr(incremental_sync, "run_initial_sync", full_sync_stub)

    result = _incremental(FakeSession([]), owner, run, state)

    assert full_runs == [run]
    assert result.sync_type == "initial"


@pytest.mark.parametrize("incremental", [False, True])
def test_sync_asks_to_reconnect_when_google_access_has_lapsed(
    monkeypatch: pytest.MonkeyPatch, incremental: bool
) -> None:
    def lapsed(*_args: object) -> object:
        raise GoogleCredentialError("Google refresh token is unavailable")

    processed: list[str] = []
    owner, run, state = _incremental_setup(monkeypatch, (), processed)
    monkeypatch.setattr(incremental_sync, "list_all_drive_changes", lapsed)
    monkeypatch.setattr(full_sync, "list_selected_folders", lapsed)

    if incremental:
        result = _incremental(FakeSession([]), owner, run, state)
    else:
        result = run_initial_sync(
            cast(Session, FakeSession([])),
            Settings(),
            owner,
            cast(EmbeddingProvider, FakeProvider()),
            run,
        )

    assert result.status == FAILED
    assert result.error_message == RECONNECT_MESSAGE
    assert state.change_page_token == "old"


@pytest.mark.parametrize(
    ("change", "lists_fresh"),
    [
        (GoogleDriveChange("doc-1", drive_file("doc-1")), False),
        # A folder was created, moved or renamed: the cached tree may be out of date.
        (GoogleDriveChange("sub-2", None, is_folder=True), True),
        # The Doc sits in a folder the cached tree doesn't know (e.g. a brand-new one).
        (GoogleDriveChange("doc-2", replace(drive_file("doc-2"), parents=("new-folder",))), True),
    ],
)
def test_incremental_sync_lists_folders_fresh_only_when_the_cached_tree_may_be_stale(
    monkeypatch: pytest.MonkeyPatch, change: GoogleDriveChange, lists_fresh: bool
) -> None:
    processed: list[str] = []
    owner, run, state = _incremental_setup(monkeypatch, (change,), processed)
    refreshes: list[bool] = []

    def folders(*_args: object, refresh: bool = False) -> tuple[GoogleDriveFolder, ...]:
        refreshes.append(refresh)
        return (GoogleDriveFolder(id="sub", name="Sub", parents=("folder",)),)

    monkeypatch.setattr(drive_scope, "cached_google_drive_folders", folders)

    result = _incremental(FakeSession([state]), owner, run, state)

    assert result.status == COMPLETED
    assert refreshes == ([False, True] if lists_fresh else [False])


def test_incremental_sync_processes_a_changed_pick_outside_the_selected_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed: list[str] = []
    changes = (
        GoogleDriveChange("picked", outside_file("picked")),
        GoogleDriveChange("other", outside_file("other")),
    )
    owner, run, state = _incremental_setup(monkeypatch, changes, processed)
    monkeypatch.setattr(drive_scope, "list_picked_documents", lambda *_args: [pick("picked")])

    result = _incremental(FakeSession([state]), owner, run, state)

    assert result.status == COMPLETED
    assert processed == ["picked"]
