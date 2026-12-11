from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.docs import GoogleDocsClient
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import (
    GoogleDocsDocument,
    GoogleDocsDocumentFetcher,
    GoogleDriveChange,
    GoogleDriveChangePage,
    GoogleDriveChangeTokenReader,
    GoogleDriveFile,
    GoogleDriveFileLister,
    GoogleDriveFilePage,
    GoogleDriveFolder,
    GoogleDriveFolderLister,
    GoogleDriveVerifier,
)
from app.services.auth.credentials import get_valid_google_access_token, refresh_google_access_token


@dataclass(frozen=True, slots=True)
class GoogleDriveDocumentsResult:
    """Documents discovered before a possible later-page failure."""

    files: tuple[GoogleDriveFile, ...]
    complete: bool
    warning: str | None = None


def _run_with_google_access_token[ResultT](
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    operation: Callable[[str], ResultT],
) -> ResultT:
    """Run a Drive operation and retry once with a freshly refreshed token."""
    access_token = get_valid_google_access_token(session, settings, connection)
    try:
        return operation(access_token)
    except GoogleApiError as error:
        if error.kind != "authentication":
            raise
        refreshed_token = refresh_google_access_token(session, settings, connection)
        return operation(refreshed_token)


def verify_google_drive_connection(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    drive_client: GoogleDriveVerifier | None = None,
) -> None:
    """Verify a stored Google connection through one authenticated Drive request."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    _run_with_google_access_token(
        session,
        settings,
        connection,
        client.verify_access,
    )


def fetch_drive_start_page_token(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    drive_client: GoogleDriveChangeTokenReader | None = None,
) -> str:
    """Return the Drive change-feed token marking the current point in time."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    return _run_with_google_access_token(
        session,
        settings,
        connection,
        client.get_start_page_token,
    )


def list_all_drive_changes(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    start_page_token: str,
    *,
    drive_client: GoogleDriveChangeTokenReader | None = None,
) -> tuple[tuple[GoogleDriveChange, ...], str]:
    """Read every change since `start_page_token`; return them with the next bookmark."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    changes: list[GoogleDriveChange] = []
    page_token = start_page_token
    seen_page_tokens = {start_page_token}
    while True:
        page: GoogleDriveChangePage = _run_with_google_access_token(
            session,
            settings,
            connection,
            partial(client.list_changes, page_token=page_token),
        )
        changes.extend(page.changes)
        if page.new_start_page_token is not None:
            return tuple(changes), page.new_start_page_token
        if page.next_page_token is None or page.next_page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing change page token", kind="malformed"
            )
        seen_page_tokens.add(page.next_page_token)
        page_token = page.next_page_token


def fetch_google_document(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    document_id: str,
    docs_client: GoogleDocsDocumentFetcher | None = None,
) -> GoogleDocsDocument:
    """Fetch one Google Doc through the shared credential refresh boundary."""
    client = docs_client if docs_client is not None else GoogleDocsClient()
    return _run_with_google_access_token(
        session,
        settings,
        connection,
        lambda access_token: client.get_document(access_token, document_id),
    )


def list_all_google_drive_folders(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    page_size: int = 1000,
    drive_client: GoogleDriveFolderLister | None = None,
) -> tuple[GoogleDriveFolder, ...]:
    """Fetch every folder page while keeping pagination out of the API route."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    folders: list[GoogleDriveFolder] = []
    page_token: str | None = None
    seen_page_tokens: set[str] = set()

    while True:
        folder_page = _run_with_google_access_token(
            session,
            settings,
            connection,
            partial(
                client.list_folders,
                page_token=page_token,
                page_size=page_size,
            ),
        )
        folders.extend(folder_page.folders)
        next_page_token = folder_page.next_page_token
        if next_page_token is None:
            return tuple(folders)
        if next_page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing page token",
                kind="malformed",
            )
        seen_page_tokens.add(next_page_token)
        page_token = next_page_token


def list_all_google_drive_documents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    page_size: int = 1000,
    drive_client: GoogleDriveFileLister | None = None,
) -> tuple[GoogleDriveFile, ...]:
    """Fetch every page of owned Google Docs metadata."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    files: list[GoogleDriveFile] = []
    seen_file_ids: set[str] = set()
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    while True:
        page: GoogleDriveFilePage = _run_with_google_access_token(
            session,
            settings,
            connection,
            partial(client.list_documents, page_token=page_token, page_size=page_size),
        )
        for file in page.files:
            if file.id not in seen_file_ids:
                seen_file_ids.add(file.id)
                files.append(file)
        if page.next_page_token is None:
            return tuple(files)
        if page.next_page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing document page token",
                kind="malformed",
            )
        seen_page_tokens.add(page.next_page_token)
        page_token = page.next_page_token


def list_all_other_file_parents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
) -> tuple[tuple[str, ...], ...]:
    """Parents of every owned file that is not a Doc or folder, across all pages."""
    client = GoogleDriveClient()
    parents: list[tuple[str, ...]] = []
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    while True:
        page, next_page_token = _run_with_google_access_token(
            session,
            settings,
            connection,
            partial(client.list_other_file_parents, page_token=page_token),
        )
        parents.extend(page)
        if next_page_token is None:
            return tuple(parents)
        if next_page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing file page token", kind="malformed"
            )
        seen_page_tokens.add(next_page_token)
        page_token = next_page_token


def list_google_drive_documents_with_status(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    page_size: int = 1000,
    drive_client: GoogleDriveFileLister | None = None,
) -> GoogleDriveDocumentsResult:
    """Return discovered Docs and explicitly report failures after a partial result."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    files: list[GoogleDriveFile] = []
    seen_file_ids: set[str] = set()
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    try:
        while True:
            page: GoogleDriveFilePage = _run_with_google_access_token(
                session,
                settings,
                connection,
                partial(client.list_documents, page_token=page_token, page_size=page_size),
            )
            for file in page.files:
                if file.id not in seen_file_ids:
                    seen_file_ids.add(file.id)
                    files.append(file)
            if page.next_page_token is None:
                return GoogleDriveDocumentsResult(tuple(files), complete=True)
            if page.next_page_token in seen_page_tokens:
                raise GoogleApiError(
                    "Google Drive returned a non-advancing document page token",
                    kind="malformed",
                )
            seen_page_tokens.add(page.next_page_token)
            page_token = page.next_page_token
    except GoogleApiError as error:
        if not files or error.kind == "authentication":
            raise
        return GoogleDriveDocumentsResult(
            tuple(files),
            complete=False,
            warning="Document discovery stopped before every page could be loaded",
        )


def disconnect_google_connection(session: Session, connection: GoogleConnection) -> None:
    """Delete a Google connection and commit its local removal."""
    session.execute(delete(GoogleConnection).where(GoogleConnection.id == connection.id))
    session.commit()
