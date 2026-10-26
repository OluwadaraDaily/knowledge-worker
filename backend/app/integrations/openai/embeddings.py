import math

import httpx

from app.integrations.openai.client import OpenAIError, post_json

OPENAI_EMBEDDINGS_URL = "https://api.openai.com/v1/embeddings"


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
        body = post_json(OPENAI_EMBEDDINGS_URL, self._api_key, payload, self._transport)
        return self._parse(body, expected_count=len(texts))

    def _parse(self, body: object, *, expected_count: int) -> tuple[tuple[float, ...], ...]:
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


def _malformed() -> OpenAIError:
    return OpenAIError("Embedding provider returned an invalid response", kind="malformed")
