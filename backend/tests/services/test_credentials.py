import io
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.cli import rotate_token_key
from app.core.config import Settings, get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.user import User
from app.integrations.google.client import GoogleApiError
from app.services.auth.credentials import (
    CredentialEncryptionError,
    GoogleAccountNotAllowedError,
    GoogleCredentialError,
    decrypt_credential,
    encrypt_credential,
    get_valid_google_access_token,
    persist_google_credentials,
    refresh_google_access_token,
    rotate_credentials,
)
from app.services.auth.oauth import OAuthExchangeError


class FakeSession:
    def __init__(self, scalar_values: list[object | None]) -> None:
        self.scalar_values = scalar_values
        self.added: list[object] = []
        self.commits = 0

    def scalar(self, statement: object) -> object | None:
        del statement
        return self.scalar_values.pop(0)

    def add(self, instance: object) -> None:
        self.added.append(instance)

    def flush(self) -> None:
        user = next(item for item in self.added if isinstance(item, User))
        user.id = uuid4()

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        pass


def test_credentials_round_trip_without_exposing_plaintext() -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())

    encrypted = encrypt_credential("access-token", settings)

    assert encrypted != "access-token"
    assert decrypt_credential(encrypted, settings) == "access-token"


def test_credentials_fail_with_missing_key() -> None:
    with pytest.raises(CredentialEncryptionError, match="not configured"):
        encrypt_credential("access-token", Settings(token_encryption_key=""))


def test_credentials_fail_with_wrong_key() -> None:
    first_settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    second_settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    encrypted = encrypt_credential("access-token", first_settings)

    with pytest.raises(CredentialEncryptionError, match="cannot be decrypted"):
        decrypt_credential(encrypted, second_settings)


def test_persist_google_credentials_encrypts_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    session = FakeSession([None, None])
    monkeypatch.setattr(
        "app.services.auth.credentials._google_user_info",
        lambda access_token, settings: {
            "sub": "google-id",
            "email": "user@example.com",
            "name": "User",
        },
    )

    connection = persist_google_credentials(
        cast(Session, session),
        settings,
        {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_in": 3600,
            "scope": "openid email",
        },
    )

    assert isinstance(connection, GoogleConnection)
    assert connection.access_token_encrypted != "access-token"
    assert connection.refresh_token_encrypted is not None
    assert decrypt_credential(connection.access_token_encrypted or "", settings) == "access-token"
    assert decrypt_credential(connection.refresh_token_encrypted, settings) == "refresh-token"
    assert connection.scopes == ["openid", "email"]
    assert session.commits == 1


@pytest.mark.parametrize(
    ("allowed", "environment", "email", "expected"),
    [
        (["owner@example.com"], "production", "owner@example.com", True),
        ([" Owner@Example.com "], "production", "OWNER@example.com", True),
        (["owner@example.com"], "production", "stranger@example.com", False),
        ([], "development", "anyone@example.com", True),
        ([], "production", "anyone@example.com", False),
    ],
)
def test_email_allowlist(allowed: list[str], environment: str, email: str, expected: bool) -> None:
    settings = Settings.model_validate({"allowed_emails": allowed, "environment": environment})

    assert settings.email_allowed(email) is expected


@pytest.mark.parametrize(
    ("owner", "environment", "email", "expected"),
    [
        ("owner@example.com", "production", "OWNER@example.com", True),
        ("owner@example.com", "production", "other@example.com", False),
        (None, "development", "anyone@example.com", True),
        (None, "production", "anyone@example.com", False),
    ],
)
def test_owner_check(owner: str | None, environment: str, email: str, expected: bool) -> None:
    settings = Settings.model_validate({"owner_email": owner, "environment": environment})

    assert settings.is_owner(email) is expected


@pytest.mark.parametrize(
    "user_info",
    [
        {"sub": "google-id", "email": "stranger@example.com"},
        {"sub": "google-id", "email": "owner@example.com", "email_verified": False},
    ],
)
def test_refused_google_account_stores_nothing(
    monkeypatch: pytest.MonkeyPatch, user_info: dict[str, object]
) -> None:
    settings = Settings(
        token_encryption_key=Fernet.generate_key().decode(),
        allowed_emails=["owner@example.com"],
    )
    session = FakeSession([None, None])
    monkeypatch.setattr("app.services.auth.credentials._google_user_info", lambda *_args: user_info)

    with pytest.raises(GoogleAccountNotAllowedError):
        persist_google_credentials(
            cast(Session, session), settings, {"access_token": "access-token"}
        )

    assert session.added == []
    assert session.commits == 0


def test_refresh_requires_a_refresh_token() -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )

    with pytest.raises(GoogleCredentialError, match="refresh token is unavailable"):
        refresh_google_access_token(cast(Session, FakeSession([])), settings, connection)


def test_refresh_updates_access_token_and_preserves_refresh_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    session = FakeSession([])
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        access_token_encrypted=encrypt_credential("old-access", settings),
        refresh_token_encrypted=encrypt_credential("refresh-token", settings),
        token_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        scopes=["openid"],
    )
    monkeypatch.setattr(
        "app.services.auth.credentials.GoogleOAuthClient.refresh_access_token",
        lambda _client, refresh_token: {
            "access_token": "new-access",
            "expires_in": 3600,
        },
    )

    assert (
        get_valid_google_access_token(cast(Session, session), settings, connection) == "new-access"
    )
    assert decrypt_credential(connection.refresh_token_encrypted or "", settings) == "refresh-token"
    assert session.commits == 1


def test_valid_access_token_is_not_refreshed(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        access_token_encrypted=encrypt_credential("access-token", settings),
        refresh_token_encrypted=encrypt_credential("refresh-token", settings),
        token_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        scopes=[],
    )
    monkeypatch.setattr(
        "app.services.auth.credentials.refresh_google_access_token",
        lambda *_args: pytest.fail("refresh should not be called"),
    )

    assert get_valid_google_access_token(cast(Session, FakeSession([])), settings, connection) == (
        "access-token"
    )


def test_refresh_failure_is_wrapped_without_committing(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    session = FakeSession([])
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        refresh_token_encrypted=encrypt_credential("refresh-token", settings),
        scopes=[],
    )
    monkeypatch.setattr(
        "app.services.auth.credentials.GoogleOAuthClient.refresh_access_token",
        lambda *_args: (_ for _ in ()).throw(OAuthExchangeError("revoked", status_code=400)),
    )

    with pytest.raises(GoogleCredentialError, match="refresh failed"):
        refresh_google_access_token(cast(Session, session), settings, connection)
    assert session.commits == 0


class RotationSession:
    def __init__(self, connections: list[GoogleConnection]) -> None:
        self.connections = connections
        self.commits = 0
        self.rollbacks = 0

    def scalars(self, statement: object) -> "RotationSession":
        del statement
        return self

    def all(self) -> list[GoogleConnection]:
        return self.connections

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def __enter__(self) -> "RotationSession":
        return self

    def __exit__(self, *_: object) -> None:
        pass


def _stored(settings: Settings, refresh: bool = True) -> GoogleConnection:
    return GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
        access_token_encrypted=encrypt_credential("access-token", settings),
        refresh_token_encrypted=encrypt_credential("refresh-token", settings) if refresh else None,
    )


def test_rotation_moves_tokens_to_the_new_key_so_the_old_key_can_be_dropped() -> None:
    old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    connections = [_stored(Settings(token_encryption_key=old_key)) for _ in range(2)]
    connections.append(_stored(Settings(token_encryption_key=old_key), refresh=False))
    both = Settings(token_encryption_key=f"{new_key}, {old_key}")
    # During the rotation window, old tokens still decrypt.
    assert decrypt_credential(connections[0].refresh_token_encrypted or "", both) == "refresh-token"
    session = RotationSession(connections)

    assert rotate_credentials(cast(Session, session), both) == 5

    new_only = Settings(token_encryption_key=new_key)
    for connection in connections:
        assert decrypt_credential(connection.access_token_encrypted or "", new_only) == (
            "access-token"
        )
    assert decrypt_credential(connections[0].refresh_token_encrypted or "", new_only) == (
        "refresh-token"
    )
    assert connections[2].refresh_token_encrypted is None
    assert session.commits == 1


def test_rotation_changes_nothing_when_the_old_key_was_dropped_too_early() -> None:
    old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    readable = _stored(Settings(token_encryption_key=new_key))
    unreadable = _stored(Settings(token_encryption_key=old_key))
    session = RotationSession([readable, unreadable])

    with pytest.raises(CredentialEncryptionError, match="any configured key"):
        rotate_credentials(cast(Session, session), Settings(token_encryption_key=new_key))

    assert (session.commits, session.rollbacks) == (0, 1)


def test_a_malformed_key_in_the_list_is_rejected() -> None:
    good = Fernet.generate_key().decode()
    with pytest.raises(CredentialEncryptionError, match="invalid"):
        encrypt_credential("access-token", Settings(token_encryption_key=f"{good},not-a-key"))


def test_rotate_command_reports_failure_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", new_key)
    get_settings.cache_clear()
    session = RotationSession([_stored(Settings(token_encryption_key=old_key))])

    stdout, stderr = io.StringIO(), io.StringIO()

    exit_code = rotate_token_key.main(lambda: cast(Session, session), stdout, stderr)

    error = stderr.getvalue()
    assert exit_code == 1
    assert error.startswith("Nothing was changed:")
    assert new_key not in error and old_key not in error

    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", f"{new_key},{old_key}")
    get_settings.cache_clear()
    assert rotate_token_key.main(lambda: cast(Session, session), stdout, stderr) == 0
    assert "Re-encrypted 2 stored tokens" in stdout.getvalue()


@pytest.mark.parametrize(
    ("status_code", "kind"), [(None, "transient"), (503, "transient"), (429, "rate_limit")]
)
def test_refresh_reports_a_google_outage_without_asking_to_reconnect(
    monkeypatch: pytest.MonkeyPatch, status_code: int | None, kind: str
) -> None:
    settings = Settings(token_encryption_key=Fernet.generate_key().decode())
    session = FakeSession([])
    connection = _stored(settings)
    monkeypatch.setattr(
        "app.services.auth.credentials.GoogleOAuthClient.refresh_access_token",
        lambda *_args: (_ for _ in ()).throw(
            OAuthExchangeError("Google access-token refresh failed", status_code=status_code)
        ),
    )

    with pytest.raises(GoogleApiError) as raised:
        refresh_google_access_token(cast(Session, session), settings, connection)

    assert raised.value.kind == kind
    assert not isinstance(raised.value, GoogleCredentialError)
    assert session.commits == 0
