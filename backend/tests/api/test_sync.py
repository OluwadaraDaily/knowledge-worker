from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.routes import google_drive as google_drive_module
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.db.session import get_session
from app.main import create_app
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization import background as sync_background
from app.services.synchronization.run_lifecycle import SyncAlreadyRunningError


class SyncSession:
    def __init__(self, connection: GoogleConnection, run: SyncRun | None = None) -> None:
        self.connection = connection
        self.run = run
        self.scalar_calls = 0

    def scalar(self, _statement: object) -> object:
        self.scalar_calls += 1
        return self.connection if self.scalar_calls == 1 else self.run


class FakeProvider:
    model = "test-model"
    dimensions = 2


def _connection() -> GoogleConnection:
    return GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="account",
        email="user@example.com",
        scopes=[],
    )


def _run(user_id: UUID) -> SyncRun:
    return SyncRun(
        id=uuid4(),
        user_id=user_id,
        status="completed",
        sync_type="initial",
        documents_discovered=2,
        documents_ingested=2,
        documents_indexed=2,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
        files_unsupported=0,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )


def _client_call(app_session: object, method: str, path: str, connection: GoogleConnection) -> Any:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: app_session
    app.dependency_overrides[get_embedding_provider] = lambda: FakeProvider()
    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            return test_client.request(method, path)
    finally:
        app.dependency_overrides.clear()


def test_start_sync_returns_the_pending_run_and_processes_it_in_the_background(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    run = _run(connection.user_id)
    run.status = "pending"
    scheduled: list[tuple[object, ...]] = []
    monkeypatch.setattr(google_drive_module, "create_sync_run", lambda _session, _user: run)
    monkeypatch.setattr(
        google_drive_module, "run_sync_in_background", lambda *args: scheduled.append(args)
    )

    response = _client_call(SyncSession(connection), "POST", "/api/v1/drive/sync", connection)

    assert response.status_code == 202
    assert response.json()["id"] == str(run.id)
    assert response.json()["status"] == "pending"
    assert scheduled[0][:2] == (run.id, connection.id)


def test_start_sync_rejects_a_second_concurrent_run(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = _connection()

    def already_running(_session: object, _user: object) -> SyncRun:
        raise SyncAlreadyRunningError("A synchronization run is already in progress")

    monkeypatch.setattr(google_drive_module, "create_sync_run", already_running)

    response = _client_call(SyncSession(connection), "POST", "/api/v1/drive/sync", connection)

    assert response.status_code == 409
    assert response.json() == {"detail": "A synchronization run is already in progress"}


def test_latest_sync_run_returns_the_newest_run_or_404() -> None:
    connection = _connection()
    run = _run(connection.user_id)
    run.failures = [
        SyncRunFailure(
            google_file_id="doc-9", title="Budget", stage="ingestion", reason="rate_limit"
        )
    ]

    found = _client_call(
        SyncSession(connection, run), "GET", "/api/v1/drive/sync/runs/latest", connection
    )
    missing = _client_call(
        SyncSession(connection, None), "GET", "/api/v1/drive/sync/runs/latest", connection
    )

    assert found.status_code == 200
    assert found.json()["id"] == str(run.id)
    assert found.json()["failures"] == [
        {
            "google_file_id": "doc-9",
            "title": "Budget",
            "web_url": None,
            "stage": "ingestion",
            "reason": "rate_limit",
        }
    ]
    assert missing.status_code == 404
    assert missing.json() == {"detail": "No synchronization has run yet"}


def test_background_sync_processes_the_created_run_with_its_own_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _connection()
    run = _run(connection.user_id)
    processed: list[object] = []

    class BackgroundSession:
        def __init__(self, _engine: object) -> None:
            pass

        def __enter__(self) -> "BackgroundSession":
            return self

        def __exit__(self, *_args: object) -> None:
            pass

        def get(self, model: type, _id: UUID) -> object:
            return run if model is SyncRun else connection

    monkeypatch.setattr(sync_background, "get_engine", lambda: object())
    monkeypatch.setattr(sync_background, "Session", BackgroundSession)
    monkeypatch.setattr(
        sync_background,
        "run_sync",
        lambda _session, _settings, conn, _provider, given_run: processed.append((conn, given_run)),
    )

    sync_background.run_sync_in_background(
        run.id, connection.id, cast(EmbeddingProvider, FakeProvider())
    )

    assert processed == [(connection, run)]


def test_sync_progress_is_scoped_to_the_connected_user() -> None:
    app = create_app()
    connection = _connection()
    session = SyncSession(connection, run=None)
    app.dependency_overrides[get_session] = lambda: session

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.get(f"/api/v1/drive/sync/runs/{uuid4()}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    assert response.json() == {"detail": "Synchronization run was not found"}
