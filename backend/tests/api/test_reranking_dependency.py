from collections.abc import Iterator

import pytest

from app.api.dependencies import reranking
from app.api.dependencies.reranking import get_optional_reranker
from app.core.config import get_settings

LOADS: list[str] = []


class FakeCrossEncoder:
    def __init__(self, model: str) -> None:
        LOADS.append(model)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # The real class would download a model; the fake records which one was asked for.
    monkeypatch.setattr(reranking, "CrossEncoderReranker", FakeCrossEncoder)
    LOADS.clear()
    reranking._cross_encoder.cache_clear()
    get_settings.cache_clear()
    yield
    reranking._cross_encoder.cache_clear()
    get_settings.cache_clear()  # so later tests don't keep this test's RERANKER


def test_reranker_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RERANKER", raising=False)

    assert get_optional_reranker() is None
    assert LOADS == []


def test_cross_encoder_setting_loads_the_configured_model_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RERANKER", "cross-encoder")
    monkeypatch.setenv("RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-12-v2")

    first, second = get_optional_reranker(), get_optional_reranker()

    assert first is not None
    assert first is second
    assert LOADS == ["Xenova/ms-marco-MiniLM-L-12-v2"]


def test_an_unknown_reranker_setting_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RERANKER", "cohere")

    with pytest.raises(ValueError, match="reranker"):
        get_optional_reranker()
