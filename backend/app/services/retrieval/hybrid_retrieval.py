import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval.keyword_retrieval import search_by_keyword
from app.services.retrieval.vector_retrieval import search_by_vector

logger = logging.getLogger(__name__)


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


def search_hybrid(
    session: Session,
    user_id: UUID,
    query: str,
    processing_plan: ProcessingPlan,
    provider: EmbeddingProvider,
    *,
    top_k: int = 10,
    rrf_k: int = 60,
) -> tuple[HybridSearchResult, ...]:
    """Fuse vector and keyword rankings with deterministic Reciprocal Rank Fusion."""
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")

    vector_results = search_by_vector(
        session, user_id, query, processing_plan, provider, top_k=top_k
    )
    keyword_results = search_by_keyword(session, user_id, query, processing_plan, top_k=top_k)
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
    )[:top_k]
    logger.info(
        "Hybrid search fused %d vector + %d keyword results into %d",
        len(vector_results),
        len(keyword_results),
        len(ranked),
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
        )
        for candidate in ranked
    )
