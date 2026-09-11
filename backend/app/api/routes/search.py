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
from app.db.models.index_config import IndexConfig
from app.db.session import get_session
from app.services.embeddings import EmbeddingProvider
from app.services.hybrid_retrieval import HybridSearchResult, search_hybrid
from app.services.keyword_retrieval import KeywordSearchResult, search_by_keyword
from app.services.metadata_retrieval import MetadataSearchResult, search_by_metadata
from app.services.vector_retrieval import VectorSearchResult, search_by_vector


class VectorSearchResponse(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    heading: str | None
    content: str
    chunk_number: int
    web_url: str | None
    score: float


search_router = APIRouter(prefix="/search")


def _search_response(result: VectorSearchResult) -> VectorSearchResponse:
    return VectorSearchResponse.model_validate(result, from_attributes=True)


def _keyword_response(result: KeywordSearchResult) -> VectorSearchResponse:
    return VectorSearchResponse.model_validate(result, from_attributes=True)


class HybridSearchResponse(VectorSearchResponse):
    vector_rank: int | None
    keyword_rank: int | None


def _hybrid_response(result: HybridSearchResult) -> HybridSearchResponse:
    return HybridSearchResponse.model_validate(result, from_attributes=True)


class MetadataSearchResponse(BaseModel):
    document_id: UUID
    title: str
    document_type: str | None
    web_url: str | None
    google_created_at: datetime | None
    google_modified_at: datetime | None
    parent_folder_ids: list[str]


def _metadata_response(result: MetadataSearchResult) -> MetadataSearchResponse:
    return MetadataSearchResponse(
        document_id=result.document_id,
        title=result.title,
        document_type=result.document_type,
        web_url=result.web_url,
        google_created_at=result.google_created_at,
        google_modified_at=result.google_modified_at,
        parent_folder_ids=list(result.parent_folder_ids),
    )


@search_router.get(
    "/vector",
    response_model=list[VectorSearchResponse],
    summary="Search indexed documents by vector similarity",
)
def vector_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    index_config_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[VectorSearchResponse]:
    index_config = session.scalar(select(IndexConfig).where(IndexConfig.id == index_config_id))
    if index_config is None:
        raise HTTPException(status_code=404, detail="Index configuration was not found")
    try:
        results = search_by_vector(
            session,
            connection.user_id,
            query,
            index_config,
            provider,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Vector search is temporarily unavailable"
        ) from error
    return [_search_response(result) for result in results]


@search_router.get(
    "/keyword",
    response_model=list[VectorSearchResponse],
    summary="Search indexed documents by keyword",
)
def keyword_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    index_config_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[VectorSearchResponse]:
    index_config = session.scalar(select(IndexConfig).where(IndexConfig.id == index_config_id))
    if index_config is None:
        raise HTTPException(status_code=404, detail="Index configuration was not found")
    try:
        results = search_by_keyword(
            session,
            connection.user_id,
            query,
            index_config,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Keyword search is temporarily unavailable"
        ) from error
    return [_keyword_response(result) for result in results]


@search_router.get(
    "/hybrid",
    response_model=list[HybridSearchResponse],
    summary="Search indexed documents with hybrid retrieval",
)
def hybrid_search(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    index_config_id: UUID,
    query: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=10, ge=1, le=100),
) -> list[HybridSearchResponse]:
    index_config = session.scalar(select(IndexConfig).where(IndexConfig.id == index_config_id))
    if index_config is None:
        raise HTTPException(status_code=404, detail="Index configuration was not found")
    try:
        results = search_hybrid(
            session,
            connection.user_id,
            query,
            index_config,
            provider,
            top_k=top_k,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503, detail="Hybrid search is temporarily unavailable"
        ) from error
    return [_hybrid_response(result) for result in results]


@search_router.get(
    "/metadata",
    response_model=list[MetadataSearchResponse],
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
) -> list[MetadataSearchResponse]:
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
    return [_metadata_response(result) for result in results]
