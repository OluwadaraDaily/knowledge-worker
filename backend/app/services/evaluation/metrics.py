"""Summarise per-question ranks as Hit@K and MRR, keeping every failure visible."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.evaluation.runner import QuestionResult

HIT_CUTOFFS = (1, 3, 5, 10)


@dataclass(frozen=True, slots=True)
class RunMetrics:
    questions: int
    hit_at: dict[str, float]  # "1" -> share of all questions with a relevant chunk at rank <= 1
    mrr: float
    not_found: tuple[str, ...]  # question ids searched without error but with no relevant chunk
    failed: dict[str, str]  # question id -> error type
    # Search time over the questions that didn't fail; None when every question failed.
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None


def calculate_metrics(results: Sequence[QuestionResult], top_k: int) -> RunMetrics:
    if not results:
        raise ValueError("a run needs at least one question")
    count = len(results)
    ranks = [result.rank for result in results]
    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    return RunMetrics(
        questions=count,
        # Failed and not-found questions stay in the denominator, so they lower every score.
        hit_at={
            str(cutoff): round(
                sum(rank is not None and rank <= cutoff for rank in ranks) / count, 4
            )
            for cutoff in HIT_CUTOFFS
            if cutoff <= top_k
        },
        mrr=round(sum(1 / rank for rank in ranks if rank is not None) / count, 4),
        not_found=tuple(r.id for r in results if r.rank is None and r.error is None),
        failed={r.id: r.error for r in results if r.error is not None},
        latency_p50_ms=percentile(latencies, 50),
        latency_p95_ms=percentile(latencies, 95),
    )


def percentile(values: Sequence[int], percent: int) -> int | None:
    """The nearest-rank percentile: a value some question actually took, never interpolated."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(math.ceil(percent / 100 * len(ordered)), 1) - 1]
