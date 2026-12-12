"""Sync one Drive Doc into the index, and remove Docs that left the sync's scope."""

import logging
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import CursorResult, Result, delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.document_content import DocumentContent
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDriveFile
from app.integrations.openai.client import OpenAIError
from app.services.auth.credentials import GoogleCredentialError
from app.services.document_processing.chunking import FixedTokenChunker, HeadingAwareChunker
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.ingestion.document_ingestion import ingest_google_document
from app.services.synchronization.prefetch import (
    PrefetchedDocs,
    PrefetchedDocument,
    PrefetchedEmbeddings,
)

logger = logging.getLogger(__name__)

DocumentSyncStatus = Literal["indexed", "skipped", "failed"]


@dataclass(frozen=True, slots=True)
class DocumentSyncResult:
    status: DocumentSyncStatus
    ingested: bool = False
    # Set for failures: where it failed and a safe reason code shown to the user.
    stage: Literal["ingestion", "indexing"] | None = None
    reason: str | None = None


def _failure_reason(error: Exception) -> str:
    """Map an exception to a short code that is safe to store and show."""
    if isinstance(error, GoogleApiError):
        return error.kind
    if isinstance(error, GoogleCredentialError):
        return "authentication"
    if isinstance(error, OpenAIError):
        return f"embedding_{error.kind}"
    return "unexpected"


def unchanged_indexed_document(
    session: Session,
    user_id: UUID,
    drive_file: GoogleDriveFile,
    processing_plan: ProcessingPlan,
) -> Document | None:
    """The stored document when its content is unchanged and already indexed."""
    document = session.scalar(
        select(Document).where(
            Document.user_id == user_id,
            Document.google_file_id == drive_file.id,
        )
    )
    if document is None or document.indexed_at is None:
        return None
    if document.google_modified_at is None or drive_file.modified_at is None:
        return None
    if document.google_modified_at != drive_file.modified_at:
        return None
    indexed = (
        session.scalar(select(DocumentContent).where(DocumentContent.document_id == document.id))
        is not None
        and session.scalar(
            select(DocumentChunkSet).where(
                DocumentChunkSet.document_id == document.id,
                DocumentChunkSet.processing_plan_id == processing_plan.id,
                DocumentChunkSet.content_hash == document.content_hash,
                DocumentChunkSet.status == "ready",
            )
        )
        is not None
    )
    return document if indexed else None


def _refresh_metadata(document: Document, drive_file: GoogleDriveFile) -> bool:
    """Apply a rename or move that did not change content; True when anything changed."""
    changed = (
        document.title != drive_file.name
        or list(document.parent_folder_ids or []) != list(drive_file.parents)
        or document.web_url != drive_file.web_url
    )
    if changed:
        document.title = drive_file.name
        document.parent_folder_ids = list(drive_file.parents)
        document.web_url = drive_file.web_url
    return changed


def remove_documents(
    session: Session, run: SyncRun, user_id: UUID, google_file_ids: Collection[str]
) -> None:
    """Delete documents that left the selected folders; content and chunks cascade."""
    if not google_file_ids:
        return
    result = session.execute(
        delete(Document).where(
            Document.user_id == user_id, Document.google_file_id.in_(google_file_ids)
        )
    )
    _record_removed(session, run, result)


def remove_unlisted_documents(
    session: Session, run: SyncRun, user_id: UUID, listed_ids: Collection[str]
) -> None:
    """After a complete full listing, delete documents that are no longer in scope."""
    result = session.execute(
        delete(Document).where(
            Document.user_id == user_id, Document.google_file_id.not_in(listed_ids)
        )
    )
    _record_removed(session, run, result)


def _record_removed(session: Session, run: SyncRun, result: Result[Any]) -> None:
    removed = cast(CursorResult[Any], result).rowcount
    run.documents_deleted += removed
    session.commit()
    if removed:
        logger.info("Removed %d documents that were deleted or left the selected folders", removed)


def sync_document(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    drive_file: GoogleDriveFile,
    folder_names: dict[str, str],
    processing_plan: ProcessingPlan,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    provider: EmbeddingProvider,
    prefetched: PrefetchedDocument | None = None,
) -> DocumentSyncResult:
    """Ingest and index one discovered document, returning safe progress data."""
    unchanged = unchanged_indexed_document(session, connection.user_id, drive_file, processing_plan)
    if unchanged is not None:
        # Renames and moves do not change Drive's modified time, so check metadata too.
        if _refresh_metadata(unchanged, drive_file):
            session.commit()
            logger.info("Document %s renamed or moved; metadata updated", drive_file.id)
        else:
            logger.info("Document %s unchanged since last index; skipped", drive_file.id)
        return DocumentSyncResult("skipped")

    ingested = False
    try:
        folders = tuple(
            folder_names[parent_id] for parent_id in drive_file.parents if parent_id in folder_names
        )
        if prefetched is None:
            ingestion = ingest_google_document(session, settings, connection, drive_file, folders)
        else:
            ingestion = ingest_google_document(
                session,
                settings,
                connection,
                drive_file,
                folders,
                docs_client=PrefetchedDocs(prefetched.document),
            )
            provider = PrefetchedEmbeddings(provider, prefetched.vectors)
        if ingestion.status == "failed":
            # Log the Drive id, never the title: Doc titles are private metadata.
            logger.warning("Document %s failed ingestion: %s", drive_file.id, ingestion.error_kind)
            return DocumentSyncResult(
                "failed", stage="ingestion", reason=ingestion.error_kind or "unexpected"
            )

        ingested = True
        document = session.scalar(
            select(Document).where(
                Document.user_id == connection.user_id,
                Document.google_file_id == drive_file.id,
            )
        )
        if document is None:
            raise RuntimeError("Ingestion did not persist the discovered document")
        content = session.scalar(
            select(DocumentContent).where(DocumentContent.document_id == document.id)
        )
        if content is None:
            raise RuntimeError("Ingestion did not persist document content")
        _chunk_set, chunks = create_document_chunk_set(
            session,
            document,
            content.content,
            content.content_hash,
            processing_plan,
            chunker,
            provider,
        )
    except Exception as error:
        session.rollback()
        stage: Literal["ingestion", "indexing"] = "indexing" if ingested else "ingestion"
        if isinstance(error, OpenAIError) and error.kind == "quota":
            logger.error(
                "Document %s failed %s: the OpenAI account has no remaining credit; "
                "add credit or raise the spending limit, then sync again",
                drive_file.id,
                stage,
            )
        elif isinstance(error, OpenAIError) and error.kind == "authentication":
            # A configuration problem, not a code bug: say exactly what to fix, no traceback.
            logger.error(
                "Document %s failed %s: OpenAI rejected the API key; "
                "set a valid OPENAI_API_KEY in .env and restart the backend",
                drive_file.id,
                stage,
            )
        else:
            logger.exception("Document %s failed %s", drive_file.id, stage)
        return DocumentSyncResult(
            "failed", ingested=ingested, stage=stage, reason=_failure_reason(error)
        )
    logger.info("Document %s indexed into %d chunks", drive_file.id, len(chunks))
    return DocumentSyncResult("indexed", ingested=True)
