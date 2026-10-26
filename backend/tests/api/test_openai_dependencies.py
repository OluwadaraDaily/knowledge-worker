import pytest
from fastapi import HTTPException

from app.api.dependencies.embeddings import (
    get_embedding_provider,
    get_optional_embedding_provider,
)
from app.api.dependencies.generation import get_llm_provider
from app.core.config import get_settings
from app.integrations.openai.chat import OpenAIChatProvider
from app.integrations.openai.embeddings import OpenAIEmbeddingProvider


def _configure(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()


@pytest.mark.parametrize("api_key", ["", "   ", "change-me"])
def test_missing_or_placeholder_key_reports_unconfigured_provider(
    monkeypatch: pytest.MonkeyPatch, api_key: str
) -> None:
    _configure(monkeypatch, OPENAI_API_KEY=api_key)

    with pytest.raises(HTTPException) as error:
        get_embedding_provider()

    assert error.value.status_code == 503
    assert error.value.detail == "Embedding provider is not configured"
    assert get_optional_embedding_provider() is None


def test_configured_key_resolves_openai_provider_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(
        monkeypatch,
        OPENAI_API_KEY="sk-test-not-a-real-key",
        EMBEDDING_MODEL="text-embedding-3-large",
        EMBEDDING_DIMENSIONS="256",
    )

    provider = get_embedding_provider()

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.model == "text-embedding-3-large"
    assert provider.dimensions == 256
    assert isinstance(get_optional_embedding_provider(), OpenAIEmbeddingProvider)


def test_settings_do_not_expose_the_api_key_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure(monkeypatch, OPENAI_API_KEY="sk-test-not-a-real-key")

    assert "sk-test-not-a-real-key" not in repr(get_settings())


@pytest.mark.parametrize("api_key", ["", "change-me"])
def test_missing_key_reports_unconfigured_llm_provider(
    monkeypatch: pytest.MonkeyPatch, api_key: str
) -> None:
    _configure(monkeypatch, OPENAI_API_KEY=api_key)

    with pytest.raises(HTTPException) as error:
        get_llm_provider()

    assert error.value.status_code == 503
    assert error.value.detail == "LLM provider is not configured"


def test_configured_key_resolves_openai_chat_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure(monkeypatch, OPENAI_API_KEY="sk-test-not-a-real-key", CHAT_MODEL="gpt-4.1")

    provider = get_llm_provider()

    assert isinstance(provider, OpenAIChatProvider)
    assert provider.model == "gpt-4.1"
