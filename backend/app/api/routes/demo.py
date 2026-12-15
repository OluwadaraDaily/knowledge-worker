from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session
from app.services.auth.credentials import CredentialEncryptionError
from app.services.demo.sessions import (
    DEMO_COOKIE,
    DEMO_SESSION_SECONDS,
    demo_user_id,
    new_demo_session,
)

demo_router = APIRouter(prefix="/demo")

DEMO_UNAVAILABLE = "The demo is not available right now"


@demo_router.post("/session", status_code=204, summary="Start a demo session on the sample docs")
def start_demo_session(session: Annotated[Session, Depends(get_session)]) -> Response:
    settings = get_settings()
    try:
        if demo_user_id(session) is None:
            raise HTTPException(status_code=503, detail=DEMO_UNAVAILABLE)
        token = new_demo_session(settings)
    except (SQLAlchemyError, CredentialEncryptionError) as error:
        raise HTTPException(status_code=503, detail=DEMO_UNAVAILABLE) from error
    response = Response(status_code=204)
    response.set_cookie(
        DEMO_COOKIE,
        token,
        max_age=DEMO_SESSION_SECONDS,
        httponly=True,
        secure=settings.environment == "production",
        samesite="lax",
    )
    return response
