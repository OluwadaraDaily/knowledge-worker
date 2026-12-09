from datetime import UTC, datetime, timedelta
from typing import cast
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl
from sqlalchemy.orm import Session

from app.api.routes import google_auth as google_auth_module
from app.core.config import Settings
from app.db.models.oauth_state import OAuthState
from app.db.session import get_session
from app.main import create_app
from app.services.auth import oauth
from app.services.auth.oauth import (
    GoogleOAuthClient,
    OAuthExchangeError,
    consume_oauth_state,
    create_oauth_authorization_url,
)


class FakeSession:
    def __init__(self) -> None:
        self.records: list[OAuthState] = []
        self.commits = 0

    def add(self, record: OAuthState) -> None:
        self.records.append(record)

    def commit(self) -> None:
        self.commits += 1

    def scalar(self, statement: object) -> OAuthState | None:
        del statement
        return self.records[0] if self.records else None

    def execute(self, statement: object) -> object:
        del statement
        self.records.clear()
        return object()


class ExpiringStateSession(FakeSession):
    def execute(self, statement: object) -> object:
        del statement
        now = datetime.now(UTC)
        self.records = [record for record in self.records if record.expires_at > now]
        return object()


def test_create_oauth_authorization_url_stores_hashed_expiring_state() -> None:
    session = FakeSession()
    settings = Settings(
        backend_url=AnyHttpUrl("http://127.0.0.1:8000"),
        oauth_client_id="client-id",
    )

    authorization = create_oauth_authorization_url(cast(Session, session), settings)

    parsed = urlparse(authorization.url)
    query = parse_qs(parsed.query)
    raw_state = query["state"][0]

    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["client-id"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8000/api/v1/auth/google/callback"]
    assert query["response_type"] == ["code"]
    assert set(query["scope"][0].split()) == set(settings.oauth_scopes)
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert raw_state
    assert session.commits == 1
    assert len(session.records) == 1
    assert session.records[0].state_hash != raw_state
    assert session.records[0].expires_at > datetime.now(UTC)


def test_code_exchange_sends_the_same_redirect_uri_as_the_login_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Google rejects the exchange when these differ, so every login would fail.
    settings = Settings(
        backend_url=AnyHttpUrl("https://pkw.example.com/"),
        oauth_client_id="client-id",
    )
    login_url = create_oauth_authorization_url(cast(Session, FakeSession()), settings).url
    sent: list[dict[str, str]] = []

    def capture(
        _client: GoogleOAuthClient, data: dict[str, str], _message: str
    ) -> dict[str, object]:
        sent.append(data)
        return {"access_token": "token"}

    monkeypatch.setattr(GoogleOAuthClient, "_post_token", capture)

    GoogleOAuthClient(settings).exchange_code("auth-code")

    assert [data["redirect_uri"] for data in sent] == parse_qs(urlparse(login_url).query)[
        "redirect_uri"
    ]
    assert sent[0]["redirect_uri"] == "https://pkw.example.com/api/v1/auth/google/callback"


def test_create_oauth_authorization_url_requires_client_id() -> None:
    settings = Settings(oauth_client_id="")

    with pytest.raises(ValueError, match="OAuth client ID is not configured"):
        create_oauth_authorization_url(cast(Session, FakeSession()), settings)


def test_create_oauth_authorization_url_deletes_expired_states() -> None:
    now = datetime.now(UTC)
    session = ExpiringStateSession()
    session.records = [
        OAuthState(state_hash="expired-state", expires_at=now - timedelta(seconds=1)),
        OAuthState(state_hash="valid-state", expires_at=now + timedelta(minutes=1)),
    ]
    settings = Settings(oauth_client_id="client-id")

    create_oauth_authorization_url(cast(Session, session), settings)

    state_hashes = {record.state_hash for record in session.records}
    assert "expired-state" not in state_hashes
    assert "valid-state" in state_hashes
    assert len(session.records) == 2
    assert session.commits == 1


def test_consume_oauth_state_is_one_time() -> None:
    session = FakeSession()
    settings = Settings(oauth_client_id="client-id")
    authorization = create_oauth_authorization_url(cast(Session, session), settings)

    assert consume_oauth_state(cast(Session, session), authorization.state) is True
    assert consume_oauth_state(cast(Session, session), authorization.state) is False


def test_start_google_oauth_redirects_to_google(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession()
    application = create_app()
    application.dependency_overrides[get_session] = lambda: session
    monkeypatch.setattr(
        google_auth_module,
        "get_settings",
        lambda: Settings(
            backend_url=AnyHttpUrl("http://127.0.0.1:8000"),
            oauth_client_id="client-id",
        ),
    )

    with TestClient(application, follow_redirects=False) as client:
        response = client.get("/api/v1/auth/google/start")
    application.dependency_overrides.clear()

    assert response.status_code == 307
    assert response.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert session.commits == 1


def _token_client(
    monkeypatch: pytest.MonkeyPatch, replies: list[httpx.Response | Exception]
) -> tuple[GoogleOAuthClient, list[httpx.Request]]:
    """A client whose token endpoint answers with `replies` in order; sleeps are skipped."""
    monkeypatch.setattr(oauth.time, "sleep", lambda _seconds: None)
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    settings = Settings(oauth_client_id="client-id", oauth_client_secret="client-secret")
    return GoogleOAuthClient(settings, httpx.MockTransport(handle)), requests


def test_token_refresh_retries_a_google_outage_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, requests = _token_client(
        monkeypatch,
        [
            httpx.ConnectError("connection reset"),
            httpx.Response(503),
            httpx.Response(200, json={"access_token": "new-access", "expires_in": 3600}),
        ],
    )

    assert client.refresh_access_token("refresh-token")["access_token"] == "new-access"
    assert len(requests) == 3


def test_token_refresh_does_not_retry_a_revoked_grant(monkeypatch: pytest.MonkeyPatch) -> None:
    client, requests = _token_client(
        monkeypatch, [httpx.Response(400, json={"error": "invalid_grant"})]
    )

    with pytest.raises(OAuthExchangeError) as raised:
        client.refresh_access_token("refresh-token")

    assert len(requests) == 1
    assert (raised.value.status_code, raised.value.transient) == (400, False)


def test_token_refresh_gives_up_after_bounded_retries_without_logging_secrets(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    client, requests = _token_client(monkeypatch, [httpx.Response(429)] * 3)

    with pytest.raises(OAuthExchangeError) as raised:
        client.refresh_access_token("refresh-token")

    assert len(requests) == 3
    assert (raised.value.status_code, raised.value.transient) == (429, True)
    assert "Google token request -> 429 (attempt 3/3)" in caplog.text
    assert "refresh-token" not in caplog.text and "client-secret" not in caplog.text
