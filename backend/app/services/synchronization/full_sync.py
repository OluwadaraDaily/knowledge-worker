from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.models.document_index import DocumentIndex
from app.db.models.google_connection import GoogleConnection
from app.db.models.index_config import IndexConfig
from app.db.models.sync_run import SyncRun
from app.db.models.user import User
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.google_drive.document_discovery import discover_selected_google_docs
from app.services.google_drive.folder_selection import list_selected_folders
from app.services.indexing.chunking import FixedTokenChunker, HeadingAwareChunker
from app.services.indexing.embeddings import EmbeddingProvider
from app.services.indexing.index_configurations import get_active_index_configuration
from app.services.indexing.orchestration import index_document
from app.services.ingestion.document_ingestion import ingest_google_document

INITIAL_SYNC: Final = "initial"
PENDING: Final = "pending"
RUNNING: Final = "running"
COMPLETED: Final = "completed"
PARTIALLY_FAILED: Final = "partially_failed"
FAILED: Final = "failed"

DocumentSyncStatus = Literal["indexed", "skipped", "failed"]


@dataclass(frozen=True, slots=True)
class DocumentSyncResult:
    status: DocumentSyncStatus
    ingested: bool = False


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a user tries to start a second sync before the first ends."""


def _new_run(session: Session, user_id: UUID) -> SyncRun:
    # Lock the user's row so only one request can check for and create an active
    # sync run at a time. The user row exists because the connection has a
    # foreign-key relationship to it.
    locked_user = session.scalar(select(User).where(User.id == user_id).with_for_update())
    if locked_user is None:
        raise RuntimeError("The synchronization owner was not found")
    active_run = session.scalar(
        select(SyncRun).where(
            SyncRun.user_id == user_id,
            SyncRun.status.in_((PENDING, RUNNING)),
        )
    )
    if active_run is not None:
        raise SyncAlreadyRunningError("A synchronization run is already in progress")

    run = SyncRun(
        user_id=user_id,
        status=PENDING,
        sync_type=INITIAL_SYNC,
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )
    session.add(run)
    session.commit()
    return run


def _chunker_for(index_config: IndexConfig) -> FixedTokenChunker | HeadingAwareChunker:
    if index_config.chunking_strategy == "fixed_tokens":
        if index_config.chunk_size is None:
            raise ValueError("Fixed-token index configurations require chunk_size")
        return FixedTokenChunker(index_config.chunk_size, index_config.chunk_overlap or 0)
    if index_config.chunking_strategy == "heading_aware":
        return HeadingAwareChunker(index_config.chunk_size or 800)
    raise ValueError("Unsupported index chunking strategy")


def _is_unchanged_and_indexed(
    session: Session,
    user_id: UUID,
    drive_file: GoogleDriveFile,
    index_config: IndexConfig,
) -> bool:
    document = session.scalar(
        select(Document).where(
            Document.user_id == user_id,
            Document.google_file_id == drive_file.id,
        )
    )
    if document is None or document.indexed_at is None:
        return False
    if document.google_modified_at is None or drive_file.modified_at is None:
        return False
    if document.google_modified_at != drive_file.modified_at:
        return False
    return (
        session.scalar(select(DocumentContent).where(DocumentContent.document_id == document.id))
        is not None
        and session.scalar(
            select(DocumentIndex).where(
                DocumentIndex.document_id == document.id,
                DocumentIndex.index_config_id == index_config.id,
                DocumentIndex.content_hash == document.content_hash,
                DocumentIndex.status == "ready",
            )
        )
        is not None
    )


def _mark_progress(session: Session, run: SyncRun) -> None:
    session.commit()


def _sync_document(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    drive_file: GoogleDriveFile,
    folder_names: dict[str, str],
    index_config: IndexConfig,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    provider: EmbeddingProvider,
) -> DocumentSyncResult:
    """Ingest and index one discovered document, returning safe progress data."""
    if _is_unchanged_and_indexed(session, connection.user_id, drive_file, index_config):
        return DocumentSyncResult("skipped")

    ingested = False
    try:
        ingestion = ingest_google_document(
            session,
            settings,
            connection,
            drive_file,
            tuple(
                folder_names[parent_id]
                for parent_id in drive_file.parents
                if parent_id in folder_names
            ),
        )
        if ingestion.status == "failed":
            return DocumentSyncResult("failed")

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
        index_document(
            session,
            document,
            content.content,
            content.content_hash,
            index_config,
            chunker,
            provider,
        )
    except Exception:
        session.rollback()
        return DocumentSyncResult("failed", ingested=ingested)
    return DocumentSyncResult("indexed", ingested=True)


def _finish(
    session: Session,
    run: SyncRun,
    status: str,
    error_message: str | None = None,
) -> SyncRun:
    run.status = status
    run.error_message = error_message
    run.completed_at = datetime.now(UTC)
    session.commit()
    return run


def run_initial_sync(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
) -> SyncRun:
    """Discover and fully process selected Docs while committing durable progress."""
    run = _new_run(session, connection.user_id)
    run.status = RUNNING
    run.started_at = datetime.now(UTC)
    session.commit()

    try:
        selected_folders = list_selected_folders(session, connection.user_id)
        selected_folder_ids = {
            folder.google_folder_id for folder in selected_folders if folder.enabled
        }
        discovery = discover_selected_google_docs(
            session,
            settings,
            connection,
            selected_folder_ids,
        )
        run.documents_discovered = len(discovery.files)
        _mark_progress(session, run)

        if not discovery.files:
            status = PARTIALLY_FAILED if not discovery.complete else COMPLETED
            return _finish(session, run, status, discovery.warning)

        index_config = get_active_index_configuration(session)
        chunker = _chunker_for(index_config)
        folder_names = {folder.google_folder_id: folder.name for folder in selected_folders}

        for drive_file in discovery.files:
            result = _sync_document(
                session,
                settings,
                connection,
                drive_file,
                folder_names,
                index_config,
                chunker,
                provider,
            )
            if result.ingested:
                run.documents_ingested += 1
            if result.status == "indexed":
                run.documents_indexed += 1
            elif result.status == "skipped":
                run.documents_skipped += 1
            else:
                run.documents_failed += 1
            _mark_progress(session, run)

        if run.documents_failed or not discovery.complete:
            message = discovery.warning or "One or more documents could not be synchronized"
            return _finish(session, run, PARTIALLY_FAILED, message)
        return _finish(session, run, COMPLETED)
    except Exception:
        session.rollback()
        run.status = FAILED
        run.error_message = "The synchronization run could not be completed"
        run.completed_at = datetime.now(UTC)
        session.commit()
        return run
