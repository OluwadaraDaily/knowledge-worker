from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies.google import get_optional_google_connection
from app.api.dependencies.viewer import Viewer, get_optional_viewer
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection

viewer_router = APIRouter()


class ViewerResponse(BaseModel):
    kind: Literal["google", "demo", "none"]
    is_owner: bool = False


@viewer_router.get(
    "/viewer", response_model=ViewerResponse, summary="Who is using the app, so the UI can adapt"
)
def get_viewer(
    viewer: Annotated[Viewer | None, Depends(get_optional_viewer)],
    connection: Annotated[GoogleConnection | None, Depends(get_optional_google_connection)],
) -> ViewerResponse:
    if viewer is None:
        return ViewerResponse(kind="none")
    if viewer.demo or connection is None:
        return ViewerResponse(kind="demo")
    return ViewerResponse(kind="google", is_owner=get_settings().is_owner(connection.email))
