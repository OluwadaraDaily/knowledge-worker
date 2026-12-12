"""List the user's whole Drive: every folder, every owned Doc, and My Drive's id."""

from collections.abc import Sequence
from functools import partial
from typing import Literal

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import GoogleDriveFolder, GoogleDriveFolderLister
from app.services.google_drive.drive_access import (
    every_page,
    run_in_parallel_with_google_access_token,
    run_with_google_access_token,
)

DriveListing = Literal["documents", "folders", "root"]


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

    def fetch_page(page_token: str | None) -> tuple[Sequence[GoogleDriveFolder], str | None]:
        page = run_with_google_access_token(
            session,
            settings,
            connection,
            partial(client.list_folders, page_token=page_token, page_size=page_size),
        )
        return page.folders, page.next_page_token

    return every_page(fetch_page)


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
            return every_page(
                lambda page_token: (
                    (page := client.list_folders(access_token, page_token=page_token)).folders,
                    page.next_page_token,
                )
            )
        return every_page(
            lambda page_token: (
                (page := client.list_owned_documents(access_token, page_token=page_token)).files,
                page.next_page_token,
            )
        )

    results = run_in_parallel_with_google_access_token(session, settings, connection, wanted, load)
    for result in results:
        if isinstance(result, GoogleApiError):
            raise result
    return dict(zip(wanted, results, strict=True))


def fetch_drive_root_folder_id(
    session: Session, settings: Settings, connection: GoogleConnection
) -> str:
    """The id of the user's My Drive."""
    client = GoogleDriveClient()
    return run_with_google_access_token(session, settings, connection, client.get_root_folder_id)
