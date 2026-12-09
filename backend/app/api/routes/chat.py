import logging
import time
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.api.dependencies.generation import get_llm_provider
from app.api.dependencies.google import require_google_connection
from app.api.routes.search import SearchResponse, _response
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.integrations.openai.client import OpenAIError
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.generation import GroundedAnswerService, GroundedContext, LLMProvider
from app.services.retrieval.hybrid_retrieval import search_hybrid
from app.services.retrieval.metadata_retrieval import search_by_metadata
from app.services.retrieval.query_routing import QueryStrategy, route_query
from app.services.retrieval.retrieval_results import NormalizedRetrievalResult, normalize_result

logger = logging.getLogger(__name__)
OUT_OF_CREDIT_DETAIL = (
    "The OpenAI account has no remaining credit. Add credit or raise the spending limit, "
    "then try again."
)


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


class ChatResponse(BaseModel):
    status: Literal["answered", "insufficient_evidence"]
    answer: str
    strategy: QueryStrategy
    citations: list[ChatCitation]
    sources: list[ChatSource]
    retrieval: list[SearchResponse]


chat_router = APIRouter(prefix="/chat")


def _source(result: NormalizedRetrievalResult) -> GroundedContext:
    source_id = result.chunk_id or result.document_id
    content = result.content
    if not content or not content.strip():
        metadata = [f"Title: {result.document_title}"]
        if result.document_type:
            metadata.append(f"Document type: {result.document_type}")
        if result.google_created_at:
            metadata.append(f"Created at: {result.google_created_at.isoformat()}")
        if result.google_modified_at:
            metadata.append(f"Modified at: {result.google_modified_at.isoformat()}")
        content = "\n".join(metadata)
    return GroundedContext(
        source_id=source_id,
        document_id=result.document_id,
        document_title=result.document_title,
        section=result.heading,
        content=content,
        web_url=result.web_url,
    )


def _chat_source(source: object) -> ChatSource:
    return ChatSource(
        source_id=source.source_id,  # type: ignore[attr-defined]
        document_id=source.document_id,  # type: ignore[attr-defined]
        document_title=source.document_title,  # type: ignore[attr-defined]
        section=source.section,  # type: ignore[attr-defined]
        web_url=source.web_url,  # type: ignore[attr-defined]
    )


def _retrieve(
    session: Session,
    connection: GoogleConnection,
    request: ChatRequest,
    processing_plan: ProcessingPlan,
    embedding_provider: EmbeddingProvider | None,
) -> tuple[QueryStrategy, tuple[NormalizedRetrievalResult, ...]]:
    route = route_query(request.question)
    filters = request.filters or ChatFilters()

    if route.strategy == "metadata":
        results = search_by_metadata(
            session,
            connection.user_id,
            title=filters.title,
            document_type=filters.document_type,
            folder_id=filters.folder_id,
            modified_after=filters.modified_after,
            modified_before=filters.modified_before,
            sort_by=route.sort_by or filters.sort_by,
            descending=filters.descending,
            limit=request.top_k,
        )
        return route.strategy, tuple(normalize_result(result, "metadata") for result in results)

    if embedding_provider is None:
        raise HTTPException(status_code=503, detail="Embedding provider is not configured")
    if request.filters is not None and request.filters.model_dump(exclude_defaults=True):
        raise ValueError("filters are only supported for metadata questions")
    hybrid_results = search_hybrid(
        session,
        connection.user_id,
        request.question,
        processing_plan,
        embedding_provider,
        top_k=request.top_k,
    )
    return route.strategy, tuple(normalize_result(result, "hybrid") for result in hybrid_results)


@chat_router.post(
    "", response_model=ChatResponse, summary="Answer a question from indexed documents"
)
def chat(
    request: ChatRequest,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    embedding_provider: Annotated[
        EmbeddingProvider | None, Depends(get_optional_embedding_provider)
    ],
) -> ChatResponse:
    try:
        processing_plan = session.scalar(
            select(ProcessingPlan).where(ProcessingPlan.id == request.processing_plan_id)
        )
        if processing_plan is None:
            raise HTTPException(status_code=404, detail="Processing plan was not found")
        started = time.perf_counter()
        strategy, retrieval = _retrieve(
            session, connection, request, processing_plan, embedding_provider
        )
        logger.info(
            "Retrieved %d results with %s search in %.0fms",
            len(retrieval),
            strategy,
            (time.perf_counter() - started) * 1000,
        )
        contexts = tuple(_source(result) for result in retrieval)
        started = time.perf_counter()
        answer = GroundedAnswerService(llm_provider).answer(request.question, contexts)
        logger.info(
            "Answer status=%s with %d citations from %d sources in %.0fms",
            answer.status,
            len(answer.citations),
            len(answer.sources),
            (time.perf_counter() - started) * 1000,
        )
    except HTTPException:
        raise
    except ValueError as error:
        logger.warning("Chat request rejected: %s", error)
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logger.exception("Chat retrieval failed in the database")
        raise HTTPException(
            status_code=503, detail="Chat retrieval is temporarily unavailable"
        ) from error
    except OpenAIError as error:
        if error.kind == "quota":
            logger.error("Chat request failed: the OpenAI account has no remaining credit")
            raise HTTPException(status_code=503, detail=OUT_OF_CREDIT_DETAIL) from error
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=503, detail="Chat service is temporarily unavailable"
        ) from error
    except Exception as error:
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=503, detail="Chat service is temporarily unavailable"
        ) from error

    return ChatResponse(
        status=answer.status,
        answer=answer.answer,
        strategy=strategy,
        citations=[
            ChatCitation(
                claim=citation.claim,
                source_ids=list(citation.source_ids),
                sources=[_chat_source(source) for source in citation.sources],
            )
            for citation in answer.citations
        ],
        sources=[_chat_source(source) for source in answer.sources],
        retrieval=[_response(result) for result in retrieval],
    )
