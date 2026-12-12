from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import (
    GoogleDriveVerifier,
)
from app.services.auth.credentials import GoogleCredentialError
from app.services.google_drive import drive_access, google_connections
from tests.services.google_drive.fakes import FakeDriveClient, FakeSession


def test_verify_google_drive_connection_uses_injected_drive_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = FakeSession()
    session_as_orm = cast(Session, session)
    fake_drive_client = FakeDriveClient()
    drive_client: GoogleDriveVerifier = fake_drive_client

    def fake_get_valid_google_access_token(
        given_session: Session,
        given_settings: Settings,
        given_connection: GoogleConnection,
    ) -> str:
        assert given_session is session_as_orm
        assert given_settings is settings
        assert given_connection is connection
        return "access-token"

    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        fake_get_valid_google_access_token,
    )

    google_connections.verify_google_drive_connection(
        session_as_orm, settings, connection, drive_client
    )

    assert fake_drive_client.access_tokens == ["access-token"]


def test_google_drive_request_refreshes_after_token_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("expired token", kind="authentication", status_code=401)
    ]
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )
    monkeypatch.setattr(
        drive_access,
        "refresh_google_access_token",
        lambda *_args: "fresh-token",
    )

    google_connections.verify_google_drive_connection(
        cast(Session, FakeSession()),
        settings,
        connection,
        fake_drive_client,
    )

    assert fake_drive_client.access_tokens == ["expired-token", "fresh-token"]


def test_google_drive_request_surfaces_refresh_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("revoked token", kind="authentication", status_code=401)
    ]
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )
    monkeypatch.setattr(
        drive_access,
        "refresh_google_access_token",
        lambda *_args: (_ for _ in ()).throw(
            GoogleCredentialError("Google access-token refresh failed")
        ),
    )

    with pytest.raises(GoogleCredentialError, match="refresh failed"):
        google_connections.verify_google_drive_connection(
            cast(Session, FakeSession()),
            settings,
            connection,
            fake_drive_client,
        )


def test_google_drive_request_refreshes_at_most_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("expired token", kind="authentication", status_code=401),
        GoogleApiError("refreshed token rejected", kind="authentication", status_code=401),
    ]
    refresh_calls = 0
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )

    def fake_refresh(*_args: object) -> str:
        nonlocal refresh_calls
        refresh_calls += 1
        return "fresh-token"

    monkeypatch.setattr(drive_access, "refresh_google_access_token", fake_refresh)

    with pytest.raises(GoogleApiError, match="rejected"):
        google_connections.verify_google_drive_connection(
            cast(Session, FakeSession()),
            settings,
            connection,
            fake_drive_client,
        )

    assert refresh_calls == 1
    assert fake_drive_client.access_tokens == ["expired-token", "fresh-token"]


def test_verify_google_drive_connection_propagates_credential_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: (_ for _ in ()).throw(GoogleCredentialError("refresh failed")),
    )
    with pytest.raises(GoogleCredentialError, match="refresh failed"):
        google_connections.verify_google_drive_connection(
            cast(Session, FakeSession()), settings, connection
        )


def test_disconnect_google_connection_deletes_and_commits() -> None:
    session = FakeSession()
    connection = GoogleConnection(
        id=UUID(int=1),
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )

    google_connections.disconnect_google_connection(cast(Session, session), connection)

    assert len(session.executed_statements) == 1
    assert session.commits == 1
