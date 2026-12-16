from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.dependencies.google import get_optional_google_connection
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_session
from app.services.demo.limits import DemoChatLimiter
from app.services.demo.sessions import DEMO_COOKIE, demo_session_valid, demo_user_id


@dataclass(frozen=True, slots=True)
class Viewer:
    """Whose documents a read-only request uses: the signed-in account's, or the demo's."""

    user_id: UUID
    demo: bool


def get_optional_viewer(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection | None, Depends(get_optional_google_connection)],
    demo_session: Annotated[str | None, Cookie(alias=DEMO_COOKIE)] = None,
) -> Viewer | None:
    """A Google sign-in wins over a demo cookie; None when there is neither."""
    if connection is not None:
        return Viewer(user_id=connection.user_id, demo=False)
    if demo_session and demo_session_valid(demo_session, get_settings()):
        user_id = demo_user_id(session)
        if user_id is not None:
            return Viewer(user_id=user_id, demo=True)
    return None


def require_viewer(
    viewer: Annotated[Viewer | None, Depends(get_optional_viewer)],
) -> Viewer:
    if viewer is None:
        raise HTTPException(status_code=401, detail="Google account is not connected")
    return viewer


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
    viewer: Annotated[Viewer, Depends(require_viewer)],
    limiter: Annotated[DemoChatLimiter, Depends(get_demo_chat_limiter)],
) -> Viewer:
    """require_viewer plus the demo caps; signed-in accounts are not capped."""
    if viewer.demo:
        # Behind a proxy this is the proxy's address unless uvicorn runs with --proxy-headers.
        hit = limiter.take(request.client.host if request.client else "unknown")
        if hit is not None:
            raise HTTPException(status_code=429, detail=LIMIT_MESSAGES[hit])
    return viewer
