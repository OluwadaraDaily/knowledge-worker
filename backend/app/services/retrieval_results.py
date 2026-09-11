from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

RetrievalStrategy = Literal["vector", "keyword", "hybrid", "metadata"]


@dataclass(frozen=True, slots=True)
class NormalizedRetrievalResult:
    """Common result shape shared by every retrieval strategy."""

    strategy: RetrievalStrategy
    document_id: UUID
    document_title: str
    web_url: str | None
    chunk_id: UUID | None = None
    heading: str | None = None
    content: str | None = None
    chunk_number: int | None = None
    score: float | None = None
    vector_rank: int | None = None
    keyword_rank: int | None = None
    document_type: str | None = None
    google_created_at: datetime | None = None
    google_modified_at: datetime | None = None
    parent_folder_ids: tuple[str, ...] = ()


def normalize_result(result: object, strategy: RetrievalStrategy) -> NormalizedRetrievalResult:
    """Adapt a strategy-specific result to the shared retrieval contract."""
    document_title = getattr(result, "document_title", None)
    if document_title is None:
        document_title = result.title  # type: ignore[attr-defined]
    return NormalizedRetrievalResult(
        strategy=strategy,
        document_id=result.document_id,  # type: ignore[attr-defined]
        document_title=document_title,
        web_url=result.web_url,  # type: ignore[attr-defined]
        chunk_id=getattr(result, "chunk_id", None),
        heading=getattr(result, "heading", None),
        content=getattr(result, "content", None),
        chunk_number=getattr(result, "chunk_number", None),
        score=getattr(result, "score", None),
        vector_rank=getattr(result, "vector_rank", None),
        keyword_rank=getattr(result, "keyword_rank", None),
        document_type=getattr(result, "document_type", None),
        google_created_at=getattr(result, "google_created_at", None),
        google_modified_at=getattr(result, "google_modified_at", None),
        parent_folder_ids=tuple(getattr(result, "parent_folder_ids", ())),
    )
