"""Run every question of a dataset through one retrieval strategy and record each rank."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.integrations.openai.client import OpenAIError
from app.services.evaluation.datasets import EvaluationDataset, EvaluationQuestion

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    google_file_id: str
    chunk_number: int | None
    content: str


@dataclass(frozen=True, slots=True)
class QuestionResult:
    id: str
    rank: int | None  # 1-based position of the first relevant chunk; None if not retrieved
    retrieved: tuple[tuple[str, int | None], ...]  # (google_file_id, chunk_number) per position
    error: str | None = None  # error type only: messages could hold private text
    latency_ms: int | None = None  # time the search took; None when it failed


def run_questions(
    dataset: EvaluationDataset, search: Callable[[str], Sequence[RetrievedChunk]]
) -> tuple[QuestionResult, ...]:
    results = []
    for question in dataset.questions:
        started = time.perf_counter()
        try:
            chunks = search(question.question)
            # Embedding the question, both searches and any reranking: what chat waits on.
            # Read before grading below, which chat never does.
            latency_ms = round((time.perf_counter() - started) * 1000)
        except Exception as error:
            # Record and continue: a failed question must stay visible, not vanish from the run.
            kind = f"OpenAIError:{error.kind}" if isinstance(error, OpenAIError) else None
            logger.warning("Evaluation question %s failed: %s", question.id, type(error).__name__)
            results.append(QuestionResult(question.id, None, (), kind or type(error).__name__))
            continue
        results.append(
            QuestionResult(
                question.id,
                first_relevant_rank(question, chunks),
                tuple((chunk.google_file_id, chunk.chunk_number) for chunk in chunks),
                latency_ms=latency_ms,
            )
        )
    return tuple(results)


def first_relevant_rank(
    question: EvaluationQuestion, chunks: Sequence[RetrievedChunk]
) -> int | None:
    """A chunk is relevant when it is from an expected Doc and holds all of that Doc's keywords."""
    # shortcut: any one expected source counts as a hit, so spanning questions are scored on
    # their best source; score each source separately if spanning results look too generous.
    keywords = {
        source.google_file_id: [keyword.casefold() for keyword in source.keywords]
        for source in question.sources
    }
    for rank, chunk in enumerate(chunks, start=1):
        expected = keywords.get(chunk.google_file_id)
        if expected is not None:
            text = chunk.content.casefold()
            if all(keyword in text for keyword in expected):
                return rank
    return None
