"""Queue incremental syncs on a timer, so Drive edits arrive without pressing Sync."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.picked_document import PickedDocument
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.services.synchronization.run_lifecycle import (
    COMPLETED,
    PARTIALLY_FAILED,
    SyncAlreadyRunningError,
    create_sync_run,
)

logger = logging.getLogger(__name__)


def queue_scheduled_syncs(session: Session, settings: Settings) -> int:
    """Queue a sync for each account due one; returns how many were queued.

    Due = has a change bookmark (so it was fully synced once), still has a folder or Doc
    selected, is still allowed to sign in,
    and its user's latest run finished well more than the interval ago. After a failed run
    (often expired Google access) it waits for a manual sync instead of failing every interval.
    """
    if settings.sync_interval_minutes == 0:
        return 0
    due_before = datetime.now(UTC) - timedelta(minutes=settings.sync_interval_minutes)
    has_sources = or_(
        exists().where(
            IndexedFolder.user_id == GoogleConnection.user_id, IndexedFolder.enabled.is_(True)
        ),
        exists().where(PickedDocument.user_id == GoogleConnection.user_id),
    )
    connections = session.scalars(
        select(GoogleConnection)
        .join(SyncState, SyncState.google_connection_id == GoogleConnection.id)
        .where(SyncState.change_page_token.is_not(None), has_sources)
    ).all()
    queued = 0
    # shortcut: one query per account; fine for a handful of users. Move to a single query
    # (latest run per user via DISTINCT ON) if the account count grows.
    for connection in connections:
        if not settings.email_allowed(connection.email):
            continue
        # Lock the user before reading the latest run, as create_sync_run does, so another
        # worker can't queue and finish a sync between this check and the insert.
        session.scalar(select(User).where(User.id == connection.user_id).with_for_update())
        latest = session.scalar(
            select(SyncRun)
            .where(SyncRun.user_id == connection.user_id)
            .order_by(SyncRun.created_at.desc())
            .limit(1)
        )
        if (
            latest is None
            or latest.status not in (COMPLETED, PARTIALLY_FAILED)
            or latest.completed_at is None
            or latest.completed_at > due_before
        ):
            session.rollback()  # release the user lock
            continue
        try:
            create_sync_run(session, connection.user_id, connection.id)
        except SyncAlreadyRunningError:
            session.rollback()  # another worker or the user queued one first
            continue
        queued += 1
    if queued:
        logger.info("Queued %d scheduled syncs", queued)
    return queued
