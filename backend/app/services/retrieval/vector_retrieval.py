from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_index import DocumentIndex
from app.db.models.index_config import IndexConfig
from app.services.indexing.embeddings import EmbeddingProvider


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
    index_config: IndexConfig,
    provider: EmbeddingProvider,
    *,
    top_k: int = 10,
) -> tuple[VectorSearchResult, ...]:
    """Embed a query and return nearest chunks from one ready index configuration."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if provider.model != index_config.embedding_model:
        raise ValueError("Embedding provider model does not match index configuration")
    if provider.dimensions != index_config.embedding_dimensions:
        raise ValueError("Embedding provider dimensions do not match index configuration")

    vectors = provider.embed((query,))
    if len(vectors) != 1:
        raise ValueError("Embedding provider returned an unexpected vector count")
    query_vector = vectors[0]
    if len(query_vector) != index_config.embedding_dimensions:
        raise ValueError("Embedding provider returned an unexpected vector dimension")

    distance = Chunk.embedding.op("<=>")(list(query_vector)).label("distance")
    statement = (
        select(Chunk, Document, distance)
        .join(DocumentIndex, Chunk.document_index_id == DocumentIndex.id)
        .join(Document, DocumentIndex.document_id == Document.id)
        .where(
            Document.user_id == user_id,
            DocumentIndex.index_config_id == index_config.id,
            DocumentIndex.status == "ready",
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
