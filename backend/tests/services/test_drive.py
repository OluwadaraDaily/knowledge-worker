import time
from datetime import datetime

import httpx
import pytest

from app.integrations.google.client import GoogleApiError
from app.integrations.google.docs import GOOGLE_DOCS_DOCUMENTS_URL, GoogleDocsClient
from app.integrations.google.drive import (
    GOOGLE_DRIVE_ABOUT_URL,
    GOOGLE_DRIVE_CHANGES_URL,
    GOOGLE_DRIVE_DOCUMENT_FIELDS,
    GOOGLE_DRIVE_FILES_URL,
    GOOGLE_DRIVE_FOLDER_FIELDS,
    GOOGLE_DRIVE_FOLDER_QUERY,
    GOOGLE_DRIVE_START_PAGE_TOKEN_URL,
    GoogleDriveClient,
)
from app.integrations.google.interfaces import (
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolder,
    GoogleDriveFolderPage,
)


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        payload: object | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        if self.status_code < 400:
            return
        request = httpx.Request("GET", GOOGLE_DRIVE_ABOUT_URL)
        response = httpx.Response(self.status_code, request=request)
        raise httpx.HTTPStatusError("request failed", request=request, response=response)

    def json(self) -> object:
        if self.payload is None:
            raise ValueError("response payload is unavailable")
        return self.payload


class FakeClient:
    def __init__(self, *responses: FakeResponse | BaseException) -> None:
        self.responses = list(responses)
        self.url: str | None = None
        self.params: dict[str, str] | None = None
        self.headers: dict[str, str] | None = None

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def get(
        self,
        url: str,
        *,
        params: dict[str, str],
        headers: dict[str, str],
    ) -> FakeResponse:
        self.url = url
        self.params = params
        self.headers = headers
        if not self.responses:
            raise httpx.TimeoutException("request timed out")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def test_drive_verification_sends_bearer_token_and_minimal_about_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(FakeResponse(200, {}))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    GoogleDriveClient().verify_access("access-token")

    assert fake_client.url == GOOGLE_DRIVE_ABOUT_URL
    assert fake_client.params == {"fields": "user"}
    assert fake_client.headers == {"Authorization": "Bearer access-token"}


def test_drive_verification_rejects_unauthorized_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(FakeResponse(401))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    with pytest.raises(GoogleApiError, match="rejected") as error:
        GoogleDriveClient().verify_access("expired-token")
    assert error.value.kind == "authentication"


def test_drive_verification_wraps_network_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

    with pytest.raises(GoogleApiError, match="request failed") as error:
        GoogleDriveClient().verify_access("access-token")
    assert error.value.kind == "transient"


def test_drive_verification_retries_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient(httpx.TimeoutException("request timed out"), FakeResponse(200, {}))
    sleeps: list[float] = []
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)
    monkeypatch.setattr(time, "sleep", sleeps.append)

    GoogleDriveClient().verify_access("access-token")

    assert sleeps == [0.5]


def test_drive_requests_retry_rate_limits_and_honor_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate_limited = FakeResponse(
        429,
        {"error": {"errors": [{"reason": "rateLimitExceeded"}]}},
        headers={"Retry-After": "2"},
    )
    fake_client = FakeClient(rate_limited, FakeResponse(200, {}))
    sleeps: list[float] = []
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)
    monkeypatch.setattr(time, "sleep", sleeps.append)

    GoogleDriveClient().verify_access("access-token")

    assert sleeps == [2.0]


def test_drive_requests_exhausted_rate_limits_raise_a_safe_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate_limited = FakeResponse(
        403,
        {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}},
    )
    fake_client = FakeClient(rate_limited, rate_limited, rate_limited)
    sleeps: list[float] = []
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)
    monkeypatch.setattr(time, "sleep", sleeps.append)

    with pytest.raises(GoogleApiError) as error:
        GoogleDriveClient().verify_access("access-token")

    assert error.value.kind == "rate_limit"
    assert error.value.retry_after_seconds is None
    assert sleeps == [0.5, 1.0]


def test_drive_folder_listing_sends_pagination_and_ownership_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "nextPageToken": "next-page",
                "files": [
                    {
                        "id": "folder-1",
                        "name": "Projects",
                        "mimeType": "application/vnd.google-apps.folder",
                        "parents": ["root"],
                        "ownedByMe": True,
                        "trashed": False,
                    }
                ],
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    page = GoogleDriveClient().list_folders(
        "access-token",
        page_token="previous-page",
        page_size=25,
    )

    assert fake_client.url == GOOGLE_DRIVE_FILES_URL
    assert fake_client.params == {
        "corpora": "user",
        "fields": GOOGLE_DRIVE_FOLDER_FIELDS,
        "pageSize": "25",
        "q": GOOGLE_DRIVE_FOLDER_QUERY,
        "spaces": "drive",
        "pageToken": "previous-page",
    }
    assert page == GoogleDriveFolderPage(
        folders=(GoogleDriveFolder(id="folder-1", name="Projects", parents=("root",)),),
        next_page_token="next-page",
    )


def test_drive_folder_listing_rejects_malformed_folder_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(FakeResponse(200, {"files": [{"id": "folder-1"}]}))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    with pytest.raises(GoogleApiError, match="invalid folder metadata") as error:
        GoogleDriveClient().list_folders("access-token")
    assert error.value.kind == "malformed"


def test_drive_folder_listing_rejects_malformed_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(FakeResponse(200))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    with pytest.raises(GoogleApiError, match="invalid JSON") as error:
        GoogleDriveClient().list_folders("access-token")
    assert error.value.kind == "malformed"


def test_drive_folder_listing_excludes_unowned_and_trashed_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "files": [
                    {
                        "id": "owned-folder",
                        "name": "Owned",
                        "mimeType": "application/vnd.google-apps.folder",
                        "ownedByMe": True,
                        "trashed": False,
                    },
                    {
                        "id": "shared-folder",
                        "name": "Shared",
                        "mimeType": "application/vnd.google-apps.folder",
                        "ownedByMe": False,
                        "trashed": False,
                    },
                    {
                        "id": "trashed-folder",
                        "name": "Trashed",
                        "mimeType": "application/vnd.google-apps.folder",
                        "ownedByMe": True,
                        "trashed": True,
                    },
                ]
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    page = GoogleDriveClient().list_folders("access-token")

    assert [folder.id for folder in page.folders] == ["owned-folder"]


def test_drive_document_listing_keeps_owned_shared_docs_and_excludes_unowned_docs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "nextPageToken": "next-page",
                "files": [
                    {
                        "id": "doc-1",
                        "name": "Research notes",
                        "mimeType": "application/vnd.google-apps.document",
                        "parents": ["folder-1"],
                        "ownedByMe": True,
                        "trashed": False,
                        "createdTime": "2026-08-28T10:00:00Z",
                        "modifiedTime": "2026-08-28T11:00:00Z",
                        "version": "42",
                        "webViewLink": "https://docs.google.com/document/d/doc-1/edit",
                    },
                    {"id": "pdf-1", "name": "Scan", "mimeType": "application/pdf"},
                    {
                        "id": "sub",
                        "name": "Subfolder",
                        "mimeType": "application/vnd.google-apps.folder",
                    },
                    {
                        "id": "shared-doc",
                        "name": "Shared",
                        "mimeType": "application/vnd.google-apps.document",
                        "ownedByMe": False,
                        "trashed": False,
                    },
                    {
                        "id": "shared-owned-doc",
                        "name": "Shared with someone",
                        "mimeType": "application/vnd.google-apps.document",
                        "ownedByMe": True,
                        "shared": True,
                        "trashed": False,
                    },
                    {
                        "id": "doc-1",
                        "name": "Research notes duplicate",
                        "mimeType": "application/vnd.google-apps.document",
                        "parents": ["folder-1"],
                        "ownedByMe": True,
                        "trashed": False,
                    },
                ],
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    page = GoogleDriveClient().list_documents(
        "access-token",
        ["folder-1", "it's"],
        page_token="previous-page",
        page_size=25,
    )

    assert fake_client.params == {
        "corpora": "user",
        "fields": GOOGLE_DRIVE_DOCUMENT_FIELDS,
        "pageSize": "25",
        # Only the given folders, with quotes in ids escaped.
        "q": "('folder-1' in parents or 'it\\'s' in parents) and mimeType != "
        "'application/vnd.google-apps.folder' and trashed = false and 'me' in owners",
        "spaces": "drive",
        "pageToken": "previous-page",
    }
    assert page == GoogleDriveFilePage(
        files=(
            GoogleDriveFile(
                id="doc-1",
                name="Research notes",
                mime_type="application/vnd.google-apps.document",
                parents=("folder-1",),
                created_at=datetime.fromisoformat("2026-08-28T10:00:00+00:00"),
                modified_at=datetime.fromisoformat("2026-08-28T11:00:00+00:00"),
                web_url="https://docs.google.com/document/d/doc-1/edit",
                version="42",
            ),
            # Owned Docs stay in scope even when shared with someone.
            GoogleDriveFile(
                id="shared-owned-doc",
                name="Shared with someone",
                mime_type="application/vnd.google-apps.document",
                parents=(),
                created_at=None,
                modified_at=None,
                web_url=None,
            ),
        ),
        next_page_token="next-page",
        # The PDF is counted as skipped; the subfolder is neither a Doc nor counted.
        other_files=1,
    )


def test_drive_document_listing_needs_at_least_one_folder() -> None:
    with pytest.raises(ValueError, match="folder_ids"):
        GoogleDriveClient().list_documents("access-token", [])


def test_google_docs_client_returns_raw_structural_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "documentId": "doc-1",
                "title": "Research notes",
                "body": {"content": [{"startIndex": 1, "paragraph": {}}]},
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    document = GoogleDocsClient().get_document("access-token", "doc-1")

    assert fake_client.url == f"{GOOGLE_DOCS_DOCUMENTS_URL}/doc-1"
    assert document.document_id == "doc-1"
    assert document.title == "Research notes"
    assert document.body_content == ({"startIndex": 1, "paragraph": {}},)


def test_google_docs_client_accepts_lists_keyed_by_list_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The real Docs API returns `lists` as a map; an array check rejected every doc with bullets.
    list_definition = {"listProperties": {"nestingLevels": [{"glyphType": "DECIMAL"}]}}
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "documentId": "doc-1",
                "title": "Bulleted",
                "body": {"content": []},
                "lists": {"kix.list-1": list_definition},
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    document = GoogleDocsClient().get_document("access-token", "doc-1")

    assert document.lists == {"kix.list-1": list_definition}


def test_google_docs_client_rejects_malformed_list_definitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "documentId": "doc-1",
                "title": "Bulleted",
                "body": {"content": []},
                "lists": {"kix.list-1": "not-a-list-definition"},
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    with pytest.raises(GoogleApiError) as error:
        GoogleDocsClient().get_document("access-token", "doc-1")

    assert error.value.kind == "malformed"


def test_google_docs_client_accepts_an_empty_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(
        FakeResponse(200, {"documentId": "doc-1", "title": "Empty", "body": {"content": []}})
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    document = GoogleDocsClient().get_document("access-token", "doc-1")

    assert document.body_content == ()


def test_drive_client_returns_the_change_feed_start_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = FakeClient(FakeResponse(200, {"startPageToken": "4521"}))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    assert GoogleDriveClient().get_start_page_token("access-token") == "4521"
    assert fake_client.url == GOOGLE_DRIVE_START_PAGE_TOKEN_URL


@pytest.mark.parametrize("payload", [{}, {"startPageToken": ""}, {"startPageToken": 7}, []])
def test_drive_client_rejects_a_malformed_change_token(
    monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    monkeypatch.setattr(httpx, "Client", lambda timeout: FakeClient(FakeResponse(200, payload)))

    with pytest.raises(GoogleApiError) as error:
        GoogleDriveClient().get_start_page_token("access-token")

    assert error.value.kind == "malformed"


def _doc(file_id: str, **overrides: object) -> dict[str, object]:
    return {
        "id": file_id,
        "name": file_id,
        "mimeType": "application/vnd.google-apps.document",
        "parents": ["folder"],
        "ownedByMe": True,
        **overrides,
    }


def test_drive_client_reads_the_change_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient(
        FakeResponse(
            200,
            {
                "newStartPageToken": "next-bookmark",
                "changes": [
                    {"fileId": "edited", "file": _doc("edited")},
                    {"fileId": "deleted", "removed": True},
                    {"fileId": "binned", "file": _doc("binned", trashed=True)},
                    {
                        "fileId": "a-folder",
                        "file": {
                            "id": "a-folder",
                            "mimeType": "application/vnd.google-apps.folder",
                        },
                    },
                ],
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    page = GoogleDriveClient().list_changes("access-token", "bookmark")

    assert fake_client.url == GOOGLE_DRIVE_CHANGES_URL
    assert fake_client.params is not None and fake_client.params["pageToken"] == "bookmark"
    assert [(change.file_id, change.file is not None) for change in page.changes] == [
        ("edited", True),
        ("deleted", False),
        ("binned", False),
        ("a-folder", False),
    ]
    # Folder changes are flagged so syncs know a cached folder list is out of date.
    assert [change.file_id for change in page.changes if change.is_folder] == ["a-folder"]
    assert page.new_start_page_token == "next-bookmark"
    assert page.next_page_token is None


@pytest.mark.parametrize(
    "payload",
    [
        {"changes": []},  # neither a next page nor a new bookmark
        {"changes": "nope", "newStartPageToken": "t"},
        {"changes": [{"removed": True}], "newStartPageToken": "t"},
    ],
)
def test_drive_client_rejects_a_malformed_change_feed(
    monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    monkeypatch.setattr(httpx, "Client", lambda timeout: FakeClient(FakeResponse(200, payload)))

    with pytest.raises(GoogleApiError) as error:
        GoogleDriveClient().list_changes("access-token", "bookmark")

    assert error.value.kind == "malformed"


def test_drive_client_reads_the_my_drive_folder_id(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient(FakeResponse(200, {"id": "root-id"}))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    assert GoogleDriveClient().get_root_folder_id("access-token") == "root-id"
    assert fake_client.url == f"{GOOGLE_DRIVE_FILES_URL}/root"
    assert fake_client.params == {"fields": "id"}


def test_drive_client_rejects_a_malformed_my_drive_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(httpx, "Client", lambda timeout: FakeClient(FakeResponse(200, {})))

    with pytest.raises(GoogleApiError) as error:
        GoogleDriveClient().get_root_folder_id("access-token")
    assert error.value.kind == "malformed"


@pytest.mark.parametrize(
    ("response", "kept"),
    [
        (FakeResponse(200, _doc("doc-1")), True),
        (FakeResponse(404), False),  # deleted, or no longer visible to this account
        (FakeResponse(200, _doc("doc-1", mimeType="application/pdf")), False),
        (FakeResponse(200, _doc("doc-1", ownedByMe=False)), False),
        (FakeResponse(200, _doc("doc-1", trashed=True)), False),
    ],
)
def test_drive_client_reads_one_picked_doc_and_leaves_out_unusable_ones(
    monkeypatch: pytest.MonkeyPatch, response: FakeResponse, kept: bool
) -> None:
    fake_client = FakeClient(response)
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    file = GoogleDriveClient().get_document_metadata("access-token", "doc-1")

    assert (file is not None) is kept
    assert fake_client.url == f"{GOOGLE_DRIVE_FILES_URL}/doc-1"


def test_drive_client_raises_other_errors_for_a_picked_doc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(httpx, "Client", lambda timeout: FakeClient(FakeResponse(401)))

    with pytest.raises(GoogleApiError) as error:
        GoogleDriveClient().get_document_metadata("access-token", "doc-1")
    assert error.value.kind == "authentication"


def test_drive_lists_every_owned_doc_newest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient(FakeResponse(200, {"nextPageToken": "p2", "files": [_doc("doc-1")]}))
    monkeypatch.setattr(httpx, "Client", lambda timeout: fake_client)

    page = GoogleDriveClient().list_owned_documents("access-token", page_token="p1")

    assert [file.id for file in page.files] == ["doc-1"]
    assert page.next_page_token == "p2"
    assert fake_client.params is not None
    assert fake_client.params["q"] == (
        "mimeType = 'application/vnd.google-apps.document' and trashed = false and 'me' in owners"
    )
    assert fake_client.params["orderBy"] == "modifiedTime desc"
    assert fake_client.params["pageToken"] == "p1"
