import threading
from functools import lru_cache

from app.core.config import get_settings
from app.integrations.fastembed.reranker import CrossEncoderReranker
from app.services.retrieval.hybrid_retrieval import Reranker

# lru_cache alone lets two first requests (the threadpool runs them at once) each load a model.
_load_lock = threading.Lock()


@lru_cache(maxsize=1)
def _cross_encoder(model: str) -> CrossEncoderReranker:
    return CrossEncoderReranker(model)  # loaded once per process: loading takes about a second


def get_cross_encoder() -> Reranker:
    """The RERANKER_MODEL cross-encoder whatever RERANKER says, so evals can compare with it."""
    with _load_lock:
        return _cross_encoder(get_settings().reranker_model)


def get_optional_reranker() -> Reranker | None:
    """The configured reranker, or None when RERANKER=none and hybrid keeps its RRF order."""
    if get_settings().reranker == "none":
        return None
    return get_cross_encoder()
