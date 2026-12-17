import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.api.dependencies import reranking
from app.api.dependencies.reranking import get_optional_reranker
from app.core.config import Settings, get_settings

LOADS: list[str] = []


class FakeCrossEncoder:
    def __init__(self, model: str) -> None:
        time.sleep(0.05)  # as slow to load as a model, so concurrent first calls overlap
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


def test_reranker_is_off_by_default_and_with_none(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings.model_fields["reranker"].default == "none"
    # Set, not deleted: a developer's .env may turn the reranker on.
    monkeypatch.setenv("RERANKER", "none")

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


def test_concurrent_first_requests_load_the_model_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RERANKER", "cross-encoder")
    get_settings()  # read settings once, so the threads only race on the model

    with ThreadPoolExecutor(max_workers=8) as pool:
        rerankers = list(pool.map(lambda _: get_optional_reranker(), range(8)))

    assert len(LOADS) == 1
    assert all(reranker is rerankers[0] for reranker in rerankers)


def test_an_unknown_reranker_setting_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RERANKER", "cohere")

    with pytest.raises(ValueError, match="reranker"):
        get_optional_reranker()
