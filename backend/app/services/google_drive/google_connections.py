from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Literal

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


def _run_in_parallel_with_google_access_token[ItemT, ResultT](
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    items: Sequence[ItemT],
    work: Callable[[str, ItemT], ResultT],
) -> list[ResultT | GoogleApiError]:
    """Run network-only work per item at once; each result or its Google error, in order.

    The token is read (and refreshed) on this thread only, since a refresh writes to the
    database. Like single requests, items refused for authentication are retried once
    with a refreshed token.
    """

    def run(access_token: str, pending: Sequence[ItemT]) -> list[ResultT | GoogleApiError]:
        def attempt(item: ItemT) -> ResultT | GoogleApiError:
            try:
                return work(access_token, item)
            except GoogleApiError as error:
                return error

        workers = max(1, min(len(pending), settings.sync_concurrency))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(attempt, pending))

    if not items:
        return []
    results = run(get_valid_google_access_token(session, settings, connection), items)
    expired = [
        index
        for index, result in enumerate(results)
        if isinstance(result, GoogleApiError) and result.kind == "authentication"
    ]
    if expired:
        retried = run(
            refresh_google_access_token(session, settings, connection),
            [items[index] for index in expired],
        )
        for index, result in zip(expired, retried, strict=True):
            results[index] = result
    return results


# A listing's files, and the error that stopped it early (None when it finished).
_Listing = tuple[GoogleDriveFilePage, GoogleApiError | None]


def _list_batch(
    client: GoogleDriveFileLister, access_token: str, folder_ids: Sequence[str], page_size: int
) -> _Listing:
    """Every page for one batch of folders, merged; keeps earlier pages if a later one fails."""
    files: list[GoogleDriveFile] = []
    other_files = 0
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    try:
        while True:
            page = client.list_documents(
                access_token, folder_ids, page_token=page_token, page_size=page_size
            )
            files.extend(page.files)
            other_files += page.other_files
            if page.next_page_token is None:
                return GoogleDriveFilePage(tuple(files), None, other_files), None
            if page.next_page_token in seen_page_tokens:
                raise GoogleApiError(
                    "Google Drive returned a non-advancing document page token", kind="malformed"
                )
            seen_page_tokens.add(page.next_page_token)
            page_token = page.next_page_token
    except GoogleApiError as error:
        if not files or error.kind == "authentication":
            raise  # nothing to keep, or the caller retries with a refreshed token
        return GoogleDriveFilePage(tuple(files), None, other_files), error


def _documents_result(
    results: Sequence[_Listing | GoogleApiError],
) -> GoogleDriveDocumentsResult:
    """Merge parallel listings; any failure leaves the result incomplete (or raises)."""
    pages = [result[0] for result in results if not isinstance(result, GoogleApiError)]
    errors = [
        error
        for result in results
        for error in ((result,) if isinstance(result, GoogleApiError) else (result[1],))
        if error is not None
    ]
    files: list[GoogleDriveFile] = []
    seen_file_ids: set[str] = set()
    for page in pages:
        for file in page.files:
            if file.id not in seen_file_ids:
                seen_file_ids.add(file.id)
                files.append(file)
    other_files = sum(page.other_files for page in pages)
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


def list_google_drive_documents_with_status(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    folder_ids: Sequence[str],
    *,
    page_size: int = 1000,
    drive_client: GoogleDriveFileLister | None = None,
) -> GoogleDriveDocumentsResult:
    """List owned Docs directly inside the folders, batches at once; report partial results."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    batches = [
        folder_ids[start : start + FOLDER_QUERY_BATCH_SIZE]
        for start in range(0, len(folder_ids), FOLDER_QUERY_BATCH_SIZE)
    ]
    return _documents_result(
        _run_in_parallel_with_google_access_token(
            session,
            settings,
            connection,
            batches,
            lambda access_token, batch: _list_batch(client, access_token, batch, page_size),
        )
    )


DriveListing = Literal["documents", "folders", "root"]


def _every_page[ItemT](
    fetch_page: Callable[[str | None], tuple[Sequence[ItemT], str | None]],
) -> tuple[ItemT, ...]:
    items: list[ItemT] = []
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    while True:
        page_items, page_token = fetch_page(page_token)
        items.extend(page_items)
        if page_token is None:
            return tuple(items)
        if page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing page token", kind="malformed"
            )
        seen_page_tokens.add(page_token)


def list_drive_in_parallel(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    wanted: Sequence[DriveListing],
) -> dict[DriveListing, object]:
    """Every owned Doc, every owned folder and/or My Drive's id, fetched at the same time."""
    client = GoogleDriveClient()

    def load(access_token: str, listing: DriveListing) -> object:
        if listing == "root":
            return client.get_root_folder_id(access_token)
        if listing == "folders":
            return _every_page(
                lambda page_token: (
                    (page := client.list_folders(access_token, page_token=page_token)).folders,
                    page.next_page_token,
                )
            )
        return _every_page(
            lambda page_token: (
                (page := client.list_owned_documents(access_token, page_token=page_token)).files,
                page.next_page_token,
            )
        )

    results = _run_in_parallel_with_google_access_token(session, settings, connection, wanted, load)
    for result in results:
        if isinstance(result, GoogleApiError):
            raise result
    return dict(zip(wanted, results, strict=True))


def fetch_picked_google_docs(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    file_ids: Sequence[str],
) -> GoogleDriveDocumentsResult:
    """Metadata of individually picked Docs, fetched at once.

    Picks that are gone, binned, not owned or not Docs are left out.
    """
    client = GoogleDriveClient()
    results = _run_in_parallel_with_google_access_token(
        session, settings, connection, file_ids, client.get_document_metadata
    )
    return _documents_result(
        [
            result
            if isinstance(result, GoogleApiError)
            else (GoogleDriveFilePage(() if result is None else (result,), None), None)
            for result in results
        ]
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
