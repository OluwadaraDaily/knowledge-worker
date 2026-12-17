import logging
import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval import hybrid_retrieval
from app.services.retrieval.hybrid_retrieval import Reranker, search_hybrid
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


class ContentReranker:
    """Scores each text by a fixed table, so the test sets the reranker's order."""

    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.calls: list[tuple[str, list[str]]] = []

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        self.calls.append((query, list(texts)))
        return [self.scores[text] for text in texts]


def _stub_searches(monkeypatch: pytest.MonkeyPatch, fetched: list[int]) -> None:
    def vectors(*_args: object, top_k: int, **_kwargs: object) -> tuple[VectorSearchResult, ...]:
        fetched.append(top_k)
        return tuple(replace(vector_result(i), content=f"chunk {i}") for i in (1, 2))

    def keywords(*_args: object, top_k: int, **_kwargs: object) -> tuple[KeywordSearchResult, ...]:
        fetched.append(top_k)
        return tuple(replace(keyword_result(i), content=f"chunk {i}") for i in (2, 3))

    monkeypatch.setattr("app.services.retrieval.hybrid_retrieval.search_by_vector", vectors)
    monkeypatch.setattr("app.services.retrieval.hybrid_retrieval.search_by_keyword", keywords)


def test_reranker_reorders_a_wider_pool_and_keeps_top_k(monkeypatch: pytest.MonkeyPatch) -> None:
    fetched: list[int] = []
    _stub_searches(monkeypatch, fetched)
    # RRF puts chunk 2 first (both methods found it); the reranker prefers chunk 3.
    reranker = ContentReranker({"chunk 1": -2.0, "chunk 2": 0.5, "chunk 3": 4.0})

    results = search_hybrid(
        cast(Session, SessionStub()),
        UUID(int=20),
        "query",
        config(),
        cast(EmbeddingProvider, Provider()),
        top_k=2,
        reranker=reranker,
        pool_size=30,
    )

    assert fetched == [30, 30]
    # Every fused candidate is scored, in RRF order, against the question.
    assert reranker.calls == [("query", ["chunk 2", "chunk 1", "chunk 3"])]
    assert [(r.chunk_id.int, r.rerank_score) for r in results] == [(3, 4.0), (2, 0.5)]
    # RRF details stay on the result, so evals can compare the two orders.
    assert results[0].keyword_rank == 2
    assert results[0].vector_rank is None


def test_without_a_reranker_hybrid_fetches_only_top_k(monkeypatch: pytest.MonkeyPatch) -> None:
    fetched: list[int] = []
    _stub_searches(monkeypatch, fetched)

    results = search_hybrid(
        cast(Session, SessionStub()),
        UUID(int=20),
        "query",
        config(),
        cast(EmbeddingProvider, Provider()),
        top_k=2,
    )

    assert fetched == [2, 2]
    assert [r.chunk_id.int for r in results] == [2, 1]
    assert all(r.rerank_score is None for r in results)


class BrokenReranker:
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        raise RuntimeError("onnx session crashed")


class ShortReranker:
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return [1.0]


class SlowReranker:
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        time.sleep(0.5)
        return [float(i) for i in range(len(texts))]


@pytest.mark.parametrize(
    ("reranker", "warning"),
    [
        (BrokenReranker(), "Reranker failed (RuntimeError); keeping the RRF order"),
        (ShortReranker(), "Reranker returned 1 scores for 3 results; keeping the RRF order"),
        (SlowReranker(), "Reranker took over 0.1s; keeping the RRF order"),
    ],
    ids=["raises", "wrong-count", "too-slow"],
)
def test_a_failing_reranker_keeps_the_rrf_order(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    reranker: Reranker,
    warning: str,
) -> None:
    _stub_searches(monkeypatch, [])
    started = time.perf_counter()

    with caplog.at_level(logging.WARNING):
        results = search_hybrid(
            cast(Session, SessionStub()),
            UUID(int=20),
            "secret question",
            config(),
            cast(EmbeddingProvider, Provider()),
            top_k=2,
            reranker=reranker,
            rerank_timeout=0.1,
        )

    assert time.perf_counter() - started < 0.4  # didn't wait for the slow reranker
    assert [(r.chunk_id.int, r.rerank_score) for r in results] == [(2, None), (1, None)]
    assert [record.getMessage() for record in caplog.records] == [warning]
    assert "secret question" not in caplog.text


def test_a_busy_reranker_is_skipped_and_its_slots_come_back(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _stub_searches(monkeypatch, [])
    release = threading.Event()

    class StuckReranker:
        calls = 0

        def score(self, query: str, texts: Sequence[str]) -> list[float]:
            StuckReranker.calls += 1
            release.wait(5)
            return [0.0] * len(texts)

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(hybrid_retrieval, "_rerank_slots", slots)

    def search() -> tuple[int, ...]:
        results = search_hybrid(
            cast(Session, SessionStub()),
            UUID(int=20),
            "query",
            config(),
            cast(EmbeddingProvider, Provider()),
            top_k=2,
            reranker=StuckReranker(),
            rerank_timeout=0.05,
        )
        return tuple(r.chunk_id.int for r in results)

    with caplog.at_level(logging.WARNING):
        assert search() == (2, 1)  # times out; its call still holds the only slot
        assert search() == (2, 1)  # skipped without queueing more work

    assert StuckReranker.calls == 1
    assert [r.getMessage() for r in caplog.records][-1] == "Reranker busy; keeping the RRF order"
    release.set()  # the stuck call finishes and hands its slot back
    assert slots.acquire(timeout=1)
