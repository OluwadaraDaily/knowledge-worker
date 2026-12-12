from dataclasses import replace
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.document_processing.chunking import FixedTokenChunker
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.ingestion.document_ingestion import DocumentIngestionResult
from app.services.synchronization import document_sync
from app.services.synchronization.document_sync import DocumentSyncResult, sync_document
from tests.services.synchronization.fakes import (
    FakeProvider,
    FakeSession,
    connection,
    drive_file,
    processing_plan,
)


def _sync_one(file: GoogleDriveFile, session: FakeSession) -> DocumentSyncResult:
    return sync_document(
        cast(Session, session),
        Settings(),
        connection(),
        file,
        {},
        processing_plan(),
        cast(FixedTokenChunker, object()),
        cast(EmbeddingProvider, FakeProvider()),
    )


def test_document_ingestion_failure_logs_which_document_and_why(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(document_sync, "unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        document_sync,
        "ingest_google_document",
        lambda *_args: DocumentIngestionResult("doc-2", "failed", "rate_limit"),
    )

    file = replace(drive_file("doc-2"), name="Salary review 2026")

    result = _sync_one(file, FakeSession([]))

    assert result == DocumentSyncResult("failed", stage="ingestion", reason="rate_limit")
    assert "Document doc-2 failed ingestion: rate_limit" in caplog.text
    assert "Salary review" not in caplog.text  # titles are private


def test_document_indexing_crash_logs_traceback_and_rolls_back(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    document = Document(id=UUID(int=20), google_file_id="doc-3")
    content = DocumentContent(document_id=document.id, content="text", content_hash="hash")
    session = FakeSession([document, content])
    monkeypatch.setattr(document_sync, "unchanged_indexed_document", lambda *_args: None)
    monkeypatch.setattr(
        document_sync,
        "ingest_google_document",
        lambda *_args: DocumentIngestionResult("doc-3", "succeeded"),
    )

    def explode(*_args: object) -> None:
        raise RuntimeError("embedding service exploded")

    monkeypatch.setattr(document_sync, "create_document_chunk_set", explode)

    result = _sync_one(replace(drive_file("doc-3"), name="Salary review 2026"), session)

    # Unknown errors get a generic code; their text stays in the log only.
    assert result == DocumentSyncResult(
        "failed", ingested=True, stage="indexing", reason="unexpected"
    )
    assert session.rollbacks == 1
    assert "Document doc-3 failed indexing" in caplog.text
    assert "Salary review" not in caplog.text  # titles are private
    assert "embedding service exploded" in caplog.text
