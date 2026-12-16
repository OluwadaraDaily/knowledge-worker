"""Sync run records: statuses, creating and finding runs, and finishing or failing them."""

import logging
import sys
from datetime import UTC, datetime, timedelta
from typing import Any, Final, cast
from uuid import UUID

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session

from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.integrations.google.client import GoogleApiError
from app.services.auth.credentials import GoogleCredentialError

INITIAL_SYNC: Final = "initial"
INCREMENTAL_SYNC: Final = "incremental"
PENDING: Final = "pending"
RUNNING: Final = "running"
COMPLETED: Final = "completed"
PARTIALLY_FAILED: Final = "partially_failed"
FAILED: Final = "failed"
# A run whose progress has not moved for this long is treated as dead (server restart).
STALE_RUN_AFTER: Final = timedelta(minutes=15)

RECONNECT_MESSAGE: Final = "Google access expired. Reconnect Google in Settings, then sync again."
GOOGLE_UNAVAILABLE_MESSAGE: Final = (
    "Google is temporarily unavailable. Sync again in a few minutes."
)

logger = logging.getLogger(__name__)


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a user tries to start a second sync before the first ends."""


def fail_interrupted_sync_runs(session: Session) -> int:
    """Mark runs left running by a previous worker process as failed.

    Pending runs are queued work and stay pending for the worker to claim.
    shortcut: assumes a single worker process; with several, one starting up would fail
    another's live runs. Move to per-worker leases then.
    """
    result = session.execute(
        update(SyncRun)
        .where(SyncRun.status == RUNNING)
        .values(
            status=FAILED,
            error_message="Interrupted by a worker restart. Sync again.",
            completed_at=datetime.now(UTC),
        )
    )
    session.commit()
    return cast(CursorResult[Any], result).rowcount


def claim_next_sync_run(session: Session) -> SyncRun | None:
    """Take the oldest queued run and mark it running; None when the queue is empty.

    SKIP LOCKED lets several workers poll at once without claiming the same run.
    """
    run = session.scalar(
        select(SyncRun)
        .where(SyncRun.status == PENDING, SyncRun.google_connection_id.is_not(None))
        .order_by(SyncRun.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if run is None:
        session.rollback()
        return None
    run.status = RUNNING
    run.started_at = datetime.now(UTC)
    session.commit()
    return run


def fail_claimed_sync_run(session: Session, run_id: UUID) -> None:
    """Fail a run the worker claimed but could not finish, if it is still marked running."""
    session.execute(
        update(SyncRun)
        .where(SyncRun.id == run_id, SyncRun.status == RUNNING)
        .values(
            status=FAILED,
            error_message="The synchronization run could not be completed",
            completed_at=datetime.now(UTC),
        )
    )
    session.commit()


def find_live_sync_run(session: Session, user_id: UUID) -> SyncRun | None:
    """The user's pending or running sync that has made progress recently, if any."""
    return session.scalar(
        select(SyncRun).where(
            SyncRun.user_id == user_id,
            SyncRun.status.in_((PENDING, RUNNING)),
            SyncRun.updated_at > datetime.now(UTC) - STALE_RUN_AFTER,
        )
    )


def create_sync_run(
    session: Session, user_id: UUID, google_connection_id: UUID | None = None
) -> SyncRun:
    """Create a pending run, refusing while another live run exists for the user.

    Pass the connection to queue the run for the sync worker; without it the caller runs it.
    """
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
        google_connection_id=google_connection_id,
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


def previous_unsupported_count(session: Session, run: SyncRun) -> int:
    """The skipped-file count of the user's last finished run, or 0."""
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


def _save_change_token(session: Session, connection: GoogleConnection, token: str) -> None:
    state = session.scalar(select(SyncState).where(SyncState.google_connection_id == connection.id))
    if state is None:
        state = SyncState(user_id=connection.user_id, google_connection_id=connection.id)
        session.add(state)
    state.change_page_token = token
    state.last_synced_at = datetime.now(UTC)
    logger.info("Saved Drive change token for incremental syncs")


def finish_run(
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


def fail_run(session: Session, run: SyncRun) -> SyncRun:
    """Record the exception being handled as the run's failure; call from an except block."""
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
