import logging
import sys
from collections.abc import Collection, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal, cast
from uuid import UUID

from sqlalchemy import CursorResult, Result, delete, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.document_content import DocumentContent
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.integrations.google.client import GoogleApiError
from app.integrations.google.docs import GoogleDocsClient
from app.integrations.google.interfaces import GoogleDriveFile
from app.integrations.openai.client import OpenAIError
from app.services.auth.credentials import GoogleCredentialError, get_valid_google_access_token
from app.services.document_processing.chunking import FixedTokenChunker, HeadingAwareChunker
from app.services.document_processing.chunking import chunker_for as _chunker_for
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.processing_plans import get_active_processing_plan
from app.services.google_drive.document_discovery import (
    discover_selected_google_docs,
    is_in_selected_folders,
)
from app.services.google_drive.document_picks import list_picked_documents
from app.services.google_drive.folder_cache import (
    cached_drive_root_id,
    cached_google_drive_folders,
)
from app.services.google_drive.folder_selection import list_selected_folders
from app.services.google_drive.google_connections import (
    GoogleDriveDocumentsResult,
    fetch_drive_start_page_token,
    fetch_picked_google_docs,
    list_all_drive_changes,
)
from app.services.ingestion.document_ingestion import ingest_google_document
from app.services.synchronization.prefetch import (
    PrefetchedDocs,
    PrefetchedDocument,
    PrefetchedEmbeddings,
    prefetch_document,
)

INITIAL_SYNC: Final = "initial"
INCREMENTAL_SYNC: Final = "incremental"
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


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a user tries to start a second sync before the first ends."""


def fail_interrupted_sync_runs(session: Session) -> int:
    """Mark runs left pending/running by a previous process as failed.

    shortcut: assumes a single backend process (true for this local app); with several
    workers, one starting up would fail another's live runs. Move to per-worker leases then.
    """
    result = session.execute(
        update(SyncRun)
        .where(SyncRun.status.in_((PENDING, RUNNING)))
        .values(
            status=FAILED,
            error_message="Interrupted by a server restart. Sync again.",
            completed_at=datetime.now(UTC),
        )
    )
    session.commit()
    return cast(CursorResult[Any], result).rowcount


def find_live_sync_run(session: Session, user_id: UUID) -> SyncRun | None:
    """The user's pending or running sync that has made progress recently, if any."""
    return session.scalar(
        select(SyncRun).where(
            SyncRun.user_id == user_id,
            SyncRun.status.in_((PENDING, RUNNING)),
            SyncRun.updated_at > datetime.now(UTC) - STALE_RUN_AFTER,
        )
    )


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
        files_unsupported=0,
    )
    session.add(run)
    session.commit()
    return run


def _unchanged_indexed_document(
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


def _remove_documents(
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


def _remove_unlisted_documents(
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


def _sync_document(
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
    unchanged = _unchanged_indexed_document(
        session, connection.user_id, drive_file, processing_plan
    )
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
        # A full sync must see new and moved folders, so it always lists Drive again.
        folder_parents = _folder_parents(
            session, settings, connection, selected_folder_ids, refresh=True
        )
        root_id = _root_id(session, settings, connection, selected_folder_ids)
        discovery = _with_picked_docs(
            session,
            settings,
            connection,
            discover_selected_google_docs(
                session, settings, connection, selected_folder_ids, folder_parents, root_id
            ),
        )
        run.documents_discovered = len(discovery.files)
        run.files_unsupported = discovery.other_files
        logger.info(
            "Discovered %d documents in %d selected folders (complete=%s)",
            len(discovery.files),
            len(selected_folder_ids),
            discovery.complete,
        )

        if discovery.complete:
            # Only a complete listing proves a document left the folders; a partial
            # listing must never delete anything.
            _remove_unlisted_documents(
                session, run, connection.user_id, {file.id for file in discovery.files}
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

        rate_limited = _process_documents(
            session, settings, connection, provider, run, discovery.files, selected_folders, root_id
        )

        if rate_limited or run.documents_failed or not discovery.complete:
            message = (
                rate_limited
                or discovery.warning
                or "One or more documents could not be synchronized"
            )
            return _finish(session, run, PARTIALLY_FAILED, message)
        return _finish(session, run, COMPLETED, connection=connection, change_token=change_token)
    except Exception:
        return _fail(session, run)


def run_sync(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
) -> SyncRun:
    """Sync only Drive changes when a bookmark exists; otherwise do a full sync."""
    state = session.scalar(select(SyncState).where(SyncState.google_connection_id == connection.id))
    if state is None or not state.change_page_token:
        return run_initial_sync(session, settings, connection, provider, run)
    return run_incremental_sync(session, settings, connection, provider, run, state)


def run_incremental_sync(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
    state: SyncState,
) -> SyncRun:
    """Process Docs changed since the saved bookmark inside the selected folders."""
    start_token = state.change_page_token
    if start_token is None:
        raise ValueError("Incremental sync requires a saved change token")
    run.status = RUNNING
    run.sync_type = INCREMENTAL_SYNC
    run.started_at = datetime.now(UTC)
    session.commit()
    logger.info("Incremental sync run %s started", run.id)

    try:
        try:
            changes, next_token = list_all_drive_changes(session, settings, connection, start_token)
        except GoogleApiError as error:
            # Expired or invalid bookmark (or a broken feed): a full sync is always correct.
            logger.warning(
                "Drive change feed unavailable (kind=%s); falling back to a full sync",
                error.kind,
            )
            run.sync_type = INITIAL_SYNC
            return run_initial_sync(session, settings, connection, provider, run)

        selected_folders = list_selected_folders(session, connection.user_id)
        selected_folder_ids = {
            folder.google_folder_id for folder in selected_folders if folder.enabled
        }
        # The feed can list one file several times; the last entry is its current state.
        latest = {change.file_id: change.file for change in changes}
        # Only full syncs count skipped files (from the same listing as the Docs); an
        # incremental sync keeps the last count instead of listing the folders again.
        run.files_unsupported = _previous_unsupported_count(session, run)
        if not latest:
            # Nothing changed in Drive, so the folder list cannot have changed either.
            return _finish(session, run, COMPLETED, connection=connection, change_token=next_token)
        candidates = [file for file in latest.values() if file is not None]
        folder_parents = _folder_parents(session, settings, connection, selected_folder_ids)
        root_id = _root_id(session, settings, connection, selected_folder_ids)
        if selected_folder_ids and (
            any(change.is_folder for change in changes)
            or any(
                parent not in folder_parents
                and parent not in selected_folder_ids
                and parent != root_id
                for file in candidates
                for parent in file.parents
            )
        ):
            # A folder changed, or a Doc sits in a folder the cached list doesn't know:
            # list again so no Doc is scoped (or removed) by an out-of-date folder tree.
            folder_parents = _folder_parents(
                session, settings, connection, selected_folder_ids, refresh=True
            )
        picked_ids = {
            pick.google_file_id for pick in list_picked_documents(session, connection.user_id)
        }
        files = [
            file
            for file in candidates
            if file.id in picked_ids
            or is_in_selected_folders(file, selected_folder_ids, folder_parents, root_id)
        ]
        in_scope_ids = {file.id for file in files}
        # Leaves the index: Docs that were binned, deleted, or are no longer owned
        # (file is None) and Docs moved outside the selected folders. Ids of files that
        # were never indexed, such as folders or PDFs, match nothing and delete nothing.
        _remove_documents(
            session,
            run,
            connection.user_id,
            [
                file_id
                for file_id, file in latest.items()
                if file is None or file_id not in in_scope_ids
            ],
        )
        run.documents_discovered = len(files)
        logger.info(
            "Change feed listed %d files; %d are Docs in selected folders",
            len(latest),
            len(files),
        )

        rate_limited = (
            _process_documents(
                session, settings, connection, provider, run, files, selected_folders, root_id
            )
            if files
            else None
        )
        if rate_limited or run.documents_failed:
            # Keep the old bookmark so the failed and unprocessed documents are retried next time.
            return _finish(
                session,
                run,
                PARTIALLY_FAILED,
                rate_limited or "One or more documents could not be synchronized",
            )
        return _finish(session, run, COMPLETED, connection=connection, change_token=next_token)
    except Exception:
        return _fail(session, run)


def _previous_unsupported_count(session: Session, run: SyncRun) -> int:
    count = session.scalar(
        select(SyncRun.files_unsupported)
        .where(
            SyncRun.user_id == run.user_id,
            SyncRun.id != run.id,
            SyncRun.status.in_((COMPLETED, PARTIALLY_FAILED)),
        )
        .order_by(SyncRun.created_at.desc())
        .limit(1)
    )
    return count or 0


def _with_picked_docs(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    discovery: GoogleDriveDocumentsResult,
) -> GoogleDriveDocumentsResult:
    """Add individually picked Docs that the folder listing didn't already find."""
    found = {file.id for file in discovery.files}
    missing = [
        pick.google_file_id
        for pick in list_picked_documents(session, connection.user_id)
        if pick.google_file_id not in found
    ]
    if not missing:
        return discovery
    picked = fetch_picked_google_docs(session, settings, connection, missing)
    return replace(
        discovery,
        files=discovery.files + picked.files,
        # Only a complete listing may remove Docs from the index.
        complete=discovery.complete and picked.complete,
        warning=discovery.warning or picked.warning,
    )


def _root_id(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
) -> str | None:
    """My Drive's id (cached), needed to tell a selected My Drive from a folder tree."""
    if not selected_folder_ids:
        return None
    return cached_drive_root_id(session, settings, connection)


def _folder_parents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
    *,
    refresh: bool = False,
) -> dict[str, tuple[str, ...]]:
    """Drive folders once per sync; discovery and scope checks share them."""
    if not selected_folder_ids:
        return {}
    return {
        folder.id: folder.parents
        for folder in cached_google_drive_folders(session, settings, connection, refresh=refresh)
    }


def _process_documents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
    files: Sequence[GoogleDriveFile],
    selected_folders: Sequence[IndexedFolder],
    root_id: str | None = None,
) -> str | None:
    """Ingest and index each file, committing run counters after every document.

    Stops at the first failure listed in STOP_MESSAGES (a rate limit or no OpenAI credit)
    and returns its message: every later document would fail the same way. None otherwise.
    """
    processing_plan = get_active_processing_plan(session)
    chunker = _chunker_for(processing_plan.chunking_method)
    # My Drive's label is not a topic, so it is left out of the names used to classify.
    folder_names = {
        folder.google_folder_id: folder.name
        for folder in selected_folders
        if folder.google_folder_id != root_id
    }
    workers = settings.sync_concurrency
    with ThreadPoolExecutor(max_workers=workers) as executor:
        prefetches = _prefetches(
            session, settings, connection, provider, chunker, processing_plan, files, executor
        )
        try:
            return _process_in_order(
                session,
                settings,
                connection,
                provider,
                run,
                files,
                folder_names,
                processing_plan,
                chunker,
                prefetches,
            )
        finally:
            # After an early stop, downloads not yet started are dropped.
            executor.shutdown(wait=True, cancel_futures=True)


def _prefetches(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    processing_plan: ProcessingPlan,
    files: Sequence[GoogleDriveFile],
    executor: ThreadPoolExecutor,
) -> Iterator[Future[PrefetchedDocument] | None]:
    """Yield, per file in order, its prefetch future (None for unchanged Docs).

    Keeps at most twice the worker count of downloads ahead of the sync loop, so memory
    stays bounded and an early stop wastes little work.
    """
    if settings.sync_concurrency <= 1:
        yield from (None for _file in files)
        return
    docs_client = GoogleDocsClient()
    # Unchanged Docs are skipped by the loop; prefetching them would pay for embeddings.
    needed = [
        file
        for file in files
        if _unchanged_indexed_document(session, connection.user_id, file, processing_plan) is None
    ]
    ahead: dict[str, Future[PrefetchedDocument]] = {}
    queue = iter(needed)

    def submit_next() -> None:
        file = next(queue, None)
        if file is None:
            return
        try:
            # On this thread: the token refresh may write to the database.
            token = get_valid_google_access_token(session, settings, connection)
        except Exception:
            logger.warning("Could not get a Google token for prefetching; continuing one by one")
            return
        ahead[file.id] = executor.submit(
            prefetch_document, docs_client, provider, chunker, token, file.id
        )

    for _slot in range(2 * settings.sync_concurrency):
        submit_next()
    for file in files:
        future = ahead.pop(file.id, None)
        if future is not None:
            submit_next()
        yield future


def _process_in_order(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
    files: Sequence[GoogleDriveFile],
    folder_names: dict[str, str],
    processing_plan: ProcessingPlan,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    prefetches: Iterator[Future[PrefetchedDocument] | None],
) -> str | None:
    for index, (drive_file, future) in enumerate(zip(files, prefetches, strict=True)):
        prefetched = None
        if future is not None:
            try:
                prefetched = future.result()
            except Exception as error:
                # The normal path below repeats the calls and reports the failure properly.
                logger.info(
                    "Prefetch of document %s failed (%s); retrying in order",
                    drive_file.id,
                    type(error).__name__,
                )
        result = _sync_document(
            session,
            settings,
            connection,
            drive_file,
            folder_names,
            processing_plan,
            chunker,
            provider,
            prefetched,
        )
        if result.ingested:
            run.documents_ingested += 1
        if result.status == "indexed":
            run.documents_indexed += 1
        elif result.status == "skipped":
            run.documents_skipped += 1
        else:
            run.documents_failed += 1
            session.add(
                SyncRunFailure(
                    sync_run_id=run.id,
                    google_file_id=drive_file.id,
                    title=drive_file.name,
                    web_url=drive_file.web_url,
                    stage=result.stage or "ingestion",
                    reason=result.reason or "unexpected",
                )
            )
        session.commit()
        if result.reason in STOP_MESSAGES:
            logger.warning(
                "Sync run %s stopped early: %s; %d documents left for the next sync",
                run.id,
                result.reason,
                len(files) - index - 1,
            )
            return STOP_MESSAGES[result.reason]
    return None


RECONNECT_MESSAGE: Final = "Google access expired. Reconnect Google in Settings, then sync again."
RATE_LIMIT_MESSAGE: Final = (
    "Sync paused because too many requests were sent. Sync again in a few minutes to finish "
    "the rest."
)
OUT_OF_CREDIT_MESSAGE: Final = (
    "Sync stopped: the OpenAI account has no remaining credit. Add credit or raise the "
    "spending limit, then sync again."
)
# Reason codes that stop a sync early, because every later document would fail the same way.
STOP_MESSAGES: Final = {
    "rate_limit": RATE_LIMIT_MESSAGE,
    "embedding_rate_limit": RATE_LIMIT_MESSAGE,
    "embedding_quota": OUT_OF_CREDIT_MESSAGE,
}
GOOGLE_UNAVAILABLE_MESSAGE: Final = (
    "Google is temporarily unavailable. Sync again in a few minutes."
)


def _fail(session: Session, run: SyncRun) -> SyncRun:
    error = sys.exc_info()[1]
    session.rollback()
    run.status = FAILED
    if isinstance(error, GoogleCredentialError) or (
        isinstance(error, GoogleApiError) and error.kind == "authentication"
    ):
        # Expected when Google access lapses; the user can fix it, so no traceback.
        logger.warning("Sync run %s stopped: Google access needs reconnecting", run.id)
        run.error_message = RECONNECT_MESSAGE
    elif isinstance(error, GoogleApiError) and error.kind in {"transient", "rate_limit"}:
        # Google was down or busy after our retries; nothing to fix, so no traceback.
        logger.warning("Sync run %s stopped: Google is unavailable (%s)", run.id, error.kind)
        run.error_message = GOOGLE_UNAVAILABLE_MESSAGE
    else:
        logger.exception("Sync run %s failed", run.id)
        run.error_message = "The synchronization run could not be completed"
    run.completed_at = datetime.now(UTC)
    session.commit()
    return run
