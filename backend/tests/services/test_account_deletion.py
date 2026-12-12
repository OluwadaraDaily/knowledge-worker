from typing import cast
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
from sqlalchemy.sql import ClauseElement

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.services.account_deletion import delete_all_user_data
from app.services.auth.credentials import encrypt_credential
from app.services.auth.oauth import GoogleOAuthClient, OAuthExchangeError
from app.services.synchronization.run_lifecycle import SyncAlreadyRunningError

SETTINGS = Settings(token_encryption_key=Fernet.generate_key().decode())


class FakeSession:
    def __init__(self, active_run: SyncRun | None = None) -> None:
        self.active_run = active_run
        self.executed: list[str] = []
        self.commits = 0

    def scalar(self, _statement: object) -> SyncRun | None:
        return self.active_run

    def execute(self, statement: ClauseElement) -> None:
        self.executed.append(str(statement))

    def commit(self) -> None:
        self.commits += 1


class FakeOAuthClient:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.revoked: list[str] = []

    def revoke(self, token: str) -> None:
        if self.fail:
            raise OAuthExchangeError("Google token revocation failed")
        self.revoked.append(token)


def _connection() -> GoogleConnection:
    return GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="me@example.com",
        scopes=[],
        refresh_token_encrypted=encrypt_credential("refresh-token", SETTINGS),
    )


def _delete(session: FakeSession, client: FakeOAuthClient) -> bool:
    return delete_all_user_data(
        cast(Session, session), SETTINGS, _connection(), cast(GoogleOAuthClient, client)
    )


def test_revokes_google_access_then_deletes_the_user_and_everything_cascading() -> None:
    session = FakeSession()
    client = FakeOAuthClient()

    assert _delete(session, client) is True

    assert client.revoked == ["refresh-token"]
    [statement] = session.executed
    assert statement.startswith("DELETE FROM users")
    assert session.commits == 1


def test_deletes_local_data_even_when_google_cannot_revoke(
    caplog: pytest.LogCaptureFixture,
) -> None:
    session = FakeSession()

    assert _delete(session, FakeOAuthClient(fail=True)) is False

    assert session.executed and session.executed[0].startswith("DELETE FROM users")
    assert "Google access could not be revoked: OAuthExchangeError" in caplog.text
    assert "refresh-token" not in caplog.text


def test_refuses_while_a_sync_is_running() -> None:
    session = FakeSession(active_run=SyncRun(status="running"))
    client = FakeOAuthClient()

    with pytest.raises(SyncAlreadyRunningError):
        _delete(session, client)

    assert client.revoked == []
    assert session.executed == []
    assert session.commits == 0
