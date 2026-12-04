import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Text, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.processing_plan import ProcessingPlan

logger = logging.getLogger(__name__)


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
    processing_plan: ProcessingPlan,
    *,
    top_k: int = 10,
) -> tuple[KeywordSearchResult, ...]:
    """Rank chunks by how many of the query's meaningful words they contain."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    # plainto_tsquery parses user text safely and drops stop words; swapping its ANDs
    # for ORs lets a chunk match any meaningful word, and ts_rank_cd ranks chunks that
    # match more of them higher. Requiring every word matched almost no full questions.
    query_vector = cast(
        func.replace(cast(func.plainto_tsquery("english", query), Text), "&", "|"), TSQUERY
    )
    matches = Chunk.search_vector.op("@@")(query_vector)
    rank = func.ts_rank_cd(Chunk.search_vector, query_vector).label("rank")
    statement = (
        select(Chunk, Document, rank)
        .join(DocumentChunkSet, Chunk.document_chunk_set_id == DocumentChunkSet.id)
        .join(Document, DocumentChunkSet.document_id == Document.id)
        .where(
            Document.user_id == user_id,
            DocumentChunkSet.processing_plan_id == processing_plan.id,
            DocumentChunkSet.status == "ready",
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

    logger.info("Keyword search returned %d chunks", len(rows))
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
