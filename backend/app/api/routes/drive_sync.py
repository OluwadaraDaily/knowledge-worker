"""Start Drive syncs and report their progress."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import require_google_connection
from app.api.schemas.google_drive import (
    SyncRunResponse,
)
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.session import get_session
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization.background import run_sync_in_background
from app.services.synchronization.run_lifecycle import (
    SyncAlreadyRunningError,
    create_sync_run,
)

drive_sync_router = APIRouter(prefix="/drive")


def _sync_run_response(run: object) -> SyncRunResponse:
    return SyncRunResponse.model_validate(run, from_attributes=True)


@drive_sync_router.post(
    "/sync",
    response_model=SyncRunResponse,
    status_code=202,
    summary="Start an initial full synchronization in the background",
)
def start_google_drive_sync(
    background_tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> SyncRunResponse:
    try:
        run = create_sync_run(session, connection.user_id)
    except SyncAlreadyRunningError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    # shortcut: in-process background task; a server restart interrupts the run (it is
    # marked failed on the next start). Move to a job queue if syncs must survive restarts.
    background_tasks.add_task(run_sync_in_background, run.id, connection.id, provider)
    return _sync_run_response(run)


@drive_sync_router.get(
    "/sync/runs/latest",
    response_model=SyncRunResponse,
    summary="Return the most recent synchronization run",
)
def get_latest_google_drive_sync_run(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> SyncRunResponse:
    run = session.scalar(
        select(SyncRun)
        .where(SyncRun.user_id == connection.user_id)
        .order_by(SyncRun.created_at.desc())
        .limit(1)
    )
    if run is None:
        raise HTTPException(status_code=404, detail="No synchronization has run yet")
    return _sync_run_response(run)


@drive_sync_router.get(
    "/sync/runs/{run_id}",
    response_model=SyncRunResponse,
    summary="Return synchronization progress",
)
def get_google_drive_sync_run(
    run_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> SyncRunResponse:
    run = session.scalar(
        select(SyncRun).where(
            SyncRun.id == run_id,
            SyncRun.user_id == connection.user_id,
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Synchronization run was not found")
    return _sync_run_response(run)
