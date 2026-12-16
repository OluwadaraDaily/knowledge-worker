"""Request and response models for the chat API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.api.schemas.search import SearchResponse
from app.services.retrieval.query_routing import QueryStrategy


class ChatFilters(BaseModel):
    title: str | None = Field(default=None, max_length=1024)
    document_type: str | None = Field(default=None, max_length=100)
    folder_id: str | None = Field(default=None, min_length=1, max_length=255)
    modified_after: datetime | None = None
    modified_before: datetime | None = None
    sort_by: Literal["created_at", "modified_at", "title"] = "modified_at"
    descending: bool = True


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    processing_plan_id: UUID
    top_k: int = Field(default=10, ge=1, le=100)
    filters: ChatFilters | None = None
    # The saved chat to add this question to; a new chat starts when it's missing.
    conversation_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("question must not be empty")
        return normalized


class ChatSource(BaseModel):
    source_id: UUID
    document_id: UUID
    document_title: str
    section: str | None
    web_url: str | None


class ChatCitation(BaseModel):
    claim: str
    source_ids: list[UUID]
    sources: list[ChatSource]


class SavedAnswer(BaseModel):
    """An answer as a saved chat keeps it."""

    status: Literal["answered", "insufficient_evidence"]
    answer: str
    strategy: QueryStrategy
    citations: list[ChatCitation]
    sources: list[ChatSource]


class ChatResponse(SavedAnswer):
    conversation_id: UUID
    # What was searched when a follow-up was rewritten with the chat's context.
    standalone_question: str | None = None
    retrieval: list[SearchResponse]
