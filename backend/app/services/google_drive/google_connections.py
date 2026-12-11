from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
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
    # Owned files in the listed folders that are not Docs; sync skips them.
    other_files: int = 0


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


# Folder ids per Drive query; keeps the query well under Google's length limit.
FOLDER_QUERY_BATCH_SIZE = 50


@dataclass(slots=True)
class _BatchListing:
    files: list[GoogleDriveFile]
    other_files: int = 0
    error: GoogleApiError | None = None


def _list_batch(
    client: GoogleDriveFileLister, access_token: str, folder_ids: Sequence[str], page_size: int
) -> _BatchListing:
    """Every page for one batch of folders; network only, so safe in a worker thread."""
    listing = _BatchListing(files=[])
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    try:
        while True:
            page = client.list_documents(
                access_token, folder_ids, page_token=page_token, page_size=page_size
            )
            listing.files.extend(page.files)
            listing.other_files += page.other_files
            if page.next_page_token is None:
                return listing
            if page.next_page_token in seen_page_tokens:
                raise GoogleApiError(
                    "Google Drive returned a non-advancing document page token", kind="malformed"
                )
            seen_page_tokens.add(page.next_page_token)
            page_token = page.next_page_token
    except GoogleApiError as error:
        listing.error = error
        return listing


def list_google_drive_documents_with_status(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    folder_ids: Sequence[str],
    *,
    page_size: int = 1000,
    drive_client: GoogleDriveFileLister | None = None,
) -> GoogleDriveDocumentsResult:
    """List owned Docs directly inside the folders; report failures after a partial result.

    Folder batches are listed at the same time. The token is read (and refreshed) on this
    thread only, since a refresh writes to the database.
    """
    client = drive_client if drive_client is not None else GoogleDriveClient()
    batches = [
        folder_ids[start : start + FOLDER_QUERY_BATCH_SIZE]
        for start in range(0, len(folder_ids), FOLDER_QUERY_BATCH_SIZE)
    ]

    def list_all(access_token: str, pending: list[Sequence[str]]) -> list[_BatchListing]:
        workers = max(1, min(len(pending), settings.sync_concurrency))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(
                executor.map(
                    lambda batch: _list_batch(client, access_token, batch, page_size), pending
                )
            )

    listings = list_all(get_valid_google_access_token(session, settings, connection), batches)
    expired = [
        index
        for index, listing in enumerate(listings)
        if listing.error is not None and listing.error.kind == "authentication"
    ]
    if expired:
        # Same rule as single requests: refresh once, then retry only those batches.
        retried = list_all(
            refresh_google_access_token(session, settings, connection),
            [batches[index] for index in expired],
        )
        for index, listing in zip(expired, retried, strict=True):
            listings[index] = listing

    files: list[GoogleDriveFile] = []
    seen_file_ids: set[str] = set()
    for listing in listings:
        for file in listing.files:
            if file.id not in seen_file_ids:
                seen_file_ids.add(file.id)
                files.append(file)
    other_files = sum(listing.other_files for listing in listings)
    errors = [listing.error for listing in listings if listing.error is not None]
    if not errors:
        return GoogleDriveDocumentsResult(tuple(files), complete=True, other_files=other_files)
    if not files or any(error.kind == "authentication" for error in errors):
        raise errors[0]
    return GoogleDriveDocumentsResult(
        tuple(files),
        complete=False,
        warning="Document discovery stopped before every page could be loaded",
        other_files=other_files,
    )


def fetch_drive_root_folder_id(
    session: Session, settings: Settings, connection: GoogleConnection
) -> str:
    """The id of the user's My Drive."""
    client = GoogleDriveClient()
    return _run_with_google_access_token(session, settings, connection, client.get_root_folder_id)


def disconnect_google_connection(session: Session, connection: GoogleConnection) -> None:
    """Delete a Google connection and commit its local removal."""
    session.execute(delete(GoogleConnection).where(GoogleConnection.id == connection.id))
    session.commit()
