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
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval.vector_retrieval import search_by_vector


class Provider:
    model = "test-model"
    dimensions = 2

    def __init__(self, vectors: tuple[tuple[float, ...], ...] = ((0.1, 0.2),)) -> None:
        self.vectors = vectors
        self.queries: list[tuple[str, ...]] = []

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.queries.append(texts)
        return self.vectors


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


class FailingProvider(Provider):
    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        raise TimeoutError("embedding provider unavailable")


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


def test_search_by_vector_embeds_query_and_returns_normalized_results() -> None:
    document = Document(
        id=UUID(int=1),
        user_id=UUID(int=2),
        google_file_id="doc-1",
        title="Research",
        web_url="https://docs.google.com/document/d/doc-1",
    )
    chunk = Chunk(id=UUID(int=3), chunk_number=0, content="relevant text", heading="Intro")
    provider = Provider()
    session = SessionStub([(chunk, document, 0.15)])

    results = search_by_vector(
        cast(Session, session),
        document.user_id,
        "find relevant text",
        config(),
        cast(EmbeddingProvider, provider),
        top_k=5,
    )

    assert provider.queries == [("find relevant text",)]
    assert session.executed is True
    assert results[0].document_title == "Research"
    assert results[0].heading == "Intro"
    assert results[0].score == pytest.approx(0.85)


@pytest.mark.parametrize(
    ("query", "top_k"),
    [("   ", 10), ("question", 0)],
)
def test_search_by_vector_rejects_invalid_input(query: str, top_k: int) -> None:
    with pytest.raises(ValueError):
        search_by_vector(
            cast(Session, SessionStub([])),
            UUID(int=2),
            query,
            config(),
            cast(EmbeddingProvider, Provider()),
            top_k=top_k,
        )


def test_search_by_vector_returns_empty_when_no_chunks_match() -> None:
    session = SessionStub([])

    results = search_by_vector(
        cast(Session, session),
        UUID(int=2),
        "unknown",
        config(),
        cast(EmbeddingProvider, Provider()),
    )

    assert results == ()


def test_search_by_vector_propagates_provider_failure_without_database_work() -> None:
    session = SessionStub([])

    with pytest.raises(TimeoutError, match="embedding provider unavailable"):
        search_by_vector(
            cast(Session, session),
            UUID(int=2),
            "question",
            config(),
            cast(EmbeddingProvider, FailingProvider()),
        )

    assert session.executed is False
    assert session.rollbacks == 0


def test_search_by_vector_rolls_back_on_database_failure() -> None:
    session = FailingSession([])

    with pytest.raises(SQLAlchemyError, match="database unavailable"):
        search_by_vector(
            cast(Session, session),
            UUID(int=2),
            "question",
            config(),
            cast(EmbeddingProvider, Provider()),
        )

    assert session.rollbacks == 1
