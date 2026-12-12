"""Fakes shared by the Google Drive service tests."""

from app.integrations.google.interfaces import (
    GoogleDriveFile,
    GoogleDriveFolder,
    GoogleDriveFolderPage,
)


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


def doc(file_id: str) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=file_id,
        name=file_id,
        mime_type="application/vnd.google-apps.document",
        parents=(),
        created_at=None,
        modified_at=None,
        web_url=None,
    )
