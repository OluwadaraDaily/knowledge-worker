"""Full sync: list every selected folder and picked Doc, then index what changed."""

import logging
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.integrations.google.client import GoogleApiError
from app.services.auth.credentials import GoogleCredentialError
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.document_discovery import discover_selected_google_docs
from app.services.google_drive.folder_selection import list_selected_folders
from app.services.google_drive.google_connections import fetch_drive_start_page_token
from app.services.synchronization.batch_processing import process_documents
from app.services.synchronization.document_sync import remove_unlisted_documents
from app.services.synchronization.drive_scope import folder_parents, root_id, with_picked_docs
from app.services.synchronization.run_lifecycle import (
    COMPLETED,
    PARTIALLY_FAILED,
    RUNNING,
    create_sync_run,
    fail_run,
    finish_run,
)

logger = logging.getLogger(__name__)


def _fetch_change_token(
    session: Session, settings: Settings, connection: GoogleConnection
) -> str | None:
    """Bookmark Drive's change feed; without it the next sync is simply a full one."""
    try:
        return fetch_drive_start_page_token(session, settings, connection)
    except (GoogleApiError, GoogleCredentialError) as error:
        logger.warning("Could not fetch the Drive change token: %s", type(error).__name__)
        return None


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
        parents = folder_parents(session, settings, connection, selected_folder_ids, refresh=True)
        drive_root_id = root_id(session, settings, connection, selected_folder_ids)
        discovery = with_picked_docs(
            session,
            settings,
            connection,
            discover_selected_google_docs(
                session, settings, connection, selected_folder_ids, parents, drive_root_id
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
            remove_unlisted_documents(
                session, run, connection.user_id, {file.id for file in discovery.files}
            )

        if not discovery.files:
            status = PARTIALLY_FAILED if not discovery.complete else COMPLETED
            return finish_run(
                session,
                run,
                status,
                discovery.warning,
                connection=connection,
                change_token=change_token,
            )

        rate_limited = process_documents(
            session,
            settings,
            connection,
            provider,
            run,
            discovery.files,
            selected_folders,
            drive_root_id,
        )

        if rate_limited or run.documents_failed or not discovery.complete:
            message = (
                rate_limited
                or discovery.warning
                or "One or more documents could not be synchronized"
            )
            return finish_run(session, run, PARTIALLY_FAILED, message)
        return finish_run(session, run, COMPLETED, connection=connection, change_token=change_token)
    except Exception:
        return fail_run(session, run)
