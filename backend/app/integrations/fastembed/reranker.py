from collections.abc import Sequence

from fastembed.rerank.cross_encoder import TextCrossEncoder


class CrossEncoderReranker:
    """Scores each (question, chunk) pair with a local cross-encoder; no API key needed."""

    def __init__(self, model: str) -> None:
        # Downloads the model on first use (about 80 MB for MiniLM), then loads it from cache.
        self._encoder = TextCrossEncoder(model_name=model)

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return list(self._encoder.rerank(query, texts))
