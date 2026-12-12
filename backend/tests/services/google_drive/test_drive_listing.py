from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import (
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolder,
    GoogleDriveFolderPage,
)
from app.services.google_drive import drive_access, drive_listing
from tests.services.google_drive.fakes import FakeDriveClient, FakeSession, doc


def test_list_all_google_drive_folders_follows_page_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = FakeSession()
    fake_drive_client = FakeDriveClient()
    first_page = GoogleDriveFolderPage(
        folders=(GoogleDriveFolder(id="folder-1", name="One", parents=()),),
        next_page_token="next-page",
    )
    second_page = GoogleDriveFolderPage(
        folders=(GoogleDriveFolder(id="folder-2", name="Two", parents=()),),
        next_page_token=None,
    )
    fake_drive_client.folder_pages = {None: first_page, "next-page": second_page}
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )

    folders = drive_listing.list_all_google_drive_folders(
        cast(Session, session),
        settings,
        connection,
        page_size=25,
        drive_client=fake_drive_client,
    )

    assert [folder.id for folder in folders] == ["folder-1", "folder-2"]
    assert fake_drive_client.folder_requests == [
        ("access-token", None, 25),
        ("access-token", "next-page", 25),
    ]


def test_list_all_google_drive_folders_rejects_repeated_page_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )
    fake_drive_client = FakeDriveClient()
    repeated_page = GoogleDriveFolderPage(folders=(), next_page_token="same-page")
    fake_drive_client.folder_pages = {None: repeated_page, "same-page": repeated_page}
    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )

    with pytest.raises(GoogleApiError, match="non-advancing"):
        drive_listing.list_all_google_drive_folders(
            cast(Session, FakeSession()),
            settings,
            connection,
            drive_client=fake_drive_client,
        )


def test_drive_listings_run_at_once_and_each_follows_its_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = GoogleDriveFolder(id="f", name="F", parents=())

    def list_folders(
        _self: object, _token: str, *, page_token: str | None = None, page_size: int = 1000
    ) -> GoogleDriveFolderPage:
        del page_size
        return GoogleDriveFolderPage(
            folders=(folder,), next_page_token="p2" if page_token is None else None
        )

    def list_owned_documents(
        _self: object, _token: str, *, page_token: str | None = None
    ) -> GoogleDriveFilePage:
        del page_token
        return GoogleDriveFilePage(files=(doc("doc-1"),), next_page_token=None)

    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    monkeypatch.setattr(GoogleDriveClient, "list_folders", list_folders)
    monkeypatch.setattr(GoogleDriveClient, "list_owned_documents", list_owned_documents)
    monkeypatch.setattr(GoogleDriveClient, "get_root_folder_id", lambda *_args: "root-id")
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    result = drive_listing.list_drive_in_parallel(
        cast(Session, FakeSession()), Settings(), connection, ["documents", "folders", "root"]
    )

    assert [file.id for file in cast(tuple[GoogleDriveFile, ...], result["documents"])] == ["doc-1"]
    assert result["folders"] == (folder, folder)  # both pages
    assert result["root"] == "root-id"


def test_a_failed_drive_listing_fails_the_whole_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: object, **_kwargs: object) -> object:
        raise GoogleApiError("Google API request failed", kind="transient")

    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    monkeypatch.setattr(GoogleDriveClient, "list_folders", broken)
    monkeypatch.setattr(GoogleDriveClient, "get_root_folder_id", lambda *_args: "root-id")
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    with pytest.raises(GoogleApiError):
        drive_listing.list_drive_in_parallel(
            cast(Session, FakeSession()), Settings(), connection, ["folders", "root"]
        )
