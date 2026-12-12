"""Fakes and builders shared by the synchronization tests."""

from datetime import datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy.sql import ClauseElement

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.integrations.google.interfaces import GoogleDriveFile


class FakeSession:
    def __init__(self, scalar_values: list[object]) -> None:
        self.scalar_values = scalar_values
        self.commits = 0
        self.rollbacks = 0
        self.added: list[object] = []
        self.executed: list[str] = []
        self.parameters: list[dict[str, object]] = []
        self.rows_deleted = 0

    def execute(self, statement: ClauseElement) -> SimpleNamespace:
        self.executed.append(str(statement))
        self.parameters.append(statement.compile().params)
        return SimpleNamespace(rowcount=self.rows_deleted)

    def scalar(self, _statement: object) -> object:
        return self.scalar_values.pop(0)

    def add(self, value: object) -> None:
        self.added.append(value)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class FakeProvider:
    model = "test-model"
    dimensions = 2


def connection() -> GoogleConnection:
    return GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="account",
        email="user@example.com",
        scopes=[],
    )


def drive_file(document_id: str, modified_at: datetime | None = None) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=document_id,
        name=document_id,
        mime_type="application/vnd.google-apps.document",
        parents=("folder",),
        created_at=None,
        modified_at=modified_at,
        web_url=f"https://docs.google.com/document/d/{document_id}/edit",
    )


def outside_file(document_id: str) -> GoogleDriveFile:
    """A Doc in a folder that is not selected."""
    return GoogleDriveFile(
        id=document_id,
        name=document_id,
        mime_type="application/vnd.google-apps.document",
        parents=("elsewhere",),
        created_at=None,
        modified_at=None,
        web_url=None,
    )


def processing_plan() -> ProcessingPlan:
    return ProcessingPlan(
        id=UUID(int=10),
        name="fixed-500-50",
        chunking_method=ChunkingMethod(
            id=UUID(int=11),
            name="fixed-500-50",
            method="fixed_tokens",
            chunk_size=500,
            chunk_overlap=50,
        ),
        embedding_method=EmbeddingMethod(
            id=UUID(int=12), name="test-model", model="test-model", dimensions=2
        ),
    )


def new_run(user_id: UUID) -> SyncRun:
    """A pending run with every counter at zero."""
    return SyncRun(
        id=uuid4(),
        user_id=user_id,
        status="pending",
        sync_type="initial",
        documents_discovered=0,
        documents_ingested=0,
        documents_indexed=0,
        documents_skipped=0,
        documents_deleted=0,
        documents_failed=0,
    )


def pick(file_id: str) -> SimpleNamespace:
    return SimpleNamespace(google_file_id=file_id)
