import math
import time
from typing import Literal

import httpx

OpenAIEmbeddingErrorKind = Literal[
    "authentication", "rate_limit", "transient", "upstream", "malformed"
]

OPENAI_EMBEDDINGS_URL = "https://api.openai.com/v1/embeddings"
OPENAI_TIMEOUT_SECONDS = 30.0
OPENAI_MAX_ATTEMPTS = 3
OPENAI_RETRY_BASE_SECONDS = 0.5
OPENAI_MAX_RETRY_DELAY_SECONDS = 5.0
OPENAI_RETRYABLE_STATUS_CODES = frozenset({408, 409, 500, 502, 503, 504})


class OpenAIEmbeddingError(Exception):
    """A safe, classified embedding failure that never includes credentials or input text."""

    def __init__(
        self,
        message: str,
        *,
        kind: OpenAIEmbeddingErrorKind = "upstream",
        status_code: int | None = None,
    ) -> None:
        self.kind = kind
        self.status_code = status_code
        super().__init__(message)


class OpenAIEmbeddingProvider:
    """Embedding provider backed by the OpenAI embeddings HTTP API."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str,
        dimensions: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("OpenAI API key must not be empty")
        if not model.strip():
            raise ValueError("Embedding model must not be empty")
        if dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive")
        self._api_key = api_key
        self._model = model
        self._dimensions = dimensions
        self._transport = transport

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        """Embed texts in order and return one vector per input."""
        if not texts:
            return ()
        payload = {
            "model": self._model,
            "input": list(texts),
            "dimensions": self._dimensions,
            "encoding_format": "float",
        }
        response = self._post(payload)
        return self._parse(response, expected_count=len(texts))

    def _post(self, payload: dict[str, object]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        with httpx.Client(timeout=OPENAI_TIMEOUT_SECONDS, transport=self._transport) as client:
            for attempt in range(OPENAI_MAX_ATTEMPTS):
                is_last_attempt = attempt == OPENAI_MAX_ATTEMPTS - 1
                try:
                    response = client.post(OPENAI_EMBEDDINGS_URL, json=payload, headers=headers)
                except httpx.RequestError as error:
                    if not is_last_attempt:
                        time.sleep(_retry_delay(attempt, None))
                        continue
                    raise OpenAIEmbeddingError(
                        "Embedding request failed", kind="transient"
                    ) from error

                status_code = response.status_code
                if status_code < 400:
                    return response
                if status_code in {401, 403}:
                    raise OpenAIEmbeddingError(
                        "Embedding provider rejected the credentials",
                        kind="authentication",
                        status_code=status_code,
                    )
                if status_code == 429 or status_code in OPENAI_RETRYABLE_STATUS_CODES:
                    if not is_last_attempt:
                        time.sleep(_retry_delay(attempt, response))
                        continue
                    raise OpenAIEmbeddingError(
                        "Embedding provider rate limit exceeded"
                        if status_code == 429
                        else "Embedding request failed",
                        kind="rate_limit" if status_code == 429 else "transient",
                        status_code=status_code,
                    )
                raise OpenAIEmbeddingError("Embedding request failed", status_code=status_code)

        raise OpenAIEmbeddingError("Embedding request failed", kind="transient")

    def _parse(
        self, response: httpx.Response, *, expected_count: int
    ) -> tuple[tuple[float, ...], ...]:
        try:
            body: object = response.json()
        except (TypeError, ValueError) as error:
            raise _malformed() from error
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise _malformed()

        vectors: dict[int, tuple[float, ...]] = {}
        for item in body["data"]:
            if not isinstance(item, dict):
                raise _malformed()
            index = item.get("index")
            embedding = item.get("embedding")
            if (
                not isinstance(index, int)
                or isinstance(index, bool)
                or not 0 <= index < expected_count
                or index in vectors
                or not isinstance(embedding, list)
            ):
                raise _malformed()
            vectors[index] = _vector(embedding, self._dimensions)

        if len(vectors) != expected_count:
            raise _malformed()
        return tuple(vectors[index] for index in range(expected_count))


def _vector(values: list[object], dimensions: int) -> tuple[float, ...]:
    if len(values) != dimensions:
        raise _malformed()
    vector: list[float] = []
    for value in values:
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise _malformed()
        number = float(value)
        if not math.isfinite(number):
            raise _malformed()
        vector.append(number)
    return tuple(vector)


def _malformed() -> OpenAIEmbeddingError:
    return OpenAIEmbeddingError("Embedding provider returned an invalid response", kind="malformed")


def _retry_delay(attempt: int, response: httpx.Response | None) -> float:
    if response is not None:
        raw_value = response.headers.get("Retry-After")
        if raw_value is not None:
            try:
                seconds = float(raw_value)
            except ValueError:
                seconds = -1.0
            if math.isfinite(seconds) and seconds >= 0:
                return min(seconds, OPENAI_MAX_RETRY_DELAY_SECONDS)
    delay = OPENAI_RETRY_BASE_SECONDS * (2**attempt)
    return float(min(delay, OPENAI_MAX_RETRY_DELAY_SECONDS))
