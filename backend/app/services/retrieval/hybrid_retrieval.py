import logging
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval.keyword_retrieval import search_by_keyword
from app.services.retrieval.vector_retrieval import search_by_vector

logger = logging.getLogger(__name__)

# Candidates each method hands the reranker; a wider pool lets it find chunks RRF ranked low.
RERANK_POOL_SIZE = 30
# Past this, chat answers with the RRF order instead of waiting on the reranker.
RERANK_TIMEOUT_SECONDS = 2.0
# shortcut: a timed-out score() keeps running in its thread (Python can't stop it). At most
# 8 calls are in flight or queued; past that, chat skips reranking, so a stuck model can't
# pile up work. Upgrade to a model in its own process if timeouts become common.
_rerank_threads = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rerank")
_rerank_slots = threading.BoundedSemaphore(8)


class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """One relevance score per text, in order; higher means more relevant to the query."""


class RetrievalCandidate(Protocol):
    @property
    def chunk_id(self) -> UUID: ...

    @property
    def document_id(self) -> UUID: ...

    @property
    def document_title(self) -> str: ...

    @property
    def heading(self) -> str | None: ...

    @property
    def content(self) -> str: ...

    @property
    def chunk_number(self) -> int: ...

    @property
    def web_url(self) -> str | None: ...


@dataclass
class _FusedCandidate:
    result: RetrievalCandidate
    score: float = 0.0
    rerank_score: float | None = None
    vector_rank: int | None = None
    keyword_rank: int | None = None


@dataclass(frozen=True, slots=True)
class HybridSearchResult:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    heading: str | None
    content: str
    chunk_number: int
    web_url: str | None
    score: float
    vector_rank: int | None
    keyword_rank: int | None
    rerank_score: float | None = None


def _rerank_scores(
    reranker: Reranker, query: str, ranked: Sequence[_FusedCandidate], timeout: float
) -> list[float] | None:
    """The reranker's scores, or None to keep the RRF order; never logs the question."""
    texts = [candidate.result.content for candidate in ranked]
    slots = _rerank_slots  # released into the same semaphore it was taken from
    if not slots.acquire(blocking=False):
        logger.warning("Reranker busy; keeping the RRF order")
        return None
    future = _rerank_threads.submit(reranker.score, query, texts)
    future.add_done_callback(lambda _: slots.release())  # also runs when cancelled
    try:
        scores = future.result(timeout=timeout)
    except TimeoutError:
        future.cancel()  # drops the call if it is still queued; a running one can't be stopped
        logger.warning("Reranker took over %.1fs; keeping the RRF order", timeout)
        return None
    except Exception as error:
        logger.warning("Reranker failed (%s); keeping the RRF order", type(error).__name__)
        return None
    if len(scores) != len(texts):
        logger.warning(
            "Reranker returned %d scores for %d results; keeping the RRF order",
            len(scores),
            len(texts),
        )
        return None
    return scores


def search_hybrid(
    session: Session,
    user_id: UUID,
    query: str,
    processing_plan: ProcessingPlan,
    provider: EmbeddingProvider,
    *,
    top_k: int = 10,
    rrf_k: int = 60,
    reranker: Reranker | None = None,
    pool_size: int = RERANK_POOL_SIZE,
    rerank_timeout: float = RERANK_TIMEOUT_SECONDS,
) -> tuple[HybridSearchResult, ...]:
    """Fuse vector and keyword rankings with deterministic Reciprocal Rank Fusion.

    With a reranker, each method returns `pool_size` candidates, and the reranker's
    scores replace the RRF order before the top `top_k` are kept. If the reranker fails,
    returns the wrong number of scores or takes longer than `rerank_timeout` seconds,
    the RRF order is kept and a warning is logged.
    """
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")

    fetch = max(top_k, pool_size) if reranker else top_k
    vector_results = search_by_vector(
        session, user_id, query, processing_plan, provider, top_k=fetch
    )
    keyword_results = search_by_keyword(session, user_id, query, processing_plan, top_k=fetch)
    candidates: dict[UUID, _FusedCandidate] = {}

    def add_results(results: Sequence[RetrievalCandidate], method: str) -> None:
        for rank, result in enumerate(results, start=1):
            candidate = candidates.setdefault(result.chunk_id, _FusedCandidate(result))
            candidate.score += 1 / (rrf_k + rank)
            if method == "vector":
                candidate.vector_rank = rank
            else:
                candidate.keyword_rank = rank

    add_results(vector_results, "vector")
    add_results(keyword_results, "keyword")

    ranked = sorted(
        candidates.values(),
        key=lambda candidate: (-candidate.score, str(candidate.result.chunk_id)),
    )
    scores = (
        _rerank_scores(reranker, query, ranked, rerank_timeout) if reranker and ranked else None
    )
    if scores is not None:
        for candidate, rerank_score in zip(ranked, scores, strict=True):
            candidate.rerank_score = rerank_score
        # A stable sort, so equal reranker scores keep their RRF order.
        ranked.sort(key=lambda candidate: -(candidate.rerank_score or 0.0))
    ranked = ranked[:top_k]
    logger.info(
        "Hybrid search fused %d vector + %d keyword results into %d%s",
        len(vector_results),
        len(keyword_results),
        len(ranked),
        " (reranked)" if scores is not None else "",
    )
    return tuple(
        HybridSearchResult(
            chunk_id=candidate.result.chunk_id,
            document_id=candidate.result.document_id,
            document_title=candidate.result.document_title,
            heading=candidate.result.heading,
            content=candidate.result.content,
            chunk_number=candidate.result.chunk_number,
            web_url=candidate.result.web_url,
            score=candidate.score,
            vector_rank=candidate.vector_rank,
            keyword_rank=candidate.keyword_rank,
            rerank_score=candidate.rerank_score,
        )
        for candidate in ranked
    )
