from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_index import DocumentIndex
from app.db.models.index_config import IndexConfig


@dataclass(frozen=True, slots=True)
class KeywordSearchResult:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    heading: str | None
    content: str
    chunk_number: int
    web_url: str | None
    score: float


def search_by_keyword(
    session: Session,
    user_id: UUID,
    query: str,
    index_config: IndexConfig,
    *,
    top_k: int = 10,
) -> tuple[KeywordSearchResult, ...]:
    """Search chunk headings and content using PostgreSQL full-text search."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    query_vector = func.plainto_tsquery("simple", query)
    matches = Chunk.search_vector.op("@@")(query_vector)
    rank = func.ts_rank_cd(Chunk.search_vector, query_vector).label("rank")
    statement = (
        select(Chunk, Document, rank)
        .join(DocumentIndex, Chunk.document_index_id == DocumentIndex.id)
        .join(Document, DocumentIndex.document_id == Document.id)
        .where(
            Document.user_id == user_id,
            DocumentIndex.index_config_id == index_config.id,
            DocumentIndex.status == "ready",
            Chunk.search_vector.is_not(None),
            matches,
        )
        .order_by(rank.desc())
        .limit(top_k)
    )

    try:
        rows = session.execute(statement).all()
    except SQLAlchemyError:
        session.rollback()
        raise

    return tuple(
        KeywordSearchResult(
            chunk_id=chunk.id,
            document_id=document.id,
            document_title=document.title,
            heading=chunk.heading,
            content=chunk.content,
            chunk_number=chunk.chunk_number,
            web_url=document.web_url,
            score=float(rank_value),
        )
        for chunk, document, rank_value in rows
    )
