from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.google import get_optional_google_connection
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_session
from app.services.conversations.store import Owner
from app.services.demo.limits import DemoChatLimiter
from app.services.demo.sessions import DEMO_COOKIE, demo_session_id, demo_user_id


@dataclass(frozen=True, slots=True)
class Viewer:
    """Whose documents a read-only request uses: the signed-in account's, or the demo's."""

    user_id: UUID
    demo: bool
    # Set for demo visitors: they share the demo user, so their own data is keyed by this.
    demo_session: str | None = None

    @property
    def owner(self) -> Owner:
        """Who saved chats belong to: the user, or for the demo, this visitor's session."""
        return Owner(user_id=self.user_id, demo_session=self.demo_session)


def get_optional_viewer(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection | None, Depends(get_optional_google_connection)],
    demo_session: Annotated[str | None, Cookie(alias=DEMO_COOKIE)] = None,
) -> Viewer | None:
    """A Google sign-in wins over a demo cookie; None when there is neither."""
    if connection is not None:
        return Viewer(user_id=connection.user_id, demo=False)
    session_id = demo_session_id(demo_session, get_settings()) if demo_session else None
    if session_id is not None:
        user_id = demo_user_id(session)
        if user_id is not None:
            return Viewer(user_id=user_id, demo=True, demo_session=session_id)
    return None


def require_viewer(
    viewer: Annotated[Viewer | None, Depends(get_optional_viewer)],
) -> Viewer:
    if viewer is None:
        raise HTTPException(status_code=401, detail="Google account is not connected")
    return viewer


DEMO_UNAVAILABLE = "The demo is not available right now"

LIMIT_MESSAGES = {
    "address": "You've asked a lot of demo questions this hour. Try again later.",
    "day": "The demo has answered all the questions it can for today. Try again tomorrow.",
}


@lru_cache(maxsize=1)
def get_demo_chat_limiter() -> DemoChatLimiter:
    settings = get_settings()
    return DemoChatLimiter(settings.demo_chats_per_address_per_hour, settings.demo_chats_per_day)


def require_chat_viewer(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_viewer)],
    limiter: Annotated[DemoChatLimiter, Depends(get_demo_chat_limiter)],
) -> Viewer:
    """require_viewer plus the demo caps; signed-in accounts are not capped."""
    if viewer.demo:
        # Behind a proxy this is the proxy's address unless uvicorn runs with --proxy-headers.
        try:
            hit = limiter.take(session, request.client.host if request.client else "unknown")
        except SQLAlchemyError as error:
            # Without the count the cap can't be enforced, so refuse rather than spend.
            raise HTTPException(status_code=503, detail=DEMO_UNAVAILABLE) from error
        if hit is not None:
            raise HTTPException(status_code=429, detail=LIMIT_MESSAGES[hit])
    return viewer
