from typing import cast

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.services.google_drive.google_connections import GoogleDriveDocumentsResult
from app.services.synchronization import drive_scope
from app.services.synchronization.drive_scope import with_picked_docs
from tests.services.synchronization.fakes import FakeSession, connection, drive_file, pick


@pytest.mark.parametrize("picked_complete", [True, False])
def test_full_sync_adds_picked_docs_the_folders_did_not_cover(
    monkeypatch: pytest.MonkeyPatch, picked_complete: bool
) -> None:
    in_folder = drive_file("in-folder")
    fetched: list[object] = []

    def fetch_picked(*args: object) -> GoogleDriveDocumentsResult:
        fetched.append(args[-1])
        return GoogleDriveDocumentsResult((drive_file("picked"),), complete=picked_complete)

    monkeypatch.setattr(
        drive_scope,
        "list_picked_documents",
        lambda *_args: [pick("in-folder"), pick("picked")],
    )
    monkeypatch.setattr(drive_scope, "fetch_picked_google_docs", fetch_picked)
    discovery = GoogleDriveDocumentsResult((in_folder,), complete=True)

    result = with_picked_docs(cast(Session, FakeSession([])), Settings(), connection(), discovery)

    # Picks the folder listing already found are not fetched again.
    assert fetched == [["picked"]]
    assert [file.id for file in result.files] == ["in-folder", "picked"]
    assert result.complete is picked_complete


def test_full_sync_without_picks_makes_no_extra_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def must_not_fetch(*_args: object) -> GoogleDriveDocumentsResult:
        raise AssertionError("no picks, no requests")

    monkeypatch.setattr(drive_scope, "fetch_picked_google_docs", must_not_fetch)
    discovery = GoogleDriveDocumentsResult((drive_file("doc"),), complete=True)

    result = with_picked_docs(cast(Session, FakeSession([])), Settings(), connection(), discovery)

    assert result is discovery
