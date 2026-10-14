from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval.hybrid_retrieval import search_hybrid
from app.services.retrieval.keyword_retrieval import KeywordSearchResult
from app.services.retrieval.vector_retrieval import VectorSearchResult


class SessionStub:
    pass


class Provider:
    model = "test-model"
    dimensions = 2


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


def vector_result(chunk_id: int) -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=UUID(int=chunk_id),
        document_id=UUID(int=10),
        document_title="Research",
        heading="Intro",
        content="matching content",
        chunk_number=0,
        web_url="https://docs.google.com/document/d/doc-1",
        score=0.9,
    )


def keyword_result(chunk_id: int) -> KeywordSearchResult:
    return KeywordSearchResult(
        chunk_id=UUID(int=chunk_id),
        document_id=UUID(int=10),
        document_title="Research",
        heading="Intro",
        content="matching content",
        chunk_number=0,
        web_url="https://docs.google.com/document/d/doc-1",
        score=0.8,
    )


def test_search_hybrid_fuses_and_deduplicates_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.retrieval.hybrid_retrieval.search_by_vector",
        lambda *args, **kwargs: (vector_result(1), vector_result(2)),
    )
    monkeypatch.setattr(
        "app.services.retrieval.hybrid_retrieval.search_by_keyword",
        lambda *args, **kwargs: (keyword_result(2), keyword_result(3)),
    )

    results = search_hybrid(
        cast(Session, SessionStub()),
        UUID(int=20),
        "query",
        config(),
        cast(EmbeddingProvider, Provider()),
        top_k=3,
        rrf_k=1,
    )

    assert [result.chunk_id.int for result in results] == [2, 1, 3]
    assert results[0].vector_rank == 2
    assert results[0].keyword_rank == 1
    assert results[1].vector_rank == 1
    assert results[1].keyword_rank is None
    assert results[0].score == pytest.approx(1 / 3 + 1 / 2)


def test_search_hybrid_rejects_nonpositive_rrf_constant() -> None:
    with pytest.raises(ValueError, match="rrf_k"):
        search_hybrid(
            cast(Session, SessionStub()),
            UUID(int=20),
            "query",
            config(),
            cast(EmbeddingProvider, Provider()),
            rrf_k=0,
        )
