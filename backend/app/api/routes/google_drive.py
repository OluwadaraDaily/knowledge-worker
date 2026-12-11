import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import require_google_connection
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.sync_run import SyncRun
from app.db.session import get_engine, get_session
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.google_drive.document_picks import (
    list_picked_documents,
    replace_picked_documents,
)
from app.services.google_drive.folder_cache import (
    MY_DRIVE_NAME,
    cached_drive_root_id,
    cached_google_drive_folders,
    cached_owned_google_docs,
)
from app.services.google_drive.folder_hierarchy import (
    GoogleFolderNode,
    build_google_folder_hierarchy,
)
from app.services.google_drive.folder_selection import (
    FolderSelectionValidationError,
    list_selected_folders,
    replace_selected_folders,
    validate_selected_folders,
)
from app.services.synchronization.full_sync import (
    SyncAlreadyRunningError,
    create_sync_run,
    find_live_sync_run,
    run_sync,
)

logger = logging.getLogger(__name__)


class GoogleFolderTreeResponse(BaseModel):
    id: str
    name: str
    children: list["GoogleFolderTreeResponse"] = Field(default_factory=list)


class SelectedFolderRequest(BaseModel):
    id: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=1024)


class SelectedFoldersRequest(BaseModel):
    folders: list[SelectedFolderRequest] = Field(default_factory=list, max_length=1000)


class SelectedFolderResponse(BaseModel):
    id: str
    name: str


class OwnedDocumentResponse(BaseModel):
    id: str
    name: str
    modified_at: datetime | None
    # Folder names from the top of My Drive down to the Doc's folder.
    path: list[str]
    # Selections that cover the Doc, nearest first: its folders, or My Drive for a Doc
    # directly in it (selecting My Drive never covers Docs inside folders).
    folder_ids: list[str]
    # Directly in My Drive, outside any folder: covered when My Drive is selected.
    in_my_drive: bool


class PickedDocumentRequest(BaseModel):
    # Drive ids are letters, digits, "-" and "_"; the id ends up in a Drive URL path.
    id: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=1024)


class PickedDocumentsRequest(BaseModel):
    documents: list[PickedDocumentRequest] = Field(default_factory=list, max_length=1000)


class SyncFailureResponse(BaseModel):
    google_file_id: str
    title: str
    web_url: str | None
    stage: str
    reason: str


class SyncRunResponse(BaseModel):
    id: UUID
    status: str
    sync_type: str
    documents_discovered: int
    documents_ingested: int
    documents_indexed: int
    documents_skipped: int
    documents_deleted: int
    documents_failed: int
    files_unsupported: int
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    failures: list[SyncFailureResponse] = Field(default_factory=list)


google_drive_router = APIRouter(prefix="/drive")


def _sync_run_response(run: object) -> SyncRunResponse:
    return SyncRunResponse.model_validate(run, from_attributes=True)


def _run_sync_in_background(run_id: UUID, connection_id: UUID, provider: EmbeddingProvider) -> None:
    """Process a created run with its own session; the request's session is closed."""
    with Session(get_engine()) as session:
        run = session.get(SyncRun, run_id)
        connection = session.get(GoogleConnection, connection_id)
        if run is None or connection is None:
            logger.error("Sync run %s could not start: run or connection is missing", run_id)
            return
        run_sync(session, get_settings(), connection, provider, run)


@google_drive_router.post(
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
    background_tasks.add_task(_run_sync_in_background, run.id, connection.id, provider)
    return _sync_run_response(run)


@google_drive_router.get(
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


@google_drive_router.get(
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


def _folder_node_response(node: GoogleFolderNode) -> GoogleFolderTreeResponse:
    return GoogleFolderTreeResponse(
        id=node.id,
        name=node.name,
        children=[_folder_node_response(child) for child in node.children],
    )


@google_drive_router.get(
    "/folders/tree",
    response_model=list[GoogleFolderTreeResponse],
    summary="Build the owned Google Drive folder hierarchy",
)
def get_google_drive_folder_tree(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    refresh: bool = Query(default=False, description="List Drive again instead of the cache"),
) -> list[GoogleFolderTreeResponse]:
    settings = get_settings()
    folder_tree = build_google_folder_hierarchy(
        cached_google_drive_folders(session, settings, connection, refresh=refresh)
    )
    # First, as a folder without children: it covers only Docs directly in My Drive.
    my_drive = GoogleFolderTreeResponse(
        id=cached_drive_root_id(session, settings, connection), name=MY_DRIVE_NAME
    )
    return [my_drive, *(_folder_node_response(node) for node in folder_tree)]


def _selected_folder_response(folder: IndexedFolder) -> SelectedFolderResponse:
    return SelectedFolderResponse(
        id=folder.google_folder_id,
        name=folder.name,
    )


@google_drive_router.get(
    "/folders/selected",
    response_model=list[SelectedFolderResponse],
    summary="List selected Google Drive folders",
)
def get_selected_google_drive_folders(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[SelectedFolderResponse]:
    return [
        _selected_folder_response(folder)
        for folder in list_selected_folders(session, connection.user_id)
    ]


@google_drive_router.put(
    "/folders/selected",
    response_model=list[SelectedFolderResponse],
    summary="Replace selected Google Drive folders",
)
def put_selected_google_drive_folders(
    selection: SelectedFoldersRequest,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[SelectedFolderResponse]:
    folder_pairs = [(folder.id, folder.name) for folder in selection.folders]
    if len(folder_pairs) != len({folder_id for folder_id, _name in folder_pairs}):
        raise HTTPException(status_code=422, detail="Selected folders must be unique")
    if find_live_sync_run(session, connection.user_id) is not None:
        # A running sync would save a new bookmark on finish and undo the full-sync reset
        # this change needs, so new folders would never be indexed.
        raise HTTPException(
            status_code=409, detail="Wait for the running sync to finish, then change folders"
        )
    root_id = cached_drive_root_id(session, get_settings(), connection)
    # My Drive holds every folder, so it is validated apart from the folder tree;
    # selecting it alongside any folder is allowed and covers only its direct Docs.
    selected_ids = [folder_id for folder_id, _name in folder_pairs if folder_id != root_id]
    my_drive = [(root_id, MY_DRIVE_NAME)] if len(selected_ids) < len(folder_pairs) else []
    try:
        try:
            validated_folders = validate_selected_folders(
                cached_google_drive_folders(session, get_settings(), connection), selected_ids
            )
        except FolderSelectionValidationError:
            # The cached list may predate a folder made or moved since; check Drive itself.
            validated_folders = validate_selected_folders(
                cached_google_drive_folders(session, get_settings(), connection, refresh=True),
                selected_ids,
            )
    except FolderSelectionValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    selected_folders = replace_selected_folders(
        session,
        connection.user_id,
        my_drive + validated_folders,
    )
    return [_selected_folder_response(folder) for folder in selected_folders]


@google_drive_router.get(
    "/documents/picked",
    response_model=list[SelectedFolderResponse],
    summary="List individually picked Google Docs",
)
def get_picked_google_docs(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[SelectedFolderResponse]:
    return [
        SelectedFolderResponse(id=pick.google_file_id, name=pick.name)
        for pick in list_picked_documents(session, connection.user_id)
    ]


@google_drive_router.put(
    "/documents/picked",
    response_model=list[SelectedFolderResponse],
    summary="Replace individually picked Google Docs",
)
def put_picked_google_docs(
    picks: PickedDocumentsRequest,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[SelectedFolderResponse]:
    pairs = [(document.id, document.name) for document in picks.documents]
    if len(pairs) != len({file_id for file_id, _name in pairs}):
        raise HTTPException(status_code=422, detail="Picked Docs must be unique")
    if find_live_sync_run(session, connection.user_id) is not None:
        # Same reason as folders: the running sync would undo the full-sync reset.
        raise HTTPException(
            status_code=409, detail="Wait for the running sync to finish, then change Docs"
        )
    # Not checked against Drive here: sync indexes a pick only if it is a Doc you own.
    return [
        SelectedFolderResponse(id=pick.google_file_id, name=pick.name)
        for pick in replace_picked_documents(session, connection.user_id, pairs)
    ]


@google_drive_router.get(
    "/documents",
    response_model=list[OwnedDocumentResponse],
    summary="List every owned Google Doc, newest first, for picking",
)
def get_owned_google_docs(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    refresh: bool = Query(default=False, description="List Drive again instead of the cache"),
) -> list[OwnedDocumentResponse]:
    settings = get_settings()
    documents = cached_owned_google_docs(session, settings, connection, refresh=refresh)
    folders = {
        folder.id: folder
        for folder in cached_google_drive_folders(session, settings, connection, refresh=refresh)
    }
    root_id = cached_drive_root_id(session, settings, connection)
    responses = []
    for document in documents:
        parent = document.parents[0] if document.parents else None
        chain: list[str] = []
        while parent in folders and parent not in chain:  # "not in chain" guards a cycle
            chain.append(parent)
            parent = folders[parent].parents[0] if folders[parent].parents else None
        responses.append(
            OwnedDocumentResponse(
                id=document.id,
                name=document.name,
                modified_at=document.modified_at,
                path=[folders[folder_id].name for folder_id in reversed(chain)],
                folder_ids=chain or ([root_id] if root_id in document.parents else []),
                in_my_drive=root_id in document.parents,
            )
        )
    return responses
