"""Request and response models for the search API."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.services.retrieval.retrieval_results import NormalizedRetrievalResult


class SearchResponse(BaseModel):
    strategy: str
    chunk_id: UUID | None
    document_id: UUID
    document_title: str
    web_url: str | None
    heading: str | None
    content: str | None
    chunk_number: int | None
    score: float | None
    vector_rank: int | None = None
    keyword_rank: int | None = None
    document_type: str | None = None
    google_created_at: datetime | None = None
    google_modified_at: datetime | None = None
    parent_folder_ids: list[str] = []


class ActiveProcessingPlanResponse(BaseModel):
    id: UUID
    name: str


def search_response(result: NormalizedRetrievalResult) -> SearchResponse:
    return SearchResponse(
        strategy=result.strategy,
        chunk_id=result.chunk_id,
        document_id=result.document_id,
        document_title=result.document_title,
        web_url=result.web_url,
        heading=result.heading,
        content=result.content,
        chunk_number=result.chunk_number,
        score=result.score,
        vector_rank=result.vector_rank,
        keyword_rank=result.keyword_rank,
        document_type=result.document_type,
        google_created_at=result.google_created_at,
        google_modified_at=result.google_modified_at,
        parent_folder_ids=list(result.parent_folder_ids),
    )
