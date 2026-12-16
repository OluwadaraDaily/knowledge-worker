import io
import logging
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


PROVIDER = cast(EmbeddingProvider, FakeProvider())
SETTINGS = cast(Settings, object())


def _stop_after(polls: int) -> Any:
    calls = iter(range(polls + 1))
    return lambda: next(calls) == polls


def test_worker_runs_the_claimed_run_with_its_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = connection()
    run = SyncRun(id=uuid4(), user_id=conn.user_id, google_connection_id=conn.id, status="running")
    processed: list[object] = []
    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: run)
    monkeypatch.setattr(
        background, "run_sync", lambda _s, _settings, c, _p, r: processed.append((c, r))
    )

    worked = background.process_next_sync_run(
        cast(Session, WorkerSession(conn)), SETTINGS, PROVIDER
    )

    assert worked is True
    assert processed == [(conn, run)]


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


def test_worker_fails_a_claimed_run_that_an_error_left_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = SyncRun(id=uuid4(), user_id=uuid4(), google_connection_id=uuid4(), status="running")
    sessions: list[WorkerSession] = []
    released: list[tuple[object, object]] = []

    class BrokenSession(WorkerSession):
        def get(self, _model: type, _id: object) -> object:
            raise OperationalError("SELECT", {}, Exception("connection lost"))

    def factory() -> Session:
        sessions.append(BrokenSession() if not sessions else WorkerSession())
        return cast(Session, sessions[-1])

    monkeypatch.setattr(background, "claim_next_sync_run", lambda _session: run)
    monkeypatch.setattr(
        background,
        "fail_claimed_sync_run",
        lambda session, run_id: released.append((session, run_id)),
    )

    background.run_worker(
        factory, SETTINGS, PROVIDER, should_stop=_stop_after(1), sleep=lambda _s: None
    )

    # Released through a fresh session, since the error may have broken the first one.
    assert released == [(sessions[1], run.id)]


def test_worker_cli_recovers_interrupted_runs_then_starts_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sync_worker, "fail_interrupted_sync_runs", lambda _session: 2)
    started: list[object] = []

    code = sync_worker.main(
        session_factory=lambda: cast(Session, WorkerSession()),
        provider_factory=lambda: PROVIDER,
        worker=lambda *args: started.append(args),
    )

    assert code == 0
    assert len(started) == 1


def test_worker_cli_refuses_to_start_without_embeddings_or_a_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_provider() -> EmbeddingProvider:
        raise HTTPException(status_code=503)

    def no_database(_session: object) -> int:
        raise OperationalError("SELECT", {}, Exception("password=secret"))

    started: list[object] = []
    stderr = io.StringIO()
    assert sync_worker.main(provider_factory=no_provider, worker=started.append, stderr=stderr) == 1
    assert "OPENAI_API_KEY" in stderr.getvalue()

    monkeypatch.setattr(sync_worker, "fail_interrupted_sync_runs", no_database)
    stderr = io.StringIO()
    code = sync_worker.main(
        session_factory=lambda: cast(Session, WorkerSession()),
        provider_factory=lambda: PROVIDER,
        worker=started.append,
        stderr=stderr,
    )
    assert code == 1
    assert "database is unavailable" in stderr.getvalue()
    assert "secret" not in stderr.getvalue()
    assert started == []
