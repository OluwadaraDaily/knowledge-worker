from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.google import get_optional_google_connection
from app.api.routes import google_auth as google_auth_module
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_session
from app.main import create_app
from app.services.synchronization.run_lifecycle import SyncAlreadyRunningError


def _delete_data(monkeypatch: pytest.MonkeyPatch, outcome: Exception | None) -> Any:
    connection = GoogleConnection(
        id=uuid4(), user_id=uuid4(), google_account_id="g", email="me@example.com", scopes=[]
    )

    def delete_all_user_data(*_args: object) -> bool:
        if outcome is not None:
            raise outcome
        return True

    monkeypatch.setattr(google_auth_module, "delete_all_user_data", delete_all_user_data)
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    app.dependency_overrides[get_optional_google_connection] = lambda: connection
    try:
        with TestClient(app) as client:
            client.cookies.set("google_connection_id", str(connection.id))
            return client.delete("/api/v1/auth/google/data")
    finally:
        app.dependency_overrides.clear()


def test_delete_all_data_clears_the_connection_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _delete_data(monkeypatch, None)

    assert response.status_code == 204
    assert 'google_connection_id="";' in response.headers["set-cookie"]


def test_delete_all_data_is_refused_during_a_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _delete_data(
        monkeypatch, SyncAlreadyRunningError("Wait for the running sync to finish, then try again")
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Wait for the running sync to finish, then try again"}
