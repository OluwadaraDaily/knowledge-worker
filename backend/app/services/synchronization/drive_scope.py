"""What a sync covers in Drive: the folder tree, My Drive's id, and individually picked Docs."""

from dataclasses import replace

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.services.google_drive.document_picks import list_picked_documents
from app.services.google_drive.folder_cache import (
    cached_drive_root_id,
    cached_google_drive_folders,
)
from app.services.google_drive.google_connections import (
    GoogleDriveDocumentsResult,
    fetch_picked_google_docs,
)


def picked_document_ids(session: Session, connection: GoogleConnection) -> set[str]:
    return {pick.google_file_id for pick in list_picked_documents(session, connection.user_id)}


def with_picked_docs(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    discovery: GoogleDriveDocumentsResult,
) -> GoogleDriveDocumentsResult:
    """Add individually picked Docs that the folder listing didn't already find."""
    found = {file.id for file in discovery.files}
    missing = [
        pick.google_file_id
        for pick in list_picked_documents(session, connection.user_id)
        if pick.google_file_id not in found
    ]
    if not missing:
        return discovery
    picked = fetch_picked_google_docs(session, settings, connection, missing)
    return replace(
        discovery,
        files=discovery.files + picked.files,
        # Only a complete listing may remove Docs from the index.
        complete=discovery.complete and picked.complete,
        warning=discovery.warning or picked.warning,
    )


def root_id(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
) -> str | None:
    """My Drive's id (cached), needed to tell a selected My Drive from a folder tree."""
    if not selected_folder_ids:
        return None
    return cached_drive_root_id(session, settings, connection)


def folder_parents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
    *,
    refresh: bool = False,
) -> dict[str, tuple[str, ...]]:
    """Drive folders once per sync; discovery and scope checks share them."""
    if not selected_folder_ids:
        return {}
    return {
        folder.id: folder.parents
        for folder in cached_google_drive_folders(session, settings, connection, refresh=refresh)
    }
