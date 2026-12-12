"""Incremental sync: index only what Drive's change feed lists since the saved bookmark."""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.integrations.google.client import GoogleApiError
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.document_discovery import is_in_selected_folders
from app.services.google_drive.folder_selection import list_selected_folders
from app.services.google_drive.google_connections import list_all_drive_changes
from app.services.synchronization.batch_processing import process_documents
from app.services.synchronization.document_sync import remove_documents
from app.services.synchronization.drive_scope import folder_parents, picked_document_ids, root_id
from app.services.synchronization.full_sync import run_initial_sync
from app.services.synchronization.run_lifecycle import (
    COMPLETED,
    INCREMENTAL_SYNC,
    INITIAL_SYNC,
    PARTIALLY_FAILED,
    RUNNING,
    fail_run,
    finish_run,
    previous_unsupported_count,
)

logger = logging.getLogger(__name__)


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
        run.files_unsupported = previous_unsupported_count(session, run)
        if not latest:
            # Nothing changed in Drive, so the folder list cannot have changed either.
            return finish_run(
                session, run, COMPLETED, connection=connection, change_token=next_token
            )
        candidates = [file for file in latest.values() if file is not None]
        parents = folder_parents(session, settings, connection, selected_folder_ids)
        drive_root_id = root_id(session, settings, connection, selected_folder_ids)
        if selected_folder_ids and (
            any(change.is_folder for change in changes)
            or any(
                parent not in parents
                and parent not in selected_folder_ids
                and parent != drive_root_id
                for file in candidates
                for parent in file.parents
            )
        ):
            # A folder changed, or a Doc sits in a folder the cached list doesn't know:
            # list again so no Doc is scoped (or removed) by an out-of-date folder tree.
            parents = folder_parents(
                session, settings, connection, selected_folder_ids, refresh=True
            )
        picked_ids = picked_document_ids(session, connection)
        files = [
            file
            for file in candidates
            if file.id in picked_ids
            or is_in_selected_folders(file, selected_folder_ids, parents, drive_root_id)
        ]
        in_scope_ids = {file.id for file in files}
        # Leaves the index: Docs that were binned, deleted, or are no longer owned
        # (file is None) and Docs moved outside the selected folders. Ids of files that
        # were never indexed, such as folders or PDFs, match nothing and delete nothing.
        remove_documents(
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
            process_documents(
                session, settings, connection, provider, run, files, selected_folders, drive_root_id
            )
            if files
            else None
        )
        if rate_limited or run.documents_failed:
            # Keep the old bookmark so the failed and unprocessed documents are retried next time.
            return finish_run(
                session,
                run,
                PARTIALLY_FAILED,
                rate_limited or "One or more documents could not be synchronized",
            )
        return finish_run(session, run, COMPLETED, connection=connection, change_token=next_token)
    except Exception:
        return fail_run(session, run)
