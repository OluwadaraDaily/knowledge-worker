from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models.sync_run import SyncRun
from app.services.synchronization.run_lifecycle import (
    FAILED,
    SyncAlreadyRunningError,
    create_sync_run,
    fail_interrupted_sync_runs,
)
from tests.services.synchronization.fakes import FakeSession


def test_new_sync_run_serializes_start_and_rejects_an_active_run() -> None:
    active_run = SyncRun(
        user_id=uuid4(),
        status="running",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
        updated_at=datetime.now(UTC),
    )
    session = FakeSession([object(), active_run])

    with pytest.raises(SyncAlreadyRunningError, match="already in progress"):
        create_sync_run(cast(Session, session), uuid4())

    assert session.commits == 0


def test_new_sync_run_replaces_a_run_interrupted_by_a_restart() -> None:
    stale_run = SyncRun(
        user_id=uuid4(),
        status="running",
        sync_type="initial",
        documents_discovered=5,
        documents_ingested=2,
        documents_indexed=2,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
        updated_at=datetime.now(UTC) - timedelta(minutes=16),
    )
    session = FakeSession([object(), stale_run])

    run = create_sync_run(cast(Session, session), uuid4())

    assert stale_run.status == FAILED
    assert stale_run.error_message == "The synchronization run was interrupted"
    assert run.status == "pending"
    assert session.commits == 1


def test_worker_startup_fails_only_runs_left_running_by_a_previous_worker() -> None:
    session = FakeSession([])
    session.rows_deleted = 2  # rowcount of the UPDATE

    assert fail_interrupted_sync_runs(cast(Session, session)) == 2

    [statement] = session.executed
    assert statement.startswith("UPDATE sync_runs SET status")
    # Queued (pending) runs are left for the worker to claim.
    assert session.parameters[0]["status_1"] == "running"
    assert session.commits == 1
