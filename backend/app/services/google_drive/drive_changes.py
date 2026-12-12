"""Drive's change feed: the bookmark for now, and every change since an older bookmark."""

from functools import partial

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import (
    GoogleDriveChange,
    GoogleDriveChangePage,
    GoogleDriveChangeTokenReader,
)
from app.services.google_drive.drive_access import run_with_google_access_token


def fetch_drive_start_page_token(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    drive_client: GoogleDriveChangeTokenReader | None = None,
) -> str:
    """Return the Drive change-feed token marking the current point in time."""
    client = drive_client if drive_client is not None else GoogleDriveClient()
    return run_with_google_access_token(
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
        page: GoogleDriveChangePage = run_with_google_access_token(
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
