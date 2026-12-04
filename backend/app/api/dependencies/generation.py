from fastapi import HTTPException

from app.api.dependencies.embeddings import configured_openai_api_key
from app.core.config import get_settings
from app.integrations.openai.chat import OpenAIChatProvider
from app.services.generation import LLMProvider


def get_llm_provider() -> LLMProvider:
    """Resolve the configured OpenAI language-model provider."""
    api_key = configured_openai_api_key()
    if api_key is None:
        raise HTTPException(status_code=503, detail="LLM provider is not configured")
    return OpenAIChatProvider(api_key, model=get_settings().chat_model)
