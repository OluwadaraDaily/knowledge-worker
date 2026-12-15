from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies.google import get_optional_google_connection
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_session
from app.services.demo.sessions import DEMO_COOKIE, demo_session_valid, demo_user_id


@dataclass(frozen=True, slots=True)
class Viewer:
    """Whose documents a read-only request uses: the signed-in account's, or the demo's."""

    user_id: UUID
    demo: bool


def require_viewer(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection | None, Depends(get_optional_google_connection)],
    demo_session: Annotated[str | None, Cookie(alias=DEMO_COOKIE)] = None,
) -> Viewer:
    """A Google sign-in wins over a demo cookie; neither is a 401."""
    if connection is not None:
        return Viewer(user_id=connection.user_id, demo=False)
    if demo_session and demo_session_valid(demo_session, get_settings()):
        user_id = demo_user_id(session)
        if user_id is not None:
            return Viewer(user_id=user_id, demo=True)
    raise HTTPException(status_code=401, detail="Google account is not connected")
