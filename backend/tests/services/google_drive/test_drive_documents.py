from collections.abc import Sequence
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError, GoogleApiErrorKind
from app.integrations.google.drive import GoogleDriveClient
from app.integrations.google.interfaces import (
    GoogleDriveFile,
    GoogleDriveFilePage,
)
from app.services.google_drive import drive_access, drive_documents
from tests.services.google_drive.fakes import FakeSession, doc


def test_list_google_drive_documents_reports_partial_page_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PartialDocumentsClient:
        calls = 0

        def list_documents(
            self,
            _access_token: str,
            folder_ids: Sequence[str],
            *,
            page_token: str | None = None,
            page_size: int = 100,
        ) -> GoogleDriveFilePage:
            del folder_ids, page_size
            self.calls += 1
            if page_token == "next-page":
                raise GoogleApiError("temporary discovery failure", kind="transient")
            return GoogleDriveFilePage(
                files=(
                    GoogleDriveFile(
                        id="doc-1",
                        name="One",
                        mime_type="application/vnd.google-apps.document",
                        parents=("folder",),
                        created_at=None,
                        modified_at=None,
                        web_url=None,
                    ),
                ),
                next_page_token="next-page",
            )

    monkeypatch.setattr(
        drive_access,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )
    result = drive_documents.list_google_drive_documents_with_status(
        cast(Session, FakeSession()),
        Settings(),
        GoogleConnection(
            user_id=UUID(int=0),
            google_account_id="google-id",
            email="user@example.com",
            scopes=[],
        ),
        ["folder"],
        drive_client=PartialDocumentsClient(),
    )

    assert [document.id for document in result.files] == ["doc-1"]
    assert result.complete is False
    assert result.warning is not None


def test_list_google_drive_documents_batches_folders_and_adds_up_skipped_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BatchClient:
        def __init__(self) -> None:
            self.batches: list[tuple[str, ...]] = []

        def list_documents(
            self,
            _access_token: str,
            folder_ids: Sequence[str],
            *,
            page_token: str | None = None,
            page_size: int = 1000,
        ) -> GoogleDriveFilePage:
            del page_size
            self.batches.append(tuple(folder_ids))
            doc = GoogleDriveFile(
                id=f"doc-{folder_ids[0]}-{page_token}",
                name="Doc",
                mime_type="application/vnd.google-apps.document",
                parents=(folder_ids[0],),
                created_at=None,
                modified_at=None,
                web_url=None,
            )
            # The batch starting at folder-0 has a second page; every page holds one skipped file.
            next_page = "p2" if folder_ids[0] == "folder-0" and page_token is None else None
            return GoogleDriveFilePage(files=(doc,), next_page_token=next_page, other_files=1)

    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    client = BatchClient()
    folder_ids = [f"folder-{number}" for number in range(120)]

    result = drive_documents.list_google_drive_documents_with_status(
        cast(Session, FakeSession()),
        Settings(),
        GoogleConnection(
            user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
        ),
        folder_ids,
        drive_client=client,
    )

    # 120 folders in batches of 50 → 3 queries, plus one extra page for one batch.
    assert sorted(len(batch) for batch in client.batches) == [20, 50, 50, 50]
    assert sorted({folder for batch in client.batches for folder in batch}) == sorted(folder_ids)
    assert result.complete is True
    assert len(result.files) == 4
    assert result.other_files == 4


class FailingBatchClient:
    """Lists one Doc per batch; batches starting with a listed folder fail."""

    def __init__(self, failures: dict[str, list[GoogleApiErrorKind]]) -> None:
        # folder id -> error kinds to raise on successive calls, then succeed.
        self.failures = failures
        self.tokens: list[str] = []

    def list_documents(
        self,
        access_token: str,
        folder_ids: Sequence[str],
        *,
        page_token: str | None = None,
        page_size: int = 1000,
    ) -> GoogleDriveFilePage:
        del page_token, page_size
        self.tokens.append(access_token)
        kinds = self.failures.get(folder_ids[0], [])
        if kinds:
            raise GoogleApiError("Google API request failed", kind=kinds.pop(0))
        return GoogleDriveFilePage(files=(doc(folder_ids[0]),), next_page_token=None)


def _list_with(
    monkeypatch: pytest.MonkeyPatch, client: FailingBatchClient, refreshes: list[str]
) -> drive_documents.GoogleDriveDocumentsResult:
    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "old")

    def refresh(*_args: object) -> str:
        refreshes.append("refresh")
        return "new"

    monkeypatch.setattr(drive_access, "refresh_google_access_token", refresh)
    return drive_documents.list_google_drive_documents_with_status(
        cast(Session, FakeSession()),
        Settings(),
        GoogleConnection(
            user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
        ),
        [f"folder-{number}" for number in range(150)],
        drive_client=client,
    )


def test_an_expired_token_is_refreshed_once_and_only_failed_batches_are_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refreshes: list[str] = []
    client = FailingBatchClient({"folder-50": ["authentication"]})

    result = _list_with(monkeypatch, client, refreshes)

    assert refreshes == ["refresh"]
    assert sorted(client.tokens) == ["new", "old", "old", "old"]
    assert result.complete is True
    assert sorted(file.id for file in result.files) == ["folder-0", "folder-100", "folder-50"]


def test_a_failed_batch_marks_the_listing_incomplete_so_nothing_is_removed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FailingBatchClient({"folder-100": ["transient"]})

    result = _list_with(monkeypatch, client, [])

    assert result.complete is False
    assert result.warning is not None
    assert sorted(file.id for file in result.files) == ["folder-0", "folder-50"]


@pytest.mark.parametrize(
    "failures",
    [
        {"folder-0": ["transient"], "folder-50": ["transient"], "folder-100": ["transient"]},
        {"folder-0": ["authentication", "authentication"]},
    ],
)
def test_listing_raises_when_nothing_loaded_or_access_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, failures: dict[str, list[GoogleApiErrorKind]]
) -> None:
    with pytest.raises(GoogleApiError):
        _list_with(monkeypatch, FailingBatchClient(failures), [])


def test_picked_docs_are_fetched_and_unusable_ones_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def metadata(_self: object, _token: str, file_id: str) -> GoogleDriveFile | None:
        if file_id == "broken":
            raise GoogleApiError("Google API request failed", kind="transient")
        return None if file_id == "gone" else doc(file_id)

    monkeypatch.setattr(drive_access, "get_valid_google_access_token", lambda *_args: "token")
    monkeypatch.setattr(GoogleDriveClient, "get_document_metadata", metadata)
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    def fetch(file_ids: list[str]) -> drive_documents.GoogleDriveDocumentsResult:
        return drive_documents.fetch_picked_google_docs(
            cast(Session, FakeSession()), Settings(), connection, file_ids
        )

    fine = fetch(["doc-1", "gone", "doc-2"])
    broken = fetch(["doc-1", "broken"])

    assert sorted(file.id for file in fine.files) == ["doc-1", "doc-2"]
    assert fine.complete is True
    # A pick that could not be read leaves the listing incomplete, so nothing is removed.
    assert [file.id for file in broken.files] == ["doc-1"]
    assert broken.complete is False
