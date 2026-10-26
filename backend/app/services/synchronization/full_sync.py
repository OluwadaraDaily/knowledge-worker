import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.document_content import DocumentContent
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.auth.credentials import GoogleCredentialError
from app.services.document_processing.chunking import FixedTokenChunker, HeadingAwareChunker
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.processing_plans import get_active_processing_plan
from app.services.google_drive.document_discovery import discover_selected_google_docs
from app.services.google_drive.folder_selection import list_selected_folders
from app.services.google_drive.google_connections import fetch_drive_start_page_token
from app.services.ingestion.document_ingestion import ingest_google_document

INITIAL_SYNC: Final = "initial"
PENDING: Final = "pending"
RUNNING: Final = "running"
COMPLETED: Final = "completed"
PARTIALLY_FAILED: Final = "partially_failed"
FAILED: Final = "failed"
# A run whose progress has not moved for this long is treated as dead (server restart).
STALE_RUN_AFTER: Final = timedelta(minutes=15)

logger = logging.getLogger(__name__)

DocumentSyncStatus = Literal["indexed", "skipped", "failed"]


@dataclass(frozen=True, slots=True)
class DocumentSyncResult:
    status: DocumentSyncStatus
    ingested: bool = False


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a user tries to start a second sync before the first ends."""


def create_sync_run(session: Session, user_id: UUID) -> SyncRun:
    """Create a pending run, refusing while another live run exists for the user."""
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
        # shortcut: staleness is judged by updated_at; a doc taking >15 min would be
        # wrongly marked interrupted. Move to a worker heartbeat if syncs get that slow.
        if active_run.updated_at > datetime.now(UTC) - STALE_RUN_AFTER:
            raise SyncAlreadyRunningError("A synchronization run is already in progress")
        logger.warning(
            "Sync run %s made no progress for 15 minutes; marking it failed", active_run.id
        )
        active_run.status = FAILED
        active_run.error_message = "The synchronization run was interrupted"
        active_run.completed_at = datetime.now(UTC)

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


def _chunker_for(processing_plan: ProcessingPlan) -> FixedTokenChunker | HeadingAwareChunker:
    method = processing_plan.chunking_method
    if method.method == "fixed_tokens":
        if method.chunk_size is None:
            raise ValueError("Fixed-token chunking methods require chunk_size")
        return FixedTokenChunker(method.chunk_size, method.chunk_overlap or 0)
    if method.method == "heading_aware":
        return HeadingAwareChunker(method.chunk_size or 800)
    raise ValueError("Unsupported chunking method")


def _is_unchanged_and_indexed(
    session: Session,
    user_id: UUID,
    drive_file: GoogleDriveFile,
    processing_plan: ProcessingPlan,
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
            select(DocumentChunkSet).where(
                DocumentChunkSet.document_id == document.id,
                DocumentChunkSet.processing_plan_id == processing_plan.id,
                DocumentChunkSet.content_hash == document.content_hash,
                DocumentChunkSet.status == "ready",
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
    processing_plan: ProcessingPlan,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    provider: EmbeddingProvider,
) -> DocumentSyncResult:
    """Ingest and index one discovered document, returning safe progress data."""
    if _is_unchanged_and_indexed(session, connection.user_id, drive_file, processing_plan):
        logger.info("Document %s unchanged since last index; skipped", drive_file.id)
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
            logger.warning(
                "Document %s (%r) failed ingestion: %s",
                drive_file.id,
                drive_file.name,
                ingestion.error_kind,
            )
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
        _chunk_set, chunks = create_document_chunk_set(
            session,
            document,
            content.content,
            content.content_hash,
            processing_plan,
            chunker,
            provider,
        )
    except Exception:
        session.rollback()
        logger.exception(
            "Document %s (%r) failed %s",
            drive_file.id,
            drive_file.name,
            "indexing" if ingested else "ingestion",
        )
        return DocumentSyncResult("failed", ingested=ingested)
    logger.info("Document %s indexed into %d chunks", drive_file.id, len(chunks))
    return DocumentSyncResult("indexed", ingested=True)


def _fetch_change_token(
    session: Session, settings: Settings, connection: GoogleConnection
) -> str | None:
    """Bookmark Drive's change feed; without it the next sync is simply a full one."""
    try:
        return fetch_drive_start_page_token(session, settings, connection)
    except (GoogleApiError, GoogleCredentialError) as error:
        logger.warning("Could not fetch the Drive change token: %s", type(error).__name__)
        return None


def _save_change_token(session: Session, connection: GoogleConnection, token: str) -> None:
    state = session.scalar(select(SyncState).where(SyncState.google_connection_id == connection.id))
    if state is None:
        state = SyncState(user_id=connection.user_id, google_connection_id=connection.id)
        session.add(state)
    state.change_page_token = token
    state.last_synced_at = datetime.now(UTC)
    logger.info("Saved Drive change token for incremental syncs")


def _finish(
    session: Session,
    run: SyncRun,
    status: str,
    error_message: str | None = None,
    *,
    connection: GoogleConnection | None = None,
    change_token: str | None = None,
) -> SyncRun:
    run.status = status
    run.error_message = error_message
    run.completed_at = datetime.now(UTC)
    # Only a fully successful sync may advance the bookmark: after a partial failure the
    # next sync must stay full so the failed documents are retried.
    if status == COMPLETED and connection is not None and change_token is not None:
        _save_change_token(session, connection, change_token)
    session.commit()
    logger.info(
        "Sync run %s finished %s: %d discovered, %d indexed, %d skipped, %d failed",
        run.id,
        status,
        run.documents_discovered,
        run.documents_indexed,
        run.documents_skipped,
        run.documents_failed,
    )
    return run


def run_initial_sync(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun | None = None,
) -> SyncRun:
    """Discover and fully process selected Docs while committing durable progress."""
    if run is None:
        run = create_sync_run(session, connection.user_id)
    run.status = RUNNING
    run.started_at = datetime.now(UTC)
    session.commit()
    logger.info("Sync run %s started", run.id)

    try:
        # Taken before discovery so edits made while this sync runs are not missed.
        change_token = _fetch_change_token(session, settings, connection)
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
        logger.info(
            "Discovered %d documents in %d selected folders (complete=%s)",
            len(discovery.files),
            len(selected_folder_ids),
            discovery.complete,
        )

        if not discovery.files:
            status = PARTIALLY_FAILED if not discovery.complete else COMPLETED
            return _finish(
                session,
                run,
                status,
                discovery.warning,
                connection=connection,
                change_token=change_token,
            )

        processing_plan = get_active_processing_plan(session)
        chunker = _chunker_for(processing_plan)
        folder_names = {folder.google_folder_id: folder.name for folder in selected_folders}

        for drive_file in discovery.files:
            result = _sync_document(
                session,
                settings,
                connection,
                drive_file,
                folder_names,
                processing_plan,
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
        return _finish(session, run, COMPLETED, connection=connection, change_token=change_token)
    except Exception:
        logger.exception("Sync run %s failed", run.id)
        session.rollback()
        run.status = FAILED
        run.error_message = "The synchronization run could not be completed"
        run.completed_at = datetime.now(UTC)
        session.commit()
        return run
