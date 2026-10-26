import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Float, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class VectorSearchResult:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    heading: str | None
    content: str
    chunk_number: int
    web_url: str | None
    score: float


def search_by_vector(
    session: Session,
    user_id: UUID,
    query: str,
    processing_plan: ProcessingPlan,
    provider: EmbeddingProvider,
    *,
    top_k: int = 10,
) -> tuple[VectorSearchResult, ...]:
    """Embed a query and return nearest chunks from one ready processing plan."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if provider.model != processing_plan.embedding_method.model:
        raise ValueError("Embedding provider model does not match embedding method")
    if provider.dimensions != processing_plan.embedding_method.dimensions:
        raise ValueError("Embedding provider dimensions do not match embedding method")

    vectors = provider.embed((query,))
    if len(vectors) != 1:
        raise ValueError("Embedding provider returned an unexpected vector count")
    query_vector = vectors[0]
    if len(query_vector) != processing_plan.embedding_method.dimensions:
        raise ValueError("Embedding provider returned an unexpected vector dimension")

    distance = Chunk.embedding.op("<=>", return_type=Float)(list(query_vector)).label("distance")
    statement = (
        select(Chunk, Document, distance)
        .join(DocumentChunkSet, Chunk.document_chunk_set_id == DocumentChunkSet.id)
        .join(Document, DocumentChunkSet.document_id == Document.id)
        .where(
            Document.user_id == user_id,
            DocumentChunkSet.processing_plan_id == processing_plan.id,
            DocumentChunkSet.status == "ready",
            Chunk.embedding.is_not(None),
        )
        .order_by(distance)
        .limit(top_k)
    )

    try:
        rows = session.execute(statement).all()
    except SQLAlchemyError:
        session.rollback()
        raise

    logger.info("Vector search returned %d chunks", len(rows))
    return tuple(
        VectorSearchResult(
            chunk_id=chunk.id,
            document_id=document.id,
            document_title=document.title,
            heading=chunk.heading,
            content=chunk.content,
            chunk_number=chunk.chunk_number,
            web_url=document.web_url,
            score=1.0 - float(distance_value),
        )
        for chunk, document, distance_value in rows
    )
