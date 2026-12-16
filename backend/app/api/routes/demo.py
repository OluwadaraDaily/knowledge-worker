from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.viewer import DEMO_UNAVAILABLE, Viewer, require_viewer
from app.core.config import get_settings
from app.db.session import get_session
from app.services.auth.credentials import CredentialEncryptionError
from app.services.demo.documents import find_demo_document, list_demo_documents
from app.services.demo.sessions import (
    DEMO_COOKIE,
    DEMO_SESSION_SECONDS,
    demo_user_id,
    new_demo_session,
)

demo_router = APIRouter(prefix="/demo")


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


class DemoDocumentSummary(BaseModel):
    slug: str
    title: str


class DemoDocumentResponse(DemoDocumentSummary):
    content: str


def require_demo_viewer(viewer: Annotated[Viewer, Depends(require_viewer)]) -> Viewer:
    """The sample docs are for the demo; a signed-in account has its own documents."""
    if not viewer.demo:
        raise HTTPException(status_code=403, detail="The sample documents are part of the demo")
    return viewer


@demo_router.get(
    "/documents", response_model=list[DemoDocumentSummary], summary="List the sample documents"
)
def get_demo_documents(
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_demo_viewer)],
) -> list[DemoDocumentSummary]:
    return [
        DemoDocumentSummary(slug=document.slug, title=document.title)
        for document in list_demo_documents(session, viewer.user_id)
    ]


@demo_router.get(
    "/documents/{slug}", response_model=DemoDocumentResponse, summary="Read one sample document"
)
def get_demo_document(
    slug: str,
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_demo_viewer)],
) -> DemoDocumentResponse:
    document = find_demo_document(session, viewer.user_id, slug)
    if document is None:
        raise HTTPException(status_code=404, detail="That sample document was not found")
    return DemoDocumentResponse(slug=document.slug, title=document.title, content=document.content)
