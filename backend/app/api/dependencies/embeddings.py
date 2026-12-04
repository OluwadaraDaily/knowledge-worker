from fastapi import HTTPException

from app.core.config import get_settings
from app.integrations.openai.embeddings import OpenAIEmbeddingProvider
from app.services.document_processing.embeddings import EmbeddingProvider

PLACEHOLDER_API_KEYS = frozenset({"", "change-me"})


def configured_openai_api_key() -> str | None:
    """The OpenAI key from settings, or None when it is missing or a placeholder."""
    settings = get_settings()
    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    return None if api_key.strip() in PLACEHOLDER_API_KEYS else api_key


def embedding_provider_for(model: str, dimensions: int) -> EmbeddingProvider | None:
    """Embeddings with a given model, e.g. a plan's own; None when no key is configured."""
    api_key = configured_openai_api_key()
    if api_key is None:
        return None
    return OpenAIEmbeddingProvider(api_key, model=model, dimensions=dimensions)


def get_optional_embedding_provider() -> EmbeddingProvider | None:
    """Resolve embeddings when configured; metadata chat does not require them."""
    settings = get_settings()
    return embedding_provider_for(settings.embedding_model, settings.embedding_dimensions)


def get_embedding_provider() -> EmbeddingProvider:
    """Resolve the configured OpenAI embedding provider."""
    provider = get_optional_embedding_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail="Embedding provider is not configured")
    return provider
