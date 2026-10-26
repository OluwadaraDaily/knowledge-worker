from fastapi import HTTPException

from app.api.dependencies.embeddings import PLACEHOLDER_API_KEYS
from app.core.config import get_settings
from app.integrations.openai.chat import OpenAIChatProvider
from app.services.generation import LLMProvider


def get_llm_provider() -> LLMProvider:
    """Resolve the configured OpenAI language-model provider."""
    settings = get_settings()
    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    if api_key.strip() in PLACEHOLDER_API_KEYS:
        raise HTTPException(status_code=503, detail="LLM provider is not configured")
    return OpenAIChatProvider(api_key, model=settings.chat_model)
