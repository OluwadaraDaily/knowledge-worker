"""Choose which Drive folders and Docs are synced."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.google import require_google_connection
from app.api.schemas.google_drive import (
    GoogleFolderTreeResponse,
    OwnedDocumentResponse,
    PickedDocumentsRequest,
    SelectedFolderResponse,
    SelectedFoldersRequest,
)
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.session import get_session
from app.services.google_drive.document_picks import (
    list_picked_documents,
    replace_picked_documents,
)
from app.services.google_drive.folder_cache import (
    MY_DRIVE_NAME,
    cached_drive_listings_for_picking,
    cached_drive_root_id,
    cached_google_drive_folders,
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
from app.services.synchronization.run_lifecycle import (
    find_live_sync_run,
)

google_drive_router = APIRouter(prefix="/drive")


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
    documents, folder_list, root_id = cached_drive_listings_for_picking(
        session, get_settings(), connection, refresh=refresh
    )
    folders = {folder.id: folder for folder in folder_list}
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
