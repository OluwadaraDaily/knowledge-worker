from fastapi import HTTPException

from app.services.document_processing.embeddings import EmbeddingProvider


def get_embedding_provider() -> EmbeddingProvider:
    """Resolve the configured provider once a concrete provider is installed."""
    raise HTTPException(status_code=503, detail="Embedding provider is not configured")


def get_optional_embedding_provider() -> EmbeddingProvider | None:
    """Resolve embeddings when configured; metadata chat does not require them."""
    try:
        return get_embedding_provider()
    except HTTPException as error:
        if error.status_code == 503 and error.detail == "Embedding provider is not configured":
            return None
        raise
