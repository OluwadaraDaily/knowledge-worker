from dataclasses import replace

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.google_drive.google_connections import (
    GoogleDriveDocumentsResult,
    list_google_drive_documents_with_status,
)


def is_in_selected_folders(
    document: GoogleDriveFile,
    selected_folder_ids: set[str],
    folder_parents: dict[str, tuple[str, ...]],
    root_id: str | None = None,
) -> bool:
    """True when an ancestor folder is selected, or the Doc sits directly in a selected My Drive.

    Every folder is inside My Drive, so selecting it covers only the Docs directly in it.
    """
    if root_id in selected_folder_ids and root_id in document.parents:
        return True
    return has_selected_ancestor(document.parents, selected_folder_ids - {root_id}, folder_parents)


def has_selected_ancestor(
    parents: tuple[str, ...],
    selected_folder_ids: set[str],
    folder_parents: dict[str, tuple[str, ...]],
) -> bool:
    pending = list(parents)
    visited: set[str] = set()
    while pending:
        folder_id = pending.pop()
        if folder_id in selected_folder_ids:
            return True
        if folder_id in visited:
            continue
        visited.add(folder_id)
        pending.extend(folder_parents.get(folder_id, ()))
    return False


def discover_selected_google_docs(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
    folder_parents: dict[str, tuple[str, ...]],
    root_id: str | None = None,
) -> GoogleDriveDocumentsResult:
    """List owned Docs in the selected folder trees, and count the other files there.

    Asks Drive only about the selected folders and their subfolders, never the whole Drive.
    A selected My Drive (root_id) adds only the files directly in it.
    """
    if not selected_folder_ids:
        return GoogleDriveDocumentsResult((), complete=True)

    tree_ids = selected_folder_ids - {root_id}
    scope = sorted(
        selected_folder_ids
        | {
            folder_id
            for folder_id, parents in folder_parents.items()
            if has_selected_ancestor(parents, tree_ids, folder_parents)
        }
    )
    result = list_google_drive_documents_with_status(session, settings, connection, scope)
    return replace(
        result,
        files=tuple(
            sorted(result.files, key=lambda document: (document.name.casefold(), document.id))
        ),
    )
