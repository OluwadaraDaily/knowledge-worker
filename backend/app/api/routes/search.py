from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import require_google_connection
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval.hybrid_retrieval import search_hybrid
from app.services.retrieval.keyword_retrieval import search_by_keyword
from app.services.retrieval.metadata_retrieval import search_by_metadata
from app.services.retrieval.retrieval_results import NormalizedRetrievalResult, normalize_result
from app.services.retrieval.vector_retrieval import search_by_vector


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


search_router = APIRouter(prefix="/search")


class ActiveProcessingPlanResponse(BaseModel):
    id: UUID
    name: str


@search_router.get(
    "/processing-plans/active",
    response_model=ActiveProcessingPlanResponse,
    summary="Return the active processing plan",
)
def active_processing_plan(
    session: Annotated[Session, Depends(get_session)],
    _connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> ActiveProcessingPlanResponse:
    processing_plan = session.scalar(
        select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True))
    )
    if processing_plan is None:
        raise HTTPException(status_code=404, detail="No active processing plan is available")
    return ActiveProcessingPlanResponse(id=processing_plan.id, name=processing_plan.name)


def _response(result: NormalizedRetrievalResult) -> SearchResponse:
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


@search_router.get(
    "/vector",
    response_model=list[SearchResponse],
    summary="Search indexed documents by vector similarity",
)
def vector_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    processing_plan_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[SearchResponse]:
    processing_plan = session.scalar(
        select(ProcessingPlan).where(ProcessingPlan.id == processing_plan_id)
    )
    if processing_plan is None:
        raise HTTPException(status_code=404, detail="Processing plan was not found")
    try:
        results = search_by_vector(
            session,
            connection.user_id,
            query,
            processing_plan,
            provider,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Vector search is temporarily unavailable"
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=503, detail="Vector search is temporarily unavailable"
        ) from error
    return [_response(normalize_result(result, "vector")) for result in results]


@search_router.get(
    "/keyword",
    response_model=list[SearchResponse],
    summary="Search indexed documents by keyword",
)
def keyword_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    processing_plan_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[SearchResponse]:
    processing_plan = session.scalar(
        select(ProcessingPlan).where(ProcessingPlan.id == processing_plan_id)
    )
    if processing_plan is None:
        raise HTTPException(status_code=404, detail="Processing plan was not found")
    try:
        results = search_by_keyword(
            session,
            connection.user_id,
            query,
            processing_plan,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Keyword search is temporarily unavailable"
        ) from error
    return [_response(normalize_result(result, "keyword")) for result in results]


@search_router.get(
    "/hybrid",
    response_model=list[SearchResponse],
    summary="Search indexed documents with hybrid retrieval",
)
def hybrid_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    processing_plan_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[SearchResponse]:
    processing_plan = session.scalar(
        select(ProcessingPlan).where(ProcessingPlan.id == processing_plan_id)
    )
    if processing_plan is None:
        raise HTTPException(status_code=404, detail="Processing plan was not found")
    try:
        results = search_hybrid(
            session,
            connection.user_id,
            query,
            processing_plan,
            provider,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Hybrid search is temporarily unavailable"
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=503, detail="Hybrid search is temporarily unavailable"
        ) from error
    return [_response(normalize_result(result, "hybrid")) for result in results]


@search_router.get(
    "/metadata",
    response_model=list[SearchResponse],
    summary="Search indexed documents by metadata",
)
def metadata_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    title: str | None = Query(default=None, max_length=1024),
    document_type: str | None = Query(default=None, max_length=100),
    folder_id: str | None = Query(default=None, min_length=1, max_length=255),
    modified_after: datetime | None = None,
    modified_before: datetime | None = None,
    sort_by: str = Query(default="modified_at"),
    descending: bool = True,
    limit: int = Query(default=10, ge=1, le=100),
) -> list[SearchResponse]:
    try:
        results = search_by_metadata(
            session,
            connection.user_id,
            title=title,
            document_type=document_type,
            folder_id=folder_id,
            modified_after=modified_after,
            modified_before=modified_before,
            sort_by=sort_by,
            descending=descending,
            limit=limit,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Metadata search is temporarily unavailable"
        ) from error
    return [_response(normalize_result(result, "metadata")) for result in results]
