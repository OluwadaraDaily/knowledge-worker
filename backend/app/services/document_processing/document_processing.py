from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.chunk_set_persistence import persist_document_chunk_set
from app.services.document_processing.chunking import Chunker
from app.services.document_processing.embedding_storage import embed_and_store_chunks
from app.services.document_processing.embeddings import EmbeddingProvider


def create_document_chunk_set(
    session: Session,
    document: Document,
    canonical_content: str,
    content_hash: str,
    processing_plan: ProcessingPlan,
    chunker: Chunker,
    provider: EmbeddingProvider,
) -> tuple[DocumentChunkSet, tuple[Chunk, ...]]:
    """Create or reuse a document chunk set and embed missing chunk vectors."""
    if not content_hash:
        raise ValueError("content_hash must not be empty")

    document_chunks = chunker.chunk(canonical_content)
    chunk_set, chunks = persist_document_chunk_set(
        session, document, processing_plan, content_hash, document_chunks
    )
    missing_embeddings = tuple(chunk for chunk in chunks if chunk.embedding is None)

    if missing_embeddings:
        chunk_set.status = "embedding"
        session.commit()
        try:
            embed_and_store_chunks(
                session,
                missing_embeddings,
                processing_plan.embedding_method,
                provider,
            )
        except Exception:
            chunk_set.status = "failed"
            session.commit()
            raise

    chunk_set.status = "ready"
    document.indexed_at = datetime.now(UTC)
    # Older content versions under this plan are stale; leaving them "ready" would
    # make search return text the document no longer contains. Chunks cascade.
    session.execute(
        delete(DocumentChunkSet).where(
            DocumentChunkSet.document_id == document.id,
            DocumentChunkSet.processing_plan_id == processing_plan.id,
            DocumentChunkSet.content_hash != content_hash,
        )
    )
    session.commit()
    return chunk_set, chunks
