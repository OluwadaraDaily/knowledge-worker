import json
import time
from collections.abc import Callable

import httpx
import pytest

from app.integrations.openai.client import OpenAIError
from app.integrations.openai.embeddings import OPENAI_EMBEDDINGS_URL, OpenAIEmbeddingProvider

API_KEY = "sk-test-not-a-real-key"


def _provider(
    handler: Callable[[httpx.Request], httpx.Response], *, dimensions: int = 3
) -> OpenAIEmbeddingProvider:
    return OpenAIEmbeddingProvider(
        API_KEY,
        model="text-embedding-3-small",
        dimensions=dimensions,
        transport=httpx.MockTransport(handler),
    )


def _embeddings_response(*vectors: list[float], reverse: bool = False) -> httpx.Response:
    data = [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vectors)]
    if reverse:
        data.reverse()
    return httpx.Response(200, json={"object": "list", "data": data})


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    return sleeps


def test_embed_sends_authenticated_request_and_returns_vectors_in_input_order() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _embeddings_response([1.0, 2.0, 3.0], [4, 5, 6], reverse=True)

    vectors = _provider(handler).embed(("first", "second"))

    assert vectors == ((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))
    assert len(requests) == 1
    assert str(requests[0].url) == OPENAI_EMBEDDINGS_URL
    assert requests[0].headers["Authorization"] == f"Bearer {API_KEY}"
    assert json.loads(requests[0].content) == {
        "model": "text-embedding-3-small",
        "input": ["first", "second"],
        "dimensions": 3,
        "encoding_format": "float",
    }


def test_embed_skips_the_request_for_empty_input() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert _provider(handler).embed(()) == ()


@pytest.mark.parametrize("status_code", [401, 403])
def test_embed_reports_rejected_credentials_without_retrying_or_leaking_key(
    status_code: int,
) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status_code, json={"error": {"message": f"bad key {API_KEY}"}})

    with pytest.raises(OpenAIError) as error:
        _provider(handler).embed(("text",))

    assert error.value.kind == "authentication"
    assert error.value.status_code == status_code
    assert API_KEY not in str(error.value)
    assert len(calls) == 1


def test_embed_retries_rate_limits_using_retry_after(no_sleep: list[float]) -> None:
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "2"}),
            _embeddings_response([1.0, 0.0, 0.0]),
        ]
    )

    vectors = _provider(lambda _request: next(responses)).embed(("text",))

    assert vectors == ((1.0, 0.0, 0.0),)
    assert no_sleep == [2.0]


def test_embed_gives_up_after_repeated_rate_limits(no_sleep: list[float]) -> None:
    with pytest.raises(OpenAIError) as error:
        _provider(lambda _request: httpx.Response(429)).embed(("text",))

    assert error.value.kind == "rate_limit"
    assert len(no_sleep) == 2


@pytest.mark.parametrize("field", ["code", "type"])
def test_embed_fails_fast_when_the_account_is_out_of_credit(
    no_sleep: list[float], field: str
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, json={"error": {field: "insufficient_quota"}})

    with pytest.raises(OpenAIError) as error:
        _provider(handler).embed(("text",))

    # Waiting never restores credit, so one request and no retries.
    assert error.value.kind == "quota"
    assert (len(requests), no_sleep) == (1, [])


def test_embed_still_retries_an_ordinary_rate_limit_with_an_error_body(
    no_sleep: list[float],
) -> None:
    with pytest.raises(OpenAIError) as error:
        _provider(
            lambda _request: httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}})
        ).embed(("text",))

    assert error.value.kind == "rate_limit"
    assert len(no_sleep) == 2


def test_embed_retries_server_errors_then_fails_as_transient(no_sleep: list[float]) -> None:
    with pytest.raises(OpenAIError) as error:
        _provider(lambda _request: httpx.Response(503)).embed(("text",))

    assert error.value.kind == "transient"
    assert error.value.status_code == 503
    assert no_sleep == [0.5, 1.0]


def test_embed_recovers_from_a_timeout() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        return _embeddings_response([0.1, 0.2, 0.3])

    assert _provider(handler).embed(("text",)) == ((0.1, 0.2, 0.3),)
    assert len(attempts) == 2


def test_embed_wraps_persistent_network_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(OpenAIError) as error:
        _provider(handler).embed(("text",))

    assert error.value.kind == "transient"


def test_embed_does_not_retry_client_errors() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(400, json={"error": {"message": "input too long"}})

    with pytest.raises(OpenAIError) as error:
        _provider(handler).embed(("text",))

    assert error.value.kind == "upstream"
    assert len(calls) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"data": "nope"}),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 2.0]}]}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, "x", 3.0]}]}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, True, 3.0]}]}),
        httpx.Response(200, json={"data": [{"index": 5, "embedding": [1.0, 2.0, 3.0]}]}),
        httpx.Response(
            200,
            json={
                "data": [
                    {"index": 0, "embedding": [1.0, 2.0, 3.0]},
                    {"index": 0, "embedding": [1.0, 2.0, 3.0]},
                ]
            },
        ),
    ],
    ids=[
        "invalid-json",
        "data-not-list",
        "missing-vectors",
        "wrong-dimensions",
        "non-numeric",
        "boolean-value",
        "index-out-of-range",
        "duplicate-index",
    ],
)
def test_embed_rejects_malformed_responses(response: httpx.Response) -> None:
    with pytest.raises(OpenAIError) as error:
        _provider(lambda _request: response).embed(("text",))

    assert error.value.kind == "malformed"


@pytest.mark.parametrize(
    ("api_key", "model", "dimensions"),
    [(" ", "text-embedding-3-small", 3), (API_KEY, " ", 3), (API_KEY, "model", 0)],
)
def test_provider_rejects_invalid_configuration(api_key: str, model: str, dimensions: int) -> None:
    with pytest.raises(ValueError):
        OpenAIEmbeddingProvider(api_key, model=model, dimensions=dimensions)
