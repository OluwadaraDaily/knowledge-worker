from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.retrieval.keyword_retrieval import search_by_keyword


class Result:
    def __init__(self, rows: list[tuple[Chunk, Document, float]]) -> None:
        self.rows = rows

    def all(self) -> list[tuple[Chunk, Document, float]]:
        return self.rows


class SessionStub:
    def __init__(self, rows: list[tuple[Chunk, Document, float]]) -> None:
        self.rows = rows
        self.executed = False
        self.rollbacks = 0

    def execute(self, _statement: object) -> Result:
        self.executed = True
        return Result(self.rows)

    def rollback(self) -> None:
        self.rollbacks += 1


class FailingSession(SessionStub):
    def execute(self, _statement: object) -> Result:
        raise SQLAlchemyError("database unavailable")


def config() -> ProcessingPlan:
    return ProcessingPlan(
        id=UUID(int=4),
        name="test",
        chunking_method=ChunkingMethod(
            id=UUID(int=5), name="fixed", method="fixed_tokens", chunk_size=500, chunk_overlap=50
        ),
        embedding_method=EmbeddingMethod(
            id=UUID(int=6), name="test-model", model="test-model", dimensions=2
        ),
    )


def test_search_by_keyword_returns_ranked_normalized_results() -> None:
    document = Document(
        id=UUID(int=1),
        user_id=UUID(int=2),
        google_file_id="doc-1",
        title="Research",
        web_url="https://docs.google.com/document/d/doc-1",
    )
    chunk = Chunk(id=UUID(int=3), chunk_number=0, content="exact identifier", heading="Methods")
    session = SessionStub([(chunk, document, 0.75)])

    results = search_by_keyword(
        cast(Session, session), document.user_id, "exact identifier", config(), top_k=3
    )

    assert session.executed is True
    assert results[0].document_title == "Research"
    assert results[0].heading == "Methods"
    assert results[0].score == pytest.approx(0.75)


def test_search_by_keyword_returns_empty_for_no_matches() -> None:
    results = search_by_keyword(cast(Session, SessionStub([])), UUID(int=2), "missing", config())

    assert results == ()


@pytest.mark.parametrize("query", ["", "   "])
def test_search_by_keyword_rejects_empty_queries(query: str) -> None:
    with pytest.raises(ValueError, match="query"):
        search_by_keyword(cast(Session, SessionStub([])), UUID(int=2), query, config())


def test_search_by_keyword_rolls_back_on_database_failure() -> None:
    session = FailingSession([])

    with pytest.raises(SQLAlchemyError, match="database unavailable"):
        search_by_keyword(cast(Session, session), UUID(int=2), "question", config())

    assert session.rollbacks == 1
