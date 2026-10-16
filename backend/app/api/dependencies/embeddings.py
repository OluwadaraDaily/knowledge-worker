from fastapi import HTTPException

from app.core.config import get_settings
from app.integrations.openai.embeddings import OpenAIEmbeddingProvider
from app.services.document_processing.embeddings import EmbeddingProvider

PLACEHOLDER_API_KEYS = frozenset({"", "change-me"})


def get_embedding_provider() -> EmbeddingProvider:
    """Resolve the configured OpenAI embedding provider."""
    settings = get_settings()
    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    if api_key.strip() in PLACEHOLDER_API_KEYS:
        raise HTTPException(status_code=503, detail="Embedding provider is not configured")
    return OpenAIEmbeddingProvider(
        api_key,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
    )


def get_optional_embedding_provider() -> EmbeddingProvider | None:
    """Resolve embeddings when configured; metadata chat does not require them."""
    try:
        return get_embedding_provider()
    except HTTPException as error:
        if error.status_code == 503 and error.detail == "Embedding provider is not configured":
            return None
        raise
