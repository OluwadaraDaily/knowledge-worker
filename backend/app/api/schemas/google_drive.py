"""Request and response models for the google drive API."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class GoogleFolderTreeResponse(BaseModel):
    id: str
    name: str
    children: list["GoogleFolderTreeResponse"] = Field(default_factory=list)


class SelectedFolderRequest(BaseModel):
    id: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=1024)


class SelectedFoldersRequest(BaseModel):
    folders: list[SelectedFolderRequest] = Field(default_factory=list, max_length=1000)


class SelectedFolderResponse(BaseModel):
    id: str
    name: str


class OwnedDocumentResponse(BaseModel):
    id: str
    name: str
    modified_at: datetime | None
    # Folder names from the top of My Drive down to the Doc's folder.
    path: list[str]
    # Selections that cover the Doc, nearest first: its folders, or My Drive for a Doc
    # directly in it (selecting My Drive never covers Docs inside folders).
    folder_ids: list[str]
    # Directly in My Drive, outside any folder: covered when My Drive is selected.
    in_my_drive: bool


class PickedDocumentRequest(BaseModel):
    # Drive ids are letters, digits, "-" and "_"; the id ends up in a Drive URL path.
    id: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=1024)


class PickedDocumentsRequest(BaseModel):
    documents: list[PickedDocumentRequest] = Field(default_factory=list, max_length=1000)


class SyncFailureResponse(BaseModel):
    google_file_id: str
    title: str
    web_url: str | None
    stage: str
    reason: str


class SyncRunResponse(BaseModel):
    id: UUID
    status: str
    sync_type: str
    documents_discovered: int
    documents_ingested: int
    documents_indexed: int
    documents_skipped: int
    documents_deleted: int
    documents_failed: int
    files_unsupported: int
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    failures: list[SyncFailureResponse] = Field(default_factory=list)
