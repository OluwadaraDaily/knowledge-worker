from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class GoogleDriveFolder:
    """Normalized folder metadata returned by Google Drive."""

    id: str
    name: str
    parents: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GoogleDriveFolderPage:
    """One page of normalized Google Drive folders."""

    folders: tuple[GoogleDriveFolder, ...]
    next_page_token: str | None


@dataclass(frozen=True, slots=True)
class GoogleDriveFile:
    """Normalized Google Drive file metadata."""

    id: str
    name: str
    mime_type: str
    parents: tuple[str, ...]
    created_at: datetime | None
    modified_at: datetime | None
    web_url: str | None
    version: str | None = None


@dataclass(frozen=True, slots=True)
class GoogleDriveFilePage:
    """One page of normalized Google Drive file metadata."""

    files: tuple[GoogleDriveFile, ...]
    next_page_token: str | None
    # Owned files on the page that are not Docs (Word files, PDFs...); sync skips them.
    other_files: int = 0


@dataclass(frozen=True, slots=True)
class GoogleDriveChange:
    """One entry of the Drive change feed.

    `file` is None when the file was removed, trashed, or is not an owned Doc.
    """

    file_id: str
    file: GoogleDriveFile | None
    # A folder was created, moved, renamed or binned: cached folder lists are out of date.
    is_folder: bool = False


@dataclass(frozen=True, slots=True)
class GoogleDriveChangePage:
    changes: tuple[GoogleDriveChange, ...]
    next_page_token: str | None
    new_start_page_token: str | None


class GoogleDriveVerifier(Protocol):
    """Application-facing access-verification operation."""

    def verify_access(self, access_token: str) -> None:
        """Make one authenticated request to Google Drive."""


class GoogleDriveFolderLister(Protocol):
    """Application-facing folder-listing operation."""

    def list_folders(
        self,
        access_token: str,
        *,
        page_token: str | None = None,
        page_size: int = 1000,
    ) -> GoogleDriveFolderPage:
        """Return one page of owned, non-trashed folders."""


class GoogleDriveFileLister(Protocol):
    """Application-facing Google Docs metadata contract."""

    def list_documents(
        self,
        access_token: str,
        folder_ids: Sequence[str],
        *,
        page_token: str | None = None,
        page_size: int = 1000,
    ) -> GoogleDriveFilePage:
        """Return one page of owned Docs directly inside the folders, and a count of other files."""


class GoogleDriveChangeTokenReader(Protocol):
    """Application-facing contract for Drive's change-feed bookmark."""

    def get_start_page_token(self, access_token: str) -> str:
        """Return the token marking "now" in the user's Drive change feed."""

    def list_changes(self, access_token: str, page_token: str) -> GoogleDriveChangePage:
        """Return one page of changes made after `page_token`."""


class GoogleDriveGateway(
    GoogleDriveVerifier,
    GoogleDriveChangeTokenReader,
    GoogleDriveFolderLister,
    GoogleDriveFileLister,
    Protocol,
):
    """Combined Google Drive client contract."""


@dataclass(frozen=True, slots=True)
class GoogleDocsDocument:
    """Validated raw Google Docs API structure for later normalization."""

    document_id: str
    title: str
    body_content: tuple[dict[str, object], ...]
    # Keyed by list ID, matching the Docs API `lists` map.
    lists: dict[str, dict[str, object]] = field(default_factory=dict)


class GoogleDocsDocumentFetcher(Protocol):
    """Application-facing Google Docs content contract."""

    def get_document(self, access_token: str, document_id: str) -> GoogleDocsDocument:
        """Fetch one Google Doc's structural content."""
