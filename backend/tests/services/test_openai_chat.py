import json
import time
from collections.abc import Callable

import httpx
import pytest

from app.integrations.openai.chat import OPENAI_CHAT_COMPLETIONS_URL, OpenAIChatProvider
from app.integrations.openai.client import OpenAIError
from app.services.generation import LLMMessage

API_KEY = "sk-test-not-a-real-key"
MESSAGES = (LLMMessage("system", "Return JSON only."), LLMMessage("user", "Question?"))


def _provider(handler: Callable[[httpx.Request], httpx.Response]) -> OpenAIChatProvider:
    return OpenAIChatProvider(API_KEY, model="gpt-4.1-mini", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)


def test_complete_sends_messages_in_json_mode_and_returns_reply() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": '{"a":1}'}}]}
        )

    assert _provider(handler).complete(MESSAGES) == '{"a":1}'
    assert str(requests[0].url) == OPENAI_CHAT_COMPLETIONS_URL
    assert requests[0].headers["Authorization"] == f"Bearer {API_KEY}"
    assert json.loads(requests[0].content) == {
        "model": "gpt-4.1-mini",
        "messages": [
            {"role": "system", "content": "Return JSON only."},
            {"role": "user", "content": "Question?"},
        ],
        "response_format": {"type": "json_object"},
    }


def test_complete_reports_rejected_credentials_without_leaking_key() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"bad key {API_KEY}"}})

    with pytest.raises(OpenAIError) as error:
        _provider(handler).complete(MESSAGES)

    assert error.value.kind == "authentication"
    assert API_KEY not in str(error.value)


def test_complete_fails_as_transient_after_persistent_timeouts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(OpenAIError) as error:
        _provider(handler).complete(MESSAGES)

    assert error.value.kind == "transient"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
    ],
    ids=["invalid-json", "no-choices", "refusal-without-content"],
)
def test_complete_rejects_malformed_responses(response: httpx.Response) -> None:
    with pytest.raises(OpenAIError) as error:
        _provider(lambda _request: response).complete(MESSAGES)

    assert error.value.kind == "malformed"
