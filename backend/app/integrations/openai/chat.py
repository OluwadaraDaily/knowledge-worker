import logging

import httpx

from app.integrations.openai.client import OpenAIError, post_json
from app.services.generation import LLMMessage

logger = logging.getLogger(__name__)

OPENAI_CHAT_COMPLETIONS_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIChatProvider:
    """Language-model provider backed by the OpenAI chat completions HTTP API."""

    def __init__(
        self, api_key: str, *, model: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        if not api_key.strip():
            raise ValueError("OpenAI API key must not be empty")
        if not model.strip():
            raise ValueError("Chat model must not be empty")
        self._api_key = api_key
        self._model = model
        self._transport = transport

    @property
    def model(self) -> str:
        return self._model

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        """Return the model's JSON reply; grounded answers are parsed as JSON downstream."""
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "response_format": {"type": "json_object"},
        }
        body = post_json(OPENAI_CHAT_COMPLETIONS_URL, self._api_key, payload, self._transport)
        choices = body.get("choices") if isinstance(body, dict) else None
        first = choices[0] if isinstance(choices, list) and choices else None
        message = first.get("message") if isinstance(first, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise OpenAIError("Chat provider returned an invalid response", kind="malformed")
        usage = body.get("usage") if isinstance(body, dict) else None
        if isinstance(usage, dict):
            logger.info(
                "OpenAI chat model=%s used %s prompt + %s completion tokens",
                self._model,
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
            )
        return content
