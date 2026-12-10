from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.google_drive.google_connections import (
    GoogleDriveDocumentsResult,
    list_all_google_drive_folders,
    list_all_other_file_parents,
    list_google_drive_documents_with_status,
)


def is_in_selected_folders(
    document: GoogleDriveFile,
    selected_folder_ids: set[str],
    folder_parents: dict[str, tuple[str, ...]],
) -> bool:
    """True when any ancestor folder of the document is selected."""
    return has_selected_ancestor(document.parents, selected_folder_ids, folder_parents)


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
) -> GoogleDriveDocumentsResult:
    """Discover owned Google Docs inside selected folder trees without fetching content."""
    if not selected_folder_ids:
        return GoogleDriveDocumentsResult((), complete=True)

    folders = list_all_google_drive_folders(session, settings, connection)
    folder_parents = {folder.id: folder.parents for folder in folders}
    discovery_result = list_google_drive_documents_with_status(session, settings, connection)
    documents = discovery_result.files

    return GoogleDriveDocumentsResult(
        tuple(
            sorted(
                (
                    document
                    for document in documents
                    if is_in_selected_folders(document, selected_folder_ids, folder_parents)
                ),
                key=lambda document: (document.name.casefold(), document.id),
            )
        ),
        complete=discovery_result.complete,
        warning=discovery_result.warning,
    )


def count_unsupported_files(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    selected_folder_ids: set[str],
) -> int:
    """Count owned files in the selected folders that sync skips because they are not Docs."""
    if not selected_folder_ids:
        return 0
    # shortcut: lists folders again although discovery just did; pass them in if this gets slow.
    folder_parents = {
        folder.id: folder.parents
        for folder in list_all_google_drive_folders(session, settings, connection)
    }
    return sum(
        has_selected_ancestor(parents, selected_folder_ids, folder_parents)
        for parents in list_all_other_file_parents(session, settings, connection)
    )
