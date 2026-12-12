"""Find Docs to sync: those inside folders, individually picked ones, and one Doc's body."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.docs import GoogleDocsClient
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import (
    GoogleDocsDocument,
    GoogleDocsDocumentFetcher,
    GoogleDriveFile,
    GoogleDriveFileLister,
    GoogleDriveFilePage,
)
from app.services.google_drive.drive_access import (
    run_in_parallel_with_google_access_token,
    run_with_google_access_token,
)

# Folder ids per Drive query; keeps the query well under Google's length limit.
FOLDER_QUERY_BATCH_SIZE = 50


@dataclass(frozen=True, slots=True)
class GoogleDriveDocumentsResult:
    """Documents discovered before a possible later-page failure."""

    files: tuple[GoogleDriveFile, ...]
    complete: bool
    warning: str | None = None
    # Owned files in the listed folders that are not Docs; sync skips them.
    other_files: int = 0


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
        run_in_parallel_with_google_access_token(
            session,
            settings,
            connection,
            batches,
            lambda access_token, batch: _list_batch(client, access_token, batch, page_size),
        )
    )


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
    results = run_in_parallel_with_google_access_token(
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


def fetch_google_document(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    document_id: str,
    docs_client: GoogleDocsDocumentFetcher | None = None,
) -> GoogleDocsDocument:
    """Fetch one Google Doc through the shared credential refresh boundary."""
    client = docs_client if docs_client is not None else GoogleDocsClient()
    return run_with_google_access_token(
        session,
        settings,
        connection,
        lambda access_token: client.get_document(access_token, document_id),
    )
