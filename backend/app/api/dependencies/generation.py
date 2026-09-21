from fastapi import HTTPException

from app.services.generation import LLMProvider


def get_llm_provider() -> LLMProvider:
    """Resolve the configured language-model provider."""
    raise HTTPException(status_code=503, detail="LLM provider is not configured")
