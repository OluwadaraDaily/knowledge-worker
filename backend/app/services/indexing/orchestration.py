from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_index import DocumentIndex
from app.db.models.index_config import IndexConfig
from app.services.indexing.chunking import Chunker
from app.services.indexing.embedding_pipeline import embed_and_store_chunks
from app.services.indexing.embeddings import EmbeddingProvider
from app.services.indexing.index_persistence import persist_document_chunks


def index_document(
    session: Session,
    document: Document,
    canonical_content: str,
    content_hash: str,
    index_config: IndexConfig,
    chunker: Chunker,
    provider: EmbeddingProvider,
) -> tuple[DocumentIndex, tuple[Chunk, ...]]:
    """Create or reuse an index and embed only chunks missing vectors."""
    if not content_hash:
        raise ValueError("content_hash must not be empty")

    document_chunks = chunker.chunk(canonical_content)
    document_index, chunks = persist_document_chunks(
        session, document, index_config, content_hash, document_chunks
    )
    missing_embeddings = tuple(chunk for chunk in chunks if chunk.embedding is None)

    if missing_embeddings:
        document_index.status = "embedding"
        session.commit()
        try:
            embed_and_store_chunks(session, missing_embeddings, index_config, provider)
        except Exception:
            document_index.status = "failed"
            session.commit()
            raise

    document_index.status = "ready"
    document.indexed_at = datetime.now(UTC)
    session.commit()
    return document_index, chunks
