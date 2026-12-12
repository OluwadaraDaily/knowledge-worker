from typing import cast

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.sync_run import SyncRun
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDocsDocument, GoogleDriveFile
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization import batch_processing
from app.services.synchronization.batch_processing import STOP_MESSAGES, process_documents
from app.services.synchronization.document_sync import DocumentSyncResult
from app.services.synchronization.prefetch import PrefetchedDocument
from tests.services.synchronization.fakes import (
    FakeProvider,
    FakeSession,
    connection,
    drive_file,
    new_run,
    processing_plan,
)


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

    def sync_document(*args: object) -> DocumentSyncResult:
        file = cast(GoogleDriveFile, args[3])
        handed_over[file.id] = args[8]
        if file.id == stop_at:
            return DocumentSyncResult("failed", reason="embedding_rate_limit")
        return DocumentSyncResult("indexed", ingested=True)

    monkeypatch.setattr(
        batch_processing, "get_active_processing_plan", lambda _session: processing_plan()
    )
    monkeypatch.setattr(batch_processing, "_chunker_for", lambda _plan: object())
    monkeypatch.setattr(
        batch_processing,
        "unchanged_indexed_document",
        lambda _session, _user, file, _plan: object() if file.id in unchanged else None,
    )
    monkeypatch.setattr(batch_processing, "get_valid_google_access_token", lambda *_args: "token")
    monkeypatch.setattr(batch_processing, "prefetch_document", prefetch)
    monkeypatch.setattr(batch_processing, "sync_document", sync_document)
    return prefetched_ids, handed_over


def _process(files: tuple[GoogleDriveFile, ...], workers: int = 4) -> tuple[str | None, SyncRun]:
    owner = connection()
    run = new_run(owner.user_id)
    message = process_documents(
        cast(Session, FakeSession([])),
        Settings(sync_concurrency=workers),
        owner,
        cast(EmbeddingProvider, FakeProvider()),
        run,
        files,
        [],
    )
    return message, run


def test_sync_prefetches_changed_docs_in_parallel_and_hands_results_over_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = tuple(drive_file(f"doc-{number}") for number in range(12))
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
    files = (drive_file("doc-1"), drive_file("doc-2"))
    _prefetched, handed_over = _prefetch_setup(monkeypatch, files, prefetch_fails={"doc-1"})

    message, run = _process(files)

    assert message is None
    assert run.documents_indexed == 2
    assert handed_over["doc-1"] is None
    assert handed_over["doc-2"] is not None


def test_parallel_sync_still_stops_at_a_rate_limit_and_skips_later_prefetches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = tuple(drive_file(f"doc-{number}") for number in range(30))
    prefetched_ids, handed_over = _prefetch_setup(monkeypatch, files, stop_at="doc-1")

    message, run = _process(files, workers=2)

    assert message == STOP_MESSAGES["embedding_rate_limit"]
    assert list(handed_over) == ["doc-0", "doc-1"]
    assert run.documents_failed == 1
    # At most a bounded window was fetched ahead, not all 30 Docs.
    assert len(prefetched_ids) <= 2 + 2 * 2


def test_one_worker_processes_docs_one_by_one_without_prefetching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = (drive_file("doc-1"), drive_file("doc-2"))
    prefetched_ids, handed_over = _prefetch_setup(monkeypatch, files)

    _message, run = _process(files, workers=1)

    assert prefetched_ids == []
    assert run.documents_indexed == 2
    assert handed_over == {"doc-1": None, "doc-2": None}


def test_my_drive_label_is_not_used_as_a_topic_for_its_docs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = (drive_file("doc-1"),)
    _prefetched, _handed = _prefetch_setup(monkeypatch, files)
    names: list[object] = []

    def sync_document(*args: object) -> DocumentSyncResult:
        names.append(args[4])
        return DocumentSyncResult("indexed", ingested=True)

    monkeypatch.setattr(batch_processing, "sync_document", sync_document)
    owner = connection()

    process_documents(
        cast(Session, FakeSession([])),
        Settings(sync_concurrency=1),
        owner,
        cast(EmbeddingProvider, FakeProvider()),
        new_run(owner.user_id),
        files,
        [
            IndexedFolder(google_folder_id="my-drive", name="My Drive (top level)", enabled=True),
            IndexedFolder(google_folder_id="folder", name="Research", enabled=True),
        ],
        "my-drive",
    )

    assert names == [{"folder": "Research"}]
