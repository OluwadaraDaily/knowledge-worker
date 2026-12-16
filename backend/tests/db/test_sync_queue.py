from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.db.models.user import User
from app.services.synchronization.run_lifecycle import (
    GAVE_UP_MESSAGE,
    claim_next_sync_run,
    create_sync_run,
    extend_sync_lease,
    retry_sync_run_later,
)


def _connection(session: Session, email: str) -> GoogleConnection:
    user = User(email=email)
    session.add(user)
    session.flush()
    connection = GoogleConnection(user_id=user.id, google_account_id=email, email=email)
    session.add(connection)
    session.commit()
    return connection


def _queued(session: Session, email: str) -> SyncRun:
    connection = _connection(session, email)
    return create_sync_run(session, connection.user_id, connection.id)


def test_worker_claims_the_oldest_queued_run_and_skips_inline_runs(session: Session) -> None:
    newer = _queued(session, "second@example.com")
    older = _queued(session, "first@example.com")
    older.created_at = datetime.now(UTC) - timedelta(minutes=1)
    inline = _connection(session, "cli@example.com")
    cli_run = create_sync_run(session, inline.user_id)  # a CLI run, run by its caller
    session.commit()

    claimed = [claim_next_sync_run(session), claim_next_sync_run(session)]

    assert claimed == [older, newer]
    for run in (older, newer):
        assert run.status == "running"
        assert run.attempts == 1
        assert run.lease_expires_at is not None
        assert run.lease_expires_at > datetime.now(UTC)
    assert claim_next_sync_run(session) is None
    session.refresh(cli_run)
    assert cli_run.status == "pending"


def test_a_run_whose_lease_lapsed_is_claimed_again_until_the_cap(session: Session) -> None:
    run = _queued(session, "crashy@example.com")
    claim_next_sync_run(session)
    assert claim_next_sync_run(session) is None  # its worker still holds the lease

    for attempt in (2, 3):
        run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)  # the worker died
        session.commit()
        assert claim_next_sync_run(session) == run
        assert run.attempts == attempt

    run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert claim_next_sync_run(session) is None
    session.refresh(run)
    assert run.status == "failed"
    assert run.error_message == GAVE_UP_MESSAGE


def test_heartbeat_extends_the_lease_and_retry_backs_off(session: Session) -> None:
    run = _queued(session, "steady@example.com")
    claim_next_sync_run(session)
    run.lease_expires_at = datetime.now(UTC) + timedelta(seconds=5)
    session.commit()

    extend_sync_lease(session, run.id)
    session.refresh(run)
    assert run.lease_expires_at is not None
    assert run.lease_expires_at > datetime.now(UTC) + timedelta(seconds=90)

    retry_sync_run_later(session, run.id)
    session.refresh(run)
    assert run.status == "running"
    assert run.lease_expires_at < datetime.now(UTC) + timedelta(seconds=31)


def test_heartbeat_and_retry_leave_a_finished_run_alone(session: Session) -> None:
    run = _queued(session, "done@example.com")
    claim_next_sync_run(session)
    run.status = "completed"
    lease = run.lease_expires_at
    session.commit()

    extend_sync_lease(session, run.id)
    retry_sync_run_later(session, run.id)

    session.refresh(run)
    assert run.status == "completed"
    assert run.lease_expires_at == lease


def test_a_reclaimed_run_starts_over_without_the_dead_attempts_results(
    session: Session,
) -> None:
    run = _queued(session, "replay@example.com")
    claim_next_sync_run(session)
    run.documents_discovered = 5
    run.documents_indexed = 3
    run.documents_failed = 1
    session.add(
        SyncRunFailure(
            sync_run_id=run.id,
            google_file_id="doc-1",
            title="Doc",
            stage="ingestion",
            reason="rate_limit",
        )
    )
    run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)  # the worker died
    session.commit()

    assert claim_next_sync_run(session) == run

    session.refresh(run)
    assert (run.documents_discovered, run.documents_indexed, run.documents_failed) == (0, 0, 0)
    assert run.failures == []
