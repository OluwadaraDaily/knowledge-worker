from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.index_config import IndexConfig
from app.services.indexing.embeddings import EmbeddingProvider


def embed_and_store_chunks(
    session: Session,
    chunks: Sequence[Chunk],
    index_config: IndexConfig,
    provider: EmbeddingProvider,
    *,
    batch_size: int = 100,
) -> tuple[Chunk, ...]:
    """Embed chunks in bounded batches and store vectors on the chunk rows."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if provider.model != index_config.embedding_model:
        raise ValueError("Embedding provider model does not match index configuration")
    if provider.dimensions != index_config.embedding_dimensions:
        raise ValueError("Embedding provider dimensions do not match index configuration")

    try:
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            vectors = provider.embed(tuple(chunk.content for chunk in batch))
            if len(vectors) != len(batch):
                raise ValueError("Embedding provider returned an unexpected vector count")
            for chunk, vector in zip(batch, vectors, strict=True):
                if len(vector) != index_config.embedding_dimensions:
                    raise ValueError("Embedding provider returned an unexpected vector dimension")
                chunk.embedding = list(vector)
        session.commit()
    except (SQLAlchemyError, ValueError):
        session.rollback()
        raise
    except Exception:
        # Provider failures can be provider-specific, so keep the transaction
        # boundary safe for any exception while preserving its original type.
        session.rollback()
        raise
    return tuple(chunks)
