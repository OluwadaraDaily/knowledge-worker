from fastapi import HTTPException

from app.services.indexing.embeddings import EmbeddingProvider


def get_embedding_provider() -> EmbeddingProvider:
    """Resolve the configured provider once a concrete provider is installed."""
    raise HTTPException(status_code=503, detail="Embedding provider is not configured")
