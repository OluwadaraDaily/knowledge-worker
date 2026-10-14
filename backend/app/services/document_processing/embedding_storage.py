from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.embedding_method import EmbeddingMethod
from app.services.document_processing.embeddings import EmbeddingProvider


def embed_and_store_chunks(
    session: Session,
    chunks: Sequence[Chunk],
    embedding_method: EmbeddingMethod,
    provider: EmbeddingProvider,
    *,
    batch_size: int = 100,
) -> tuple[Chunk, ...]:
    """Embed chunks in bounded batches and store vectors on the chunk rows."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if provider.model != embedding_method.model:
        raise ValueError("Embedding provider model does not match embedding method")
    if provider.dimensions != embedding_method.dimensions:
        raise ValueError("Embedding provider dimensions do not match embedding method")

    try:
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            vectors = provider.embed(tuple(chunk.content for chunk in batch))
            if len(vectors) != len(batch):
                raise ValueError("Embedding provider returned an unexpected vector count")
            for chunk, vector in zip(batch, vectors, strict=True):
                if len(vector) != embedding_method.dimensions:
                    raise ValueError("Embedding provider returned an unexpected vector dimension")
                chunk.embedding = list(vector)
        session.commit()
    except (SQLAlchemyError, ValueError):
        session.rollback()
        raise
    except Exception:
        session.rollback()
        raise
    return tuple(chunks)
