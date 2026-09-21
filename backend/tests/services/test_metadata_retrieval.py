from datetime import UTC, datetime
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.document import Document
from app.services.retrieval.metadata_retrieval import search_by_metadata


class ScalarResult:
    def __init__(self, documents: list[Document]) -> None:
        self.documents = documents

    def all(self) -> list[Document]:
        return self.documents


class SessionStub:
    def __init__(self, documents: list[Document]) -> None:
        self.documents = documents
        self.executed = False
        self.rollbacks = 0

    def scalars(self, _statement: object) -> ScalarResult:
        self.executed = True
        return ScalarResult(self.documents)

    def rollback(self) -> None:
        self.rollbacks += 1


class FailingSession(SessionStub):
    def scalars(self, _statement: object) -> ScalarResult:
        raise SQLAlchemyError("database unavailable")


def document() -> Document:
    return Document(
        id=UUID(int=1),
        user_id=UUID(int=2),
        google_file_id="doc-1",
        title="Latest Research",
        mime_type="application/vnd.google-apps.document",
        document_type="article",
        web_url="https://docs.google.com/document/d/doc-1",
        google_created_at=datetime(2026, 1, 1, tzinfo=UTC),
        google_modified_at=datetime(2026, 9, 1, tzinfo=UTC),
        parent_folder_ids=["folder-1"],
    )


def test_search_by_metadata_returns_document_metadata() -> None:
    result = search_by_metadata(
        cast(Session, SessionStub([document()])),
        UUID(int=2),
        title="research",
        document_type="article",
        folder_id="folder-1",
        limit=5,
    )

    assert result[0].title == "Latest Research"
    assert result[0].document_type == "article"
    assert result[0].parent_folder_ids == ("folder-1",)


def test_search_by_metadata_returns_empty_for_no_matches() -> None:
    assert search_by_metadata(cast(Session, SessionStub([])), UUID(int=2)) == ()


@pytest.mark.parametrize(
    ("sort_by", "modified_after", "modified_before"),
    [
        ("unknown", None, None),
        ("modified_at", datetime(2026, 9, 2, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
    ],
)
def test_search_by_metadata_rejects_invalid_filters(
    sort_by: str, modified_after: datetime | None, modified_before: datetime | None
) -> None:
    with pytest.raises(ValueError):
        search_by_metadata(
            cast(Session, SessionStub([])),
            UUID(int=2),
            sort_by=sort_by,
            modified_after=modified_after,
            modified_before=modified_before,
        )


def test_search_by_metadata_rolls_back_on_database_failure() -> None:
    session = FailingSession([])

    with pytest.raises(SQLAlchemyError, match="database unavailable"):
        search_by_metadata(cast(Session, session), UUID(int=2))

    assert session.rollbacks == 1
