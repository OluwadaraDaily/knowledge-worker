import pytest

from app.services.evaluation.metrics import calculate_metrics
from app.services.evaluation.runner import QuestionResult


def _result(id: str, rank: int | None, error: str | None = None) -> QuestionResult:
    return QuestionResult(id, rank, (), error)


def test_hits_and_mrr_count_every_question_including_misses_and_failures() -> None:
    results = [
        _result("q-1", 1),
        _result("q-2", 2),
        _result("q-3", 4),
        _result("q-4", 10),
        _result("q-5", None),
        _result("q-6", None, "OpenAIError:rate_limit"),
    ]

    metrics = calculate_metrics(results, top_k=10)

    assert metrics.questions == 6
    assert metrics.hit_at == {"1": 0.1667, "3": 0.3333, "5": 0.5, "10": 0.6667}
    assert metrics.mrr == round((1 + 1 / 2 + 1 / 4 + 1 / 10) / 6, 4)
    assert metrics.not_found == ("q-5",)
    assert metrics.failed == {"q-6": "OpenAIError:rate_limit"}


def test_cutoffs_above_top_k_are_left_out() -> None:
    assert list(calculate_metrics([_result("q-1", 3)], top_k=5).hit_at) == ["1", "3", "5"]


def test_a_run_where_everything_failed_scores_zero() -> None:
    metrics = calculate_metrics([_result("q-1", None, "ValueError")], top_k=10)

    assert metrics.hit_at == {"1": 0.0, "3": 0.0, "5": 0.0, "10": 0.0}
    assert metrics.mrr == 0.0


def test_an_empty_run_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one question"):
        calculate_metrics([], top_k=10)
