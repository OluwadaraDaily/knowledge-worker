from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.picked_document import PickedDocument
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.services.synchronization.run_lifecycle import create_sync_run
from app.services.synchronization.schedule import queue_scheduled_syncs

ALLOWED = [
    "due@example.com",
    "picked@example.com",
    "recent@example.com",
    "failed@example.com",
    "fresh@example.com",
    "empty@example.com",
    "disabled@example.com",
]
SETTINGS = Settings(allowed_emails=ALLOWED, sync_interval_minutes=10)


def _account(
    session: Session,
    email: str,
    *,
    bookmark: bool = True,
    last_status: str | None = "completed",
    finished_ago: timedelta = timedelta(minutes=30),
    source: str | None = "folder",
) -> GoogleConnection:
    user = User(email=email)
    session.add(user)
    session.flush()
    connection = GoogleConnection(user_id=user.id, google_account_id=email, email=email)
    session.add(connection)
    session.flush()
    session.add(
        SyncState(
            user_id=user.id,
            google_connection_id=connection.id,
            change_page_token="bookmark" if bookmark else None,
        )
    )
    if source == "folder":
        session.add(IndexedFolder(user_id=user.id, google_folder_id="f-" + email, name="Notes"))
    elif source == "pick":
        session.add(PickedDocument(user_id=user.id, google_file_id="d-" + email, name="Plan"))
    elif source == "disabled":
        session.add(
            IndexedFolder(user_id=user.id, google_folder_id="f-" + email, name="Old", enabled=False)
        )
    if last_status is not None:
        run = create_sync_run(session, user.id, connection.id)
        run.status = last_status
        run.completed_at = datetime.now(UTC) - finished_ago
    session.commit()
    return connection


def _pending_for(session: Session, connection: GoogleConnection) -> list[SyncRun]:
    return list(
        session.scalars(
            select(SyncRun).where(
                SyncRun.google_connection_id == connection.id, SyncRun.status == "pending"
            )
        )
    )


def test_queues_a_sync_only_for_accounts_that_are_due(session: Session) -> None:
    due = _account(session, "due@example.com")
    recent = _account(session, "recent@example.com", finished_ago=timedelta(minutes=2))
    failed = _account(session, "failed@example.com", last_status="failed")
    never_synced = _account(session, "fresh@example.com", bookmark=False)
    signed_out = _account(session, "removed@example.com")  # no longer on the allowlist
    picked = _account(session, "picked@example.com", source="pick")
    nothing_selected = _account(session, "empty@example.com", source=None)
    only_disabled = _account(session, "disabled@example.com", source="disabled")

    assert queue_scheduled_syncs(session, SETTINGS) == 2

    assert len(_pending_for(session, due)) == 1
    assert len(_pending_for(session, picked)) == 1
    for skipped in (recent, failed, never_synced, signed_out, nothing_selected, only_disabled):
        assert _pending_for(session, skipped) == []
    # The queued run is now the latest, so the next check queues nothing more.
    assert queue_scheduled_syncs(session, SETTINGS) == 0


def test_partial_failures_still_get_scheduled_and_zero_turns_it_off(session: Session) -> None:
    due = _account(session, "due@example.com", last_status="partially_failed")

    assert (
        queue_scheduled_syncs(session, Settings(allowed_emails=ALLOWED, sync_interval_minutes=0))
        == 0
    )
    assert queue_scheduled_syncs(session, SETTINGS) == 1
    assert len(_pending_for(session, due)) == 1
