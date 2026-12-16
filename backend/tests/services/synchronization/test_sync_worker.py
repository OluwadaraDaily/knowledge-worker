import io
import logging
import time
from typing import Any, cast
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import sync_worker
from app.core.config import Settings
from app.db.models.sync_run import SyncRun
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization import background
from tests.services.synchronization.fakes import FakeProvider, connection


class WorkerSession:
    def __init__(self, found: object = None) -> None:
        self.found = found

    def __enter__(self) -> "WorkerSession":
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def get(self, _model: type, _id: object) -> object:
        return self.found


@pytest.fixture(autouse=True)
def _no_scheduling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(background, "queue_scheduled_syncs", lambda _session, _settings: 0)


PROVIDER = cast(EmbeddingProvider, FakeProvider())
SETTINGS = cast(Settings, object())


def _stop_after(polls: int) -> Any:
    calls = iter(range(polls + 1))
    return lambda: next(calls) == polls


def _run(conn_id: object = None) -> SyncRun:
    return SyncRun(id=uuid4(), user_id=uuid4(), google_connection_id=conn_id, status="running")


def _quiet_lifecycle(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, object]]:
    calls: list[tuple[str, object]] = []
    monkeypatch.setattr(
        background, "extend_sync_lease", lambda _s, run_id: calls.append(("extend", run_id))
    )
    monkeypatch.setattr(
        background, "retry_sync_run_later", lambda s, run_id: calls.append(("retry", s))
    )
    return calls


def test_worker_runs_the_claimed_run_and_renews_its_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = connection()
    run = _run(conn.id)
    processed: list[object] = []
    calls = _quiet_lifecycle(monkeypatch)
    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: run)

    def slow_sync(_s: object, _settings: object, c: object, _p: object, r: object) -> None:
        time.sleep(0.2)  # long enough for several heartbeats
        processed.append((c, r))

    monkeypatch.setattr(background, "run_sync", slow_sync)

    background.run_worker(
        lambda: cast(Session, WorkerSession(conn)),
        SETTINGS,
        PROVIDER,
        heartbeat_seconds=0.02,
        should_stop=_stop_after(1),
    )

    assert processed == [(conn, run)]
    assert ("extend", run.id) in calls


def test_worker_sleeps_when_the_queue_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: None)
    sleeps: list[float] = []

    background.run_worker(
        lambda: cast(Session, WorkerSession()),
        SETTINGS,
        PROVIDER,
        poll_seconds=3,
        should_stop=_stop_after(2),
        sleep=sleeps.append,
    )

    assert sleeps == [3, 3]


def test_worker_survives_database_and_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    errors: list[Exception] = [
        OperationalError("SELECT", {}, Exception("password=secret")),
        ValueError("boom"),
    ]

    def claim(_session: object) -> None:
        if errors:
            raise errors.pop(0)

    monkeypatch.setattr(background, "claim_next_sync_run", claim)
    sleeps: list[float] = []

    with caplog.at_level(logging.WARNING, logger="app"):
        background.run_worker(
            lambda: cast(Session, WorkerSession()),
            SETTINGS,
            PROVIDER,
            poll_seconds=1,
            should_stop=_stop_after(3),
            sleep=sleeps.append,
        )

    # It kept polling after both errors instead of crashing.
    assert sleeps == [1, 1, 1]
    assert "could not reach the database: OperationalError" in caplog.text
    assert "unexpected error" in caplog.text
    assert "secret" not in caplog.text


def test_worker_backs_off_a_claimed_run_that_an_error_left_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = _run(uuid4())
    sessions: list[WorkerSession] = []

    class BrokenSession(WorkerSession):
        def get(self, _model: type, _id: object) -> object:
            raise OperationalError("SELECT", {}, Exception("connection lost"))

    def factory() -> Session:
        sessions.append(BrokenSession() if not sessions else WorkerSession())
        return cast(Session, sessions[-1])

    calls = _quiet_lifecycle(monkeypatch)
    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: run)

    background.run_worker(factory, SETTINGS, PROVIDER, should_stop=_stop_after(1))

    # Rescheduled through a fresh session, since the error may have broken the first one.
    assert ("retry", sessions[-1]) in calls
    assert sessions[-1] is not sessions[0]


def test_worker_waits_for_an_in_flight_heartbeat_before_backing_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = connection()
    calls: list[str] = []

    def slow_extend(_session: object, _run_id: object) -> None:
        time.sleep(0.05)  # a renewal still writing when the sync fails
        calls.append("extend")

    def failing_sync(*_args: object) -> None:
        time.sleep(0.03)
        raise OperationalError("UPDATE", {}, Exception("connection lost"))

    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: _run(conn.id))
    monkeypatch.setattr(background, "extend_sync_lease", slow_extend)
    monkeypatch.setattr(background, "retry_sync_run_later", lambda *_a: calls.append("retry"))
    monkeypatch.setattr(background, "run_sync", failing_sync)

    background.run_worker(
        lambda: cast(Session, WorkerSession(conn)),
        SETTINGS,
        PROVIDER,
        heartbeat_seconds=0.01,
        should_stop=_stop_after(1),
    )

    # The backoff is written last, so no heartbeat can replace it with a full lease.
    assert calls[-1] == "retry"
    assert "extend" in calls


def test_idle_worker_queues_scheduled_syncs_once_per_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    scheduled: list[float] = []
    sleeps: list[float] = []

    def schedule(_session: object, _settings: object) -> int:
        scheduled.append(now[0])
        return 1 if len(scheduled) == 1 else 0

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: None)
    monkeypatch.setattr(background, "queue_scheduled_syncs", schedule)

    background.run_worker(
        lambda: cast(Session, WorkerSession()),
        SETTINGS,
        PROVIDER,
        poll_seconds=20,
        schedule_every=60,
        should_stop=_stop_after(8),
        sleep=sleep,
        clock=lambda: now[0],
    )

    # At start, then once a minute; after queuing it polls again at once instead of sleeping.
    assert scheduled == [0.0, 60.0, 120.0]
    assert len(sleeps) == 7


def test_a_scheduling_error_does_not_stop_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_session: object, _settings: object) -> int:
        raise ValueError("boom")

    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: None)
    monkeypatch.setattr(background, "queue_scheduled_syncs", broken)
    sleeps: list[float] = []

    background.run_worker(
        lambda: cast(Session, WorkerSession()),
        SETTINGS,
        PROVIDER,
        should_stop=_stop_after(2),
        sleep=sleeps.append,
    )

    assert len(sleeps) == 2


def test_worker_cli_starts_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[object] = []

    code = sync_worker.main(
        session_factory=lambda: cast(Session, WorkerSession()),
        provider_factory=lambda: PROVIDER,
        worker=lambda *args: started.append(args),
    )

    assert code == 0
    assert len(started) == 1


def test_worker_cli_refuses_to_start_without_embeddings() -> None:
    def no_provider() -> EmbeddingProvider:
        raise HTTPException(status_code=503)

    started: list[object] = []
    stderr = io.StringIO()

    assert sync_worker.main(provider_factory=no_provider, worker=started.append, stderr=stderr) == 1
    assert "OPENAI_API_KEY" in stderr.getvalue()
    assert started == []
