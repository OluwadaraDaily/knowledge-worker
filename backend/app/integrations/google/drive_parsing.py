"""Turn Google Drive API responses into typed pages, rejecting malformed ones."""

from datetime import datetime

from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import (
    GoogleDriveChange,
    GoogleDriveChangePage,
    GoogleDriveFile,
    GoogleDriveFilePage,
    GoogleDriveFolder,
    GoogleDriveFolderPage,
)

GOOGLE_DRIVE_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document"


def parse_folder_page(payload: object) -> GoogleDriveFolderPage:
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


def parse_document_page(payload: object) -> GoogleDriveFilePage:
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
        parsed = parse_document_file(raw_file)
        seen_file_ids.add(str(file_id))
        if parsed is not None:
            files.append(parsed)

    next_page_token = payload.get("nextPageToken")
    if next_page_token is not None and not isinstance(next_page_token, str):
        raise GoogleApiError("Google Drive returned an invalid document response", kind="malformed")
    return GoogleDriveFilePage(
        files=tuple(files), next_page_token=next_page_token or None, other_files=other_files
    )


def parse_document_file(raw_file: dict[str, object]) -> GoogleDriveFile | None:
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
        created_at=parse_drive_timestamp(raw_file.get("createdTime")),
        modified_at=parse_drive_timestamp(raw_file.get("modifiedTime")),
        web_url=web_url,
        version=version,
    )


def parse_change_page(payload: object) -> GoogleDriveChangePage:
    if not isinstance(payload, dict) or not isinstance(payload.get("changes"), list):
        raise GoogleApiError("Google Drive returned an invalid change response", kind="malformed")
    changes: list[GoogleDriveChange] = []
    for raw_change in payload["changes"]:
        if not isinstance(raw_change, dict) or not isinstance(raw_change.get("fileId"), str):
            raise GoogleApiError("Google Drive returned an invalid change", kind="malformed")
        raw_file = raw_change.get("file")
        file = (
            parse_document_file(raw_file)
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


def parse_drive_timestamp(value: object) -> datetime | None:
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
