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
    GoogleDriveChange,
    GoogleDriveChangePage,
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolder,
    GoogleDriveFolderPage,
    GoogleDriveVerifier,
)
from app.services.auth.credentials import GoogleCredentialError
from app.services.google_drive import google_connections as google_connections_module


class FakeSession:
    def __init__(self) -> None:
        self.executed_statements: list[object] = []
        self.commits = 0

    def execute(self, statement: object) -> None:
        self.executed_statements.append(statement)

    def commit(self) -> None:
        self.commits += 1


class FakeDriveClient:
    def __init__(self) -> None:
        self.access_tokens: list[str] = []
        self.folder_requests: list[tuple[str, str | None, int]] = []
        self.folder_page = GoogleDriveFolderPage(
            folders=(GoogleDriveFolder(id="folder-1", name="Projects", parents=()),),
            next_page_token="next-page",
        )
        self.folder_pages: dict[str | None, GoogleDriveFolderPage] = {None: self.folder_page}
        self.verify_errors: list[BaseException] = []

    def verify_access(self, access_token: str) -> None:
        self.access_tokens.append(access_token)
        if self.verify_errors:
            raise self.verify_errors.pop(0)

    def list_folders(
        self,
        access_token: str,
        *,
        page_token: str | None = None,
        page_size: int = 100,
    ) -> GoogleDriveFolderPage:
        self.folder_requests.append((access_token, page_token, page_size))
        return self.folder_pages.get(page_token, self.folder_page)


def test_verify_google_drive_connection_uses_injected_drive_gateway(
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
    session_as_orm = cast(Session, session)
    fake_drive_client = FakeDriveClient()
    drive_client: GoogleDriveVerifier = fake_drive_client

    def fake_get_valid_google_access_token(
        given_session: Session,
        given_settings: Settings,
        given_connection: GoogleConnection,
    ) -> str:
        assert given_session is session_as_orm
        assert given_settings is settings
        assert given_connection is connection
        return "access-token"

    monkeypatch.setattr(
        google_connections_module,
        "get_valid_google_access_token",
        fake_get_valid_google_access_token,
    )

    google_connections_module.verify_google_drive_connection(
        session_as_orm, settings, connection, drive_client
    )

    assert fake_drive_client.access_tokens == ["access-token"]


def test_google_drive_request_refreshes_after_token_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("expired token", kind="authentication", status_code=401)
    ]
    monkeypatch.setattr(
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )
    monkeypatch.setattr(
        google_connections_module,
        "refresh_google_access_token",
        lambda *_args: "fresh-token",
    )

    google_connections_module.verify_google_drive_connection(
        cast(Session, FakeSession()),
        settings,
        connection,
        fake_drive_client,
    )

    assert fake_drive_client.access_tokens == ["expired-token", "fresh-token"]


def test_google_drive_request_surfaces_refresh_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("revoked token", kind="authentication", status_code=401)
    ]
    monkeypatch.setattr(
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )
    monkeypatch.setattr(
        google_connections_module,
        "refresh_google_access_token",
        lambda *_args: (_ for _ in ()).throw(
            GoogleCredentialError("Google access-token refresh failed")
        ),
    )

    with pytest.raises(GoogleCredentialError, match="refresh failed"):
        google_connections_module.verify_google_drive_connection(
            cast(Session, FakeSession()),
            settings,
            connection,
            fake_drive_client,
        )


def test_google_drive_request_refreshes_at_most_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    fake_drive_client = FakeDriveClient()
    fake_drive_client.verify_errors = [
        GoogleApiError("expired token", kind="authentication", status_code=401),
        GoogleApiError("refreshed token rejected", kind="authentication", status_code=401),
    ]
    refresh_calls = 0
    monkeypatch.setattr(
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "expired-token",
    )

    def fake_refresh(*_args: object) -> str:
        nonlocal refresh_calls
        refresh_calls += 1
        return "fresh-token"

    monkeypatch.setattr(google_connections_module, "refresh_google_access_token", fake_refresh)

    with pytest.raises(GoogleApiError, match="rejected"):
        google_connections_module.verify_google_drive_connection(
            cast(Session, FakeSession()),
            settings,
            connection,
            fake_drive_client,
        )

    assert refresh_calls == 1
    assert fake_drive_client.access_tokens == ["expired-token", "fresh-token"]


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
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )

    folders = google_connections_module.list_all_google_drive_folders(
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
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )

    with pytest.raises(GoogleApiError, match="non-advancing"):
        google_connections_module.list_all_google_drive_folders(
            cast(Session, FakeSession()),
            settings,
            connection,
            drive_client=fake_drive_client,
        )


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
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: "access-token",
    )
    result = google_connections_module.list_google_drive_documents_with_status(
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


def test_verify_google_drive_connection_propagates_credential_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()
    connection = GoogleConnection(
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )
    monkeypatch.setattr(
        google_connections_module,
        "get_valid_google_access_token",
        lambda *_args: (_ for _ in ()).throw(GoogleCredentialError("refresh failed")),
    )
    with pytest.raises(GoogleCredentialError, match="refresh failed"):
        google_connections_module.verify_google_drive_connection(
            cast(Session, FakeSession()), settings, connection
        )


def test_disconnect_google_connection_deletes_and_commits() -> None:
    session = FakeSession()
    connection = GoogleConnection(
        id=UUID(int=1),
        user_id=UUID(int=0),
        google_account_id="google-id",
        email="user@example.com",
        scopes=[],
    )

    google_connections_module.disconnect_google_connection(cast(Session, session), connection)

    assert len(session.executed_statements) == 1
    assert session.commits == 1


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
    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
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

    changes, bookmark = google_connections_module.list_all_drive_changes(
        cast(Session, FakeSession()), Settings(), _token_connection(), "start", drive_client=client
    )

    assert [change.file_id for change in changes] == ["a", "b"]
    assert bookmark == "next-bookmark"
    assert client.requested == ["start", "page-2"]


def test_list_all_drive_changes_rejects_a_looping_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
    looping = GoogleDriveChangePage(changes=(), next_page_token="start", new_start_page_token=None)
    client = FakeChangeClient({"start": looping})

    with pytest.raises(GoogleApiError, match="non-advancing"):
        google_connections_module.list_all_drive_changes(
            cast(Session, FakeSession()),
            Settings(),
            _token_connection(),
            "start",
            drive_client=client,
        )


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

    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
    client = BatchClient()
    folder_ids = [f"folder-{number}" for number in range(120)]

    result = google_connections_module.list_google_drive_documents_with_status(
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


def _doc(file_id: str) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=file_id,
        name=file_id,
        mime_type="application/vnd.google-apps.document",
        parents=(),
        created_at=None,
        modified_at=None,
        web_url=None,
    )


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
        return GoogleDriveFilePage(files=(_doc(folder_ids[0]),), next_page_token=None)


def _list_with(
    monkeypatch: pytest.MonkeyPatch, client: FailingBatchClient, refreshes: list[str]
) -> google_connections_module.GoogleDriveDocumentsResult:
    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "old"
    )

    def refresh(*_args: object) -> str:
        refreshes.append("refresh")
        return "new"

    monkeypatch.setattr(google_connections_module, "refresh_google_access_token", refresh)
    return google_connections_module.list_google_drive_documents_with_status(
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
        return None if file_id == "gone" else _doc(file_id)

    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
    monkeypatch.setattr(GoogleDriveClient, "get_document_metadata", metadata)
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    def fetch(file_ids: list[str]) -> google_connections_module.GoogleDriveDocumentsResult:
        return google_connections_module.fetch_picked_google_docs(
            cast(Session, FakeSession()), Settings(), connection, file_ids
        )

    fine = fetch(["doc-1", "gone", "doc-2"])
    broken = fetch(["doc-1", "broken"])

    assert sorted(file.id for file in fine.files) == ["doc-1", "doc-2"]
    assert fine.complete is True
    # A pick that could not be read leaves the listing incomplete, so nothing is removed.
    assert [file.id for file in broken.files] == ["doc-1"]
    assert broken.complete is False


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
        return GoogleDriveFilePage(files=(_doc("doc-1"),), next_page_token=None)

    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
    monkeypatch.setattr(GoogleDriveClient, "list_folders", list_folders)
    monkeypatch.setattr(GoogleDriveClient, "list_owned_documents", list_owned_documents)
    monkeypatch.setattr(GoogleDriveClient, "get_root_folder_id", lambda *_args: "root-id")
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    result = google_connections_module.list_drive_in_parallel(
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

    monkeypatch.setattr(
        google_connections_module, "get_valid_google_access_token", lambda *_args: "token"
    )
    monkeypatch.setattr(GoogleDriveClient, "list_folders", broken)
    monkeypatch.setattr(GoogleDriveClient, "get_root_folder_id", lambda *_args: "root-id")
    connection = GoogleConnection(
        user_id=UUID(int=0), google_account_id="google-id", email="u@example.com", scopes=[]
    )

    with pytest.raises(GoogleApiError):
        google_connections_module.list_drive_in_parallel(
            cast(Session, FakeSession()), Settings(), connection, ["folders", "root"]
        )
