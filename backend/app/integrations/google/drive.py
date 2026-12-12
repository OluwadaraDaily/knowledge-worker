from collections.abc import Sequence
from urllib.parse import quote

from app.integrations.google.client import GoogleApiClient, GoogleApiError
from app.integrations.google.drive_parsing import (
    GOOGLE_DOC_MIME_TYPE,
    GOOGLE_DRIVE_FOLDER_MIME_TYPE,
    parse_change_page,
    parse_document_file,
    parse_document_page,
    parse_folder_page,
)
from app.integrations.google.interfaces import (
    GoogleDriveChangePage,
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolderPage,
)

GOOGLE_DRIVE_ABOUT_URL = "https://www.googleapis.com/drive/v3/about"
GOOGLE_DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
GOOGLE_DRIVE_START_PAGE_TOKEN_URL = "https://www.googleapis.com/drive/v3/changes/startPageToken"
GOOGLE_DRIVE_CHANGES_URL = "https://www.googleapis.com/drive/v3/changes"
GOOGLE_DRIVE_CHANGE_FIELDS = (
    "nextPageToken,newStartPageToken,changes(fileId,removed,file(id,name,mimeType,"
    "parents,ownedByMe,trashed,createdTime,modifiedTime,version,webViewLink))"
)
GOOGLE_DRIVE_FOLDER_QUERY = f"mimeType = '{GOOGLE_DRIVE_FOLDER_MIME_TYPE}' and trashed = false"
GOOGLE_DRIVE_FOLDER_FIELDS = "nextPageToken,files(id,name,mimeType,parents,ownedByMe,trashed)"
GOOGLE_DRIVE_MAX_PAGE_SIZE = 1000
# Every owned Doc, for picking Docs one by one.
GOOGLE_DRIVE_OWNED_DOCS_QUERY = (
    f"mimeType = '{GOOGLE_DOC_MIME_TYPE}' and trashed = false and 'me' in owners"
)
# Owned, non-folder files directly inside given folders; Docs are synced, the rest counted.
GOOGLE_DRIVE_FOLDER_FILES_QUERY = (
    "({parents}) and mimeType != '"
    + GOOGLE_DRIVE_FOLDER_MIME_TYPE
    + "' and trashed = false and 'me' in owners"
)
GOOGLE_DRIVE_FILE_FIELDS = (
    "id,name,mimeType,parents,ownedByMe,trashed,createdTime,modifiedTime,version,webViewLink"
)
GOOGLE_DRIVE_DOCUMENT_FIELDS = f"nextPageToken,files({GOOGLE_DRIVE_FILE_FIELDS})"


class GoogleDriveClient:
    """HTTP client for the Google Drive API."""

    def __init__(self, api_client: GoogleApiClient | None = None) -> None:
        self._api_client = api_client if api_client is not None else GoogleApiClient()

    def verify_access(self, access_token: str) -> None:
        self._api_client.get(
            access_token,
            GOOGLE_DRIVE_ABOUT_URL,
            params={"fields": "user"},
        )

    def list_owned_documents(
        self, access_token: str, *, page_token: str | None = None
    ) -> GoogleDriveFilePage:
        """One page of every owned Doc, newest first."""
        params = {
            "corpora": "user",
            "fields": GOOGLE_DRIVE_DOCUMENT_FIELDS,
            "pageSize": str(GOOGLE_DRIVE_MAX_PAGE_SIZE),
            "q": GOOGLE_DRIVE_OWNED_DOCS_QUERY,
            "spaces": "drive",
            "orderBy": "modifiedTime desc",
        }
        if page_token:
            params["pageToken"] = page_token
        return parse_document_page(
            self._api_client.get_json(access_token, GOOGLE_DRIVE_FILES_URL, params=params)
        )

    def get_document_metadata(self, access_token: str, file_id: str) -> GoogleDriveFile | None:
        """One Doc's metadata; None when it is gone, not a Doc, not owned, or binned."""
        if not file_id:
            raise ValueError("file_id must not be empty")
        try:
            payload = self._api_client.get_json(
                access_token,
                f"{GOOGLE_DRIVE_FILES_URL}/{quote(file_id, safe='')}",
                params={"fields": GOOGLE_DRIVE_FILE_FIELDS},
            )
        except GoogleApiError as error:
            if error.status_code == 404:  # deleted, or no longer shared with this account
                return None
            raise
        if not isinstance(payload, dict):
            raise GoogleApiError(
                "Google Drive returned invalid document metadata", kind="malformed"
            )
        if payload.get("mimeType") != GOOGLE_DOC_MIME_TYPE:
            return None
        return parse_document_file(payload)

    def get_root_folder_id(self, access_token: str) -> str:
        """The id of the user's My Drive, the parent of everything not in a folder."""
        payload = self._api_client.get_json(
            access_token, f"{GOOGLE_DRIVE_FILES_URL}/root", params={"fields": "id"}
        )
        root_id = payload.get("id") if isinstance(payload, dict) else None
        if not isinstance(root_id, str) or not root_id:
            raise GoogleApiError("Google Drive returned an invalid root folder", kind="malformed")
        return root_id

    def get_start_page_token(self, access_token: str) -> str:
        payload = self._api_client.get_json(
            access_token, GOOGLE_DRIVE_START_PAGE_TOKEN_URL, params={}
        )
        token = payload.get("startPageToken") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token:
            raise GoogleApiError("Google Drive returned an invalid change token", kind="malformed")
        return token

    def list_changes(self, access_token: str, page_token: str) -> GoogleDriveChangePage:
        payload = self._api_client.get_json(
            access_token,
            GOOGLE_DRIVE_CHANGES_URL,
            params={
                "pageToken": page_token,
                "fields": GOOGLE_DRIVE_CHANGE_FIELDS,
                "includeRemoved": "true",
                "spaces": "drive",
                "pageSize": str(GOOGLE_DRIVE_MAX_PAGE_SIZE),
            },
        )
        return parse_change_page(payload)

    def list_folders(
        self,
        access_token: str,
        *,
        page_token: str | None = None,
        page_size: int = 1000,
    ) -> GoogleDriveFolderPage:
        if not 1 <= page_size <= GOOGLE_DRIVE_MAX_PAGE_SIZE:
            raise ValueError("page_size must be between 1 and 1000")

        params = {
            "corpora": "user",
            "fields": GOOGLE_DRIVE_FOLDER_FIELDS,
            "pageSize": str(page_size),
            "q": GOOGLE_DRIVE_FOLDER_QUERY,
            "spaces": "drive",
        }
        if page_token:
            params["pageToken"] = page_token

        payload = self._api_client.get_json(access_token, GOOGLE_DRIVE_FILES_URL, params=params)

        return parse_folder_page(payload)

    def list_documents(
        self,
        access_token: str,
        folder_ids: Sequence[str],
        *,
        page_token: str | None = None,
        page_size: int = 1000,
    ) -> GoogleDriveFilePage:
        if not 1 <= page_size <= GOOGLE_DRIVE_MAX_PAGE_SIZE:
            raise ValueError("page_size must be between 1 and 1000")
        if not folder_ids:
            raise ValueError("folder_ids must not be empty")
        parents = " or ".join(f"'{_quote(folder_id)}' in parents" for folder_id in folder_ids)
        params = {
            "corpora": "user",
            "fields": GOOGLE_DRIVE_DOCUMENT_FIELDS,
            "pageSize": str(page_size),
            "q": GOOGLE_DRIVE_FOLDER_FILES_QUERY.format(parents=parents),
            "spaces": "drive",
        }
        if page_token:
            params["pageToken"] = page_token
        return parse_document_page(
            self._api_client.get_json(access_token, GOOGLE_DRIVE_FILES_URL, params=params)
        )


def _quote(value: str) -> str:
    """Escape a value for a Drive query string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")
