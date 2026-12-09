import hashlib
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.oauth_state import OAuthState
from app.integrations.google.client import GOOGLE_API_MAX_ATTEMPTS, _retry_delay

logger = logging.getLogger(__name__)

OAUTH_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
OAUTH_STATE_TTL = timedelta(minutes=10)


@dataclass(frozen=True)
class OAuthAuthorization:
    url: str
    state: str


def google_redirect_uri(settings: Settings) -> str:
    """The callback URL; Google rejects the code exchange unless it matches the login URL's."""
    return f"{str(settings.backend_url).rstrip('/')}/api/v1/auth/google/callback"


class OAuthExchangeError(Exception):
    """Raised when Google rejects an OAuth request or response.

    status_code is set when Google answered; it is None for a network failure.
    """

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)

    @property
    def transient(self) -> bool:
        """True when retrying later may work; False when Google rejected the grant itself."""
        return self.status_code is None or self.status_code == 429 or self.status_code >= 500


class GoogleOAuthClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    def exchange_code(self, code: str) -> dict[str, object]:
        return self._post_token(
            {
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": google_redirect_uri(self.settings),
            },
            "Google authorization-code exchange failed",
        )

    def refresh_access_token(self, refresh_token: str) -> dict[str, object]:
        return self._post_token(
            {
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            "Google access-token refresh failed",
        )

    def revoke(self, token: str) -> None:
        """Revoke a token; revoking a refresh token also ends its access tokens."""
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(GOOGLE_REVOKE_URL, data={"token": token})
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise OAuthExchangeError("Google token revocation failed") from error

    def user_info(self, access_token: str) -> dict[str, object]:
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(
                    GOOGLE_USERINFO_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                response.raise_for_status()
                user_info = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise OAuthExchangeError("Google account information could not be retrieved") from error
        if not isinstance(user_info, dict):
            raise OAuthExchangeError("Google returned invalid account information")
        return user_info

    def _post_token(self, data: dict[str, str], failure_message: str) -> dict[str, object]:
        if not self.settings.oauth_client_id or not self.settings.oauth_client_secret:
            raise OAuthExchangeError("OAuth client credentials are not configured")
        request_data = {
            "client_id": self.settings.oauth_client_id,
            "client_secret": self.settings.oauth_client_secret,
            **data,
        }
        response = self._post_with_retries(request_data, failure_message)
        try:
            token_data = response.json()
        except ValueError as error:
            raise OAuthExchangeError(failure_message, status_code=response.status_code) from error
        if not isinstance(token_data, dict) or not isinstance(token_data.get("access_token"), str):
            raise OAuthExchangeError("Google returned an invalid token response")
        return token_data

    def _post_with_retries(self, data: dict[str, str], failure_message: str) -> httpx.Response:
        """POST to the token endpoint, retrying network errors, 429 and 5xx with backoff."""
        with httpx.Client(timeout=10.0, transport=self.transport) as client:
            for attempt in range(GOOGLE_API_MAX_ATTEMPTS):
                is_last_attempt = attempt == GOOGLE_API_MAX_ATTEMPTS - 1
                try:
                    response = client.post(GOOGLE_TOKEN_URL, data=data)
                except httpx.RequestError as error:
                    # Never log the request: it carries the client secret and tokens.
                    logger.warning(
                        "Google token request network error %s (attempt %d/%d)",
                        type(error).__name__,
                        attempt + 1,
                        GOOGLE_API_MAX_ATTEMPTS,
                    )
                    if is_last_attempt:
                        raise OAuthExchangeError(failure_message) from error
                    time.sleep(_retry_delay(attempt, None))
                    continue
                if response.status_code < 400:
                    return response
                logger.warning(
                    "Google token request -> %d (attempt %d/%d)",
                    response.status_code,
                    attempt + 1,
                    GOOGLE_API_MAX_ATTEMPTS,
                )
                rejected = OAuthExchangeError(failure_message, status_code=response.status_code)
                if not rejected.transient or is_last_attempt:
                    raise rejected
                time.sleep(_retry_delay(attempt, response))
        raise OAuthExchangeError(failure_message)


def create_oauth_authorization_url(
    session: Session,
    settings: Settings,
) -> OAuthAuthorization:
    if not settings.oauth_client_id:
        raise ValueError("OAuth client ID is not configured")

    raw_state = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    session.execute(delete(OAuthState).where(OAuthState.expires_at <= now))
    session.add(
        OAuthState(
            state_hash=hashlib.sha256(raw_state.encode()).hexdigest(),
            expires_at=now + OAUTH_STATE_TTL,
        )
    )
    session.commit()

    query_parameters = {
        "client_id": settings.oauth_client_id,
        "redirect_uri": google_redirect_uri(settings),
        "response_type": "code",
        "scope": " ".join(settings.oauth_scopes),
        "state": raw_state,
        "access_type": "offline",
        "include_granted_scopes": "true",
        # Google only issues a refresh token on the consent screen; without one, access
        # dies when the 1-hour access token expires (e.g. after disconnect + reconnect).
        "prompt": "consent",
    }
    query = urlencode(query_parameters)
    return OAuthAuthorization(url=f"{OAUTH_AUTHORIZATION_URL}?{query}", state=raw_state)


def consume_oauth_state(session: Session, raw_state: str) -> bool:
    state_hash = hashlib.sha256(raw_state.encode()).hexdigest()
    state = session.scalar(
        select(OAuthState).where(
            OAuthState.state_hash == state_hash,
            OAuthState.expires_at > datetime.now(UTC),
        )
    )
    if state is None:
        return False
    session.execute(delete(OAuthState).where(OAuthState.id == state.id))
    session.commit()
    return True


def exchange_authorization_code(settings: Settings, code: str) -> dict[str, object]:
    return GoogleOAuthClient(settings).exchange_code(code)
