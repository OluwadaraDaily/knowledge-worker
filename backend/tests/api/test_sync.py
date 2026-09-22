from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.routes import google_drive as google_drive_module
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.session import get_session
from app.main import create_app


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
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )


def test_start_sync_returns_persisted_run_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app()
    connection = _connection()
    session = SyncSession(connection)
    run = _run(connection.user_id)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_embedding_provider] = lambda: FakeProvider()
    monkeypatch.setattr(
        google_drive_module,
        "run_initial_sync",
        lambda _session, _settings, _connection, _provider: run,
    )

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.post("/api/v1/drive/sync")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["status"] == "completed"
    assert response.json()["documents_indexed"] == 2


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
