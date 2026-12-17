from functools import lru_cache

from app.core.config import get_settings
from app.integrations.fastembed.reranker import CrossEncoderReranker
from app.services.retrieval.hybrid_retrieval import Reranker


@lru_cache(maxsize=1)
def _cross_encoder(model: str) -> CrossEncoderReranker:
    return CrossEncoderReranker(model)  # loaded once per process: loading takes about a second


def get_optional_reranker() -> Reranker | None:
    """The configured reranker, or None when RERANKER=none and hybrid keeps its RRF order."""
    settings = get_settings()
    if settings.reranker == "none":
        return None
    return _cross_encoder(settings.reranker_model)
