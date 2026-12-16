from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.user import User
from app.services.synchronization.run_lifecycle import (
    claim_next_sync_run,
    create_sync_run,
    fail_claimed_sync_run,
    fail_interrupted_sync_runs,
)


def _connection(session: Session, email: str) -> GoogleConnection:
    user = User(email=email)
    session.add(user)
    session.flush()
    connection = GoogleConnection(user_id=user.id, google_account_id=email, email=email)
    session.add(connection)
    session.commit()
    return connection


def test_worker_claims_the_oldest_queued_run_and_skips_inline_runs(session: Session) -> None:
    first = _connection(session, "first@example.com")
    second = _connection(session, "second@example.com")
    inline = _connection(session, "cli@example.com")
    newer = create_sync_run(session, second.user_id, second.id)
    older = create_sync_run(session, first.user_id, first.id)
    older.created_at = datetime.now(UTC) - timedelta(minutes=1)
    cli_run = create_sync_run(session, inline.user_id)  # a CLI run, run by its caller
    session.commit()

    claimed = [claim_next_sync_run(session), claim_next_sync_run(session)]

    assert claimed == [older, newer]
    assert all(run.status == "running" and run.started_at for run in (older, newer))
    assert claim_next_sync_run(session) is None
    session.refresh(cli_run)
    assert cli_run.status == "pending"


def test_worker_restart_fails_running_runs_but_keeps_the_queue(session: Session) -> None:
    busy = _connection(session, "busy@example.com")
    queued = _connection(session, "queued@example.com")
    running = create_sync_run(session, busy.user_id, busy.id)
    claim_next_sync_run(session)
    pending = create_sync_run(session, queued.user_id, queued.id)

    fail_interrupted_sync_runs(session)

    session.refresh(running)
    session.refresh(pending)
    assert running.status == "failed"
    assert running.error_message == "Interrupted by a worker restart. Sync again."
    assert pending.status == "pending"
    assert isinstance(claim_next_sync_run(session), SyncRun)


def test_releasing_a_claimed_run_fails_it_only_while_running(session: Session) -> None:
    stuck = _connection(session, "stuck@example.com")
    done = _connection(session, "done@example.com")
    stuck_run = create_sync_run(session, stuck.user_id, stuck.id)
    done_run = create_sync_run(session, done.user_id, done.id)
    claim_next_sync_run(session)
    claim_next_sync_run(session)
    done_run.status = "completed"
    session.commit()

    fail_claimed_sync_run(session, stuck_run.id)
    fail_claimed_sync_run(session, done_run.id)

    session.refresh(stuck_run)
    session.refresh(done_run)
    assert stuck_run.status == "failed"
    assert done_run.status == "completed"
