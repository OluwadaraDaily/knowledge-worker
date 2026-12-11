from collections.abc import Sequence
from datetime import datetime
from urllib.parse import quote

from app.integrations.google.client import GoogleApiClient, GoogleApiError
from app.integrations.google.interfaces import (
    GoogleDriveChange,
    GoogleDriveChangePage,
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolder,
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
GOOGLE_DRIVE_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
GOOGLE_DRIVE_FOLDER_QUERY = f"mimeType = '{GOOGLE_DRIVE_FOLDER_MIME_TYPE}' and trashed = false"
GOOGLE_DRIVE_FOLDER_FIELDS = "nextPageToken,files(id,name,mimeType,parents,ownedByMe,trashed)"
GOOGLE_DRIVE_MAX_PAGE_SIZE = 1000
GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document"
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
        return _parse_document_page(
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
        return _parse_document_file(payload)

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
        return _parse_change_page(payload)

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

        return _parse_folder_page(payload)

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
        return _parse_document_page(
            self._api_client.get_json(access_token, GOOGLE_DRIVE_FILES_URL, params=params)
        )


def _quote(value: str) -> str:
    """Escape a value for a Drive query string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _parse_folder_page(payload: object) -> GoogleDriveFolderPage:
    if not isinstance(payload, dict):
        raise GoogleApiError(
            "Google Drive returned an invalid folder response",
            kind="malformed",
        )

    raw_files = payload.get("files")
    if not isinstance(raw_files, list):
        raise GoogleApiError(
            "Google Drive returned an invalid folder response",
            kind="malformed",
        )

    folders: list[GoogleDriveFolder] = []
    for raw_file in raw_files:
        if not isinstance(raw_file, dict):
            raise GoogleApiError(
                "Google Drive returned invalid folder metadata",
                kind="malformed",
            )

        file_id = raw_file.get("id")
        name = raw_file.get("name")
        mime_type = raw_file.get("mimeType")
        if (
            not isinstance(file_id, str)
            or not isinstance(name, str)
            or mime_type != GOOGLE_DRIVE_FOLDER_MIME_TYPE
        ):
            raise GoogleApiError(
                "Google Drive returned invalid folder metadata",
                kind="malformed",
            )

        if raw_file.get("ownedByMe") is not True or raw_file.get("trashed", False) is not False:
            continue

        raw_parents = raw_file.get("parents", [])
        if not isinstance(raw_parents, list):
            raise GoogleApiError(
                "Google Drive returned invalid folder metadata",
                kind="malformed",
            )
        parents: list[str] = []
        for parent in raw_parents:
            if not isinstance(parent, str):
                raise GoogleApiError(
                    "Google Drive returned invalid folder metadata",
                    kind="malformed",
                )
            parents.append(parent)
        folders.append(GoogleDriveFolder(id=file_id, name=name, parents=tuple(parents)))

    raw_next_page_token = payload.get("nextPageToken")
    if raw_next_page_token is not None and not isinstance(raw_next_page_token, str):
        raise GoogleApiError(
            "Google Drive returned an invalid folder response",
            kind="malformed",
        )

    return GoogleDriveFolderPage(
        folders=tuple(folders),
        next_page_token=raw_next_page_token or None,
    )


def _parse_document_page(payload: object) -> GoogleDriveFilePage:
    if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
        raise GoogleApiError("Google Drive returned an invalid document response", kind="malformed")

    files: list[GoogleDriveFile] = []
    other_files = 0
    seen_file_ids: set[str] = set()
    for raw_file in payload["files"]:
        if not isinstance(raw_file, dict):
            raise GoogleApiError(
                "Google Drive returned invalid document metadata", kind="malformed"
            )
        mime_type = raw_file.get("mimeType")
        if mime_type == GOOGLE_DRIVE_FOLDER_MIME_TYPE:
            continue
        if mime_type != GOOGLE_DOC_MIME_TYPE:
            other_files += 1
            continue
        file_id = raw_file.get("id")
        if file_id in seen_file_ids:
            continue
        parsed = _parse_document_file(raw_file)
        seen_file_ids.add(str(file_id))
        if parsed is not None:
            files.append(parsed)

    next_page_token = payload.get("nextPageToken")
    if next_page_token is not None and not isinstance(next_page_token, str):
        raise GoogleApiError("Google Drive returned an invalid document response", kind="malformed")
    return GoogleDriveFilePage(
        files=tuple(files), next_page_token=next_page_token or None, other_files=other_files
    )


def _parse_document_file(raw_file: dict[str, object]) -> GoogleDriveFile | None:
    """Parse one Doc's metadata; None when it is not owned or is trashed.

    Owned Docs are included even when shared with others (see decision-log, 2026-12-10).
    """
    file_id = raw_file.get("id")
    name = raw_file.get("name")
    if not isinstance(file_id, str) or not isinstance(name, str):
        raise GoogleApiError("Google Drive returned invalid document metadata", kind="malformed")
    if raw_file.get("ownedByMe") is not True or raw_file.get("trashed", False) is not False:
        return None
    raw_parents = raw_file.get("parents", [])
    if not isinstance(raw_parents, list) or not all(
        isinstance(parent, str) for parent in raw_parents
    ):
        raise GoogleApiError("Google Drive returned invalid document metadata", kind="malformed")
    web_url = raw_file.get("webViewLink")
    version = raw_file.get("version")
    if (web_url is not None and not isinstance(web_url, str)) or (
        version is not None and not isinstance(version, str)
    ):
        raise GoogleApiError("Google Drive returned invalid document metadata", kind="malformed")
    return GoogleDriveFile(
        id=file_id,
        name=name,
        mime_type=GOOGLE_DOC_MIME_TYPE,
        parents=tuple(raw_parents),
        created_at=_parse_drive_timestamp(raw_file.get("createdTime")),
        modified_at=_parse_drive_timestamp(raw_file.get("modifiedTime")),
        web_url=web_url,
        version=version,
    )


def _parse_change_page(payload: object) -> GoogleDriveChangePage:
    if not isinstance(payload, dict) or not isinstance(payload.get("changes"), list):
        raise GoogleApiError("Google Drive returned an invalid change response", kind="malformed")
    changes: list[GoogleDriveChange] = []
    for raw_change in payload["changes"]:
        if not isinstance(raw_change, dict) or not isinstance(raw_change.get("fileId"), str):
            raise GoogleApiError("Google Drive returned an invalid change", kind="malformed")
        raw_file = raw_change.get("file")
        file = (
            _parse_document_file(raw_file)
            if raw_change.get("removed") is not True
            and isinstance(raw_file, dict)
            and raw_file.get("mimeType") == GOOGLE_DOC_MIME_TYPE
            else None
        )
        is_folder = (
            isinstance(raw_file, dict) and raw_file.get("mimeType") == GOOGLE_DRIVE_FOLDER_MIME_TYPE
        )
        changes.append(
            GoogleDriveChange(file_id=raw_change["fileId"], file=file, is_folder=is_folder)
        )
    tokens = (payload.get("nextPageToken"), payload.get("newStartPageToken"))
    if any(token is not None and not isinstance(token, str) for token in tokens):
        raise GoogleApiError("Google Drive returned an invalid change response", kind="malformed")
    next_page_token, new_start_page_token = tokens
    if not next_page_token and not new_start_page_token:
        # The last page must carry the next bookmark; without it nothing can advance.
        raise GoogleApiError("Google Drive returned an invalid change response", kind="malformed")
    return GoogleDriveChangePage(
        changes=tuple(changes),
        next_page_token=next_page_token or None,
        new_start_page_token=new_start_page_token or None,
    )


def _parse_drive_timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise GoogleApiError("Google Drive returned invalid document metadata", kind="malformed")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise GoogleApiError(
            "Google Drive returned invalid document metadata", kind="malformed"
        ) from error
