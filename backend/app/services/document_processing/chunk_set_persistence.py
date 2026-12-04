from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.chunking import DocumentChunk


def persist_document_chunk_set(
    session: Session,
    document: Document,
    processing_plan: ProcessingPlan,
    content_hash: str,
    chunks: Sequence[DocumentChunk],
) -> tuple[DocumentChunkSet, tuple[Chunk, ...]]:
    """Persist chunks for one document/plan/content version without duplicates."""
    chunk_set = session.scalar(
        select(DocumentChunkSet).where(
            DocumentChunkSet.document_id == document.id,
            DocumentChunkSet.processing_plan_id == processing_plan.id,
            DocumentChunkSet.content_hash == content_hash,
        )
    )
    if chunk_set is not None:
        existing_chunks = tuple(
            session.scalars(
                select(Chunk)
                .where(Chunk.document_chunk_set_id == chunk_set.id)
                .order_by(Chunk.chunk_number)
            )
        )
        return chunk_set, existing_chunks

    chunk_set = DocumentChunkSet(
        document_id=document.id,
        processing_plan_id=processing_plan.id,
        content_hash=content_hash,
        status="pending",
    )
    session.add(chunk_set)
    try:
        session.flush()
        persisted_chunks: list[Chunk] = []
        for chunk in chunks:
            persisted_chunk = Chunk(
                document_chunk_set_id=chunk_set.id,
                chunk_number=chunk.chunk_number,
                heading=chunk.heading,
                content=chunk.content,
                token_count=chunk.token_count,
                chunk_metadata={"heading": chunk.heading} if chunk.heading else None,
            )
            session.add(persisted_chunk)
            persisted_chunks.append(persisted_chunk)
        # Stays "pending": only create_document_chunk_set marks it ready, after embedding.
        # A ready set without vectors would be skipped by every later sync.
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return chunk_set, tuple(persisted_chunks)
