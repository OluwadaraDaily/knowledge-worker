from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import (
    GoogleDriveChange,
    GoogleDriveChangePage,
)
from app.services.google_drive import drive_access, drive_changes
from tests.services.google_drive.fakes import FakeSession


class FakeChangeClient:
    def __init__(self, pages: dict[str, GoogleDriveChangePage]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def get_start_page_token(self, access_token: str) -> str:
        return "unused"

    def list_changes(self, access_token: str, page_token: str) -> GoogleDriveChangePage:
        self.requested.append(page_token)
        return self.pages[page_token]


def _token_connection() -> GoogleConnection:
    return GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="user@example.com", scopes=[]
    )


def test_list_all_drive_changes_follows_pages_to_the_new_bookmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    client = FakeChangeClient(
        {
            "start": GoogleDriveChangePage(
                changes=(GoogleDriveChange("a", None),),
                next_page_token="page-2",
                new_start_page_token=None,
            ),
            "page-2": GoogleDriveChangePage(
                changes=(GoogleDriveChange("b", None),),
                next_page_token=None,
                new_start_page_token="next-bookmark",
            ),
        }
    )

    changes, bookmark = drive_changes.list_all_drive_changes(
        cast(Session, FakeSession()), Settings(), _token_connection(), "start", drive_client=client
    )

    assert [change.file_id for change in changes] == ["a", "b"]
    assert bookmark == "next-bookmark"
    assert client.requested == ["start", "page-2"]


def test_list_all_drive_changes_rejects_a_looping_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    looping = GoogleDriveChangePage(changes=(), next_page_token="start", new_start_page_token=None)
    client = FakeChangeClient({"start": looping})

    with pytest.raises(GoogleApiError, match="non-advancing"):
        drive_changes.list_all_drive_changes(
            cast(Session, FakeSession()),
            Settings(),
            _token_connection(),
            "start",
            drive_client=client,
        )
