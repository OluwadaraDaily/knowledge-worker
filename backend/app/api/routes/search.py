from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import require_google_connection
from app.api.dependencies.viewer import Viewer, require_viewer
from app.api.schemas.search import (
    ActiveProcessingPlanResponse,
    SearchResponse,
    search_response,
)
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.services.demo.seeding import demo_plan_spec
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_specs import find_plan
from app.services.document_processing.processing_plans import (
    ProcessingPlanError,
    get_active_processing_plan,
)
from app.services.retrieval.hybrid_retrieval import search_hybrid
from app.services.retrieval.keyword_retrieval import search_by_keyword
from app.services.retrieval.metadata_retrieval import search_by_metadata
from app.services.retrieval.retrieval_results import normalize_result
from app.services.retrieval.vector_retrieval import search_by_vector

search_router = APIRouter(prefix="/search")


def _processing_plan(session: Session, processing_plan_id: UUID) -> ProcessingPlan:
    processing_plan = session.scalar(
        select(ProcessingPlan).where(ProcessingPlan.id == processing_plan_id)
    )
    if processing_plan is None:
        raise HTTPException(status_code=404, detail="Processing plan was not found")
    return processing_plan


@contextmanager
def _search_errors(name: str, *, unavailable: type[Exception] = Exception) -> Iterator[None]:
    """Turn bad input into 422 and backend failures into a 503 that hides their details."""
    try:
        yield
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except unavailable as error:
        raise HTTPException(
            status_code=503, detail=f"{name} search is temporarily unavailable"
        ) from error


@search_router.get(
    "/processing-plans/active",
    response_model=ActiveProcessingPlanResponse,
    summary="Return the active processing plan",
)
def active_processing_plan(
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_viewer)],
) -> ActiveProcessingPlanResponse:
    if viewer.demo:
        # The demo docs are indexed only under the plan `make seed-demo` uses.
        processing_plan = find_plan(session, demo_plan_spec(get_settings()))
        if processing_plan is None:
            raise HTTPException(status_code=404, detail="The demo documents are not indexed")
        return ActiveProcessingPlanResponse(id=processing_plan.id, name=processing_plan.name)
    try:
        processing_plan = get_active_processing_plan(session)
    except ProcessingPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return ActiveProcessingPlanResponse(id=processing_plan.id, name=processing_plan.name)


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
    processing_plan = _processing_plan(session, processing_plan_id)
    with _search_errors("Vector"):  # database and embedding-provider failures alike
        results = search_by_vector(
            session,
            connection.user_id,
            query,
            processing_plan,
            provider,
            top_k=top_k,
        )
    return [search_response(normalize_result(result, "vector")) for result in results]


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
    processing_plan = _processing_plan(session, processing_plan_id)
    with _search_errors("Keyword", unavailable=SQLAlchemyError):
        results = search_by_keyword(
            session,
            connection.user_id,
            query,
            processing_plan,
            top_k=top_k,
        )
    return [search_response(normalize_result(result, "keyword")) for result in results]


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
    processing_plan = _processing_plan(session, processing_plan_id)
    with _search_errors("Hybrid"):  # database and embedding-provider failures alike
        results = search_hybrid(
            session,
            connection.user_id,
            query,
            processing_plan,
            provider,
            top_k=top_k,
        )
    return [search_response(normalize_result(result, "hybrid")) for result in results]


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
    with _search_errors("Metadata", unavailable=SQLAlchemyError):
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
    return [search_response(normalize_result(result, "metadata")) for result in results]
