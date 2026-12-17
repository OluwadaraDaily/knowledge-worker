"""Read evaluation datasets and saved runs from the local evals folder, without writing."""

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.services.evaluation.datasets import (
    EvaluationDatasetError,
    EvaluationQuestion,
    load_evaluation_dataset,
)

logger = logging.getLogger(__name__)

# Run folders are named <UTC stamp>-<dataset>-<chunking>-<strategy> by the CLI. Matching
# this before touching the disk keeps a requested id from reaching outside evals/runs.
RUN_ID_PATTERN = re.compile(r"^\d{8}T\d{6}Z-[A-Za-z0-9_.-]+$")


# Dataset names are file stems such as "my-docs"; anything else could name a path elsewhere.
DATASET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class RunDataset(BaseModel):
    name: str
    sha256: str


class RunPlan(BaseModel):
    id: str
    name: str
    chunking_name: str | None = None  # absent in runs saved before it was recorded
    chunking_method: str
    chunk_size: int | None
    chunk_overlap: int | None
    embedding_model: str
    embedding_dimensions: int


class RunMetrics(BaseModel):
    questions: int
    hit_at: dict[str, float]
    mrr: float
    not_found: list[str]
    failed: dict[str, str]
    # Runs saved before latency was recorded have neither.
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None


class RunQuestionResult(BaseModel):
    id: str
    rank: int | None
    retrieved: list[tuple[str, int | None]]
    error: str | None = None
    latency_ms: int | None = None


class RunRecord(BaseModel):
    """The run.json the evaluation CLI writes."""

    dataset: RunDataset
    processing_plan: RunPlan
    strategy: Literal["vector", "keyword", "hybrid", "hybrid_rerank"]
    top_k: int
    started_at: datetime
    finished_at: datetime
    metrics: RunMetrics
    results: list[RunQuestionResult]


@dataclass(frozen=True, slots=True)
class DatasetSummary:
    name: str
    questions: int | None
    sha256: str | None
    error: str | None  # why the file cannot be used; names positions, never its text


def list_datasets(evals_dir: Path) -> list[DatasetSummary]:
    summaries = []
    for path in sorted(evals_dir.glob("*.jsonl")):
        try:
            dataset = load_evaluation_dataset(path)
        except EvaluationDatasetError as error:
            summaries.append(DatasetSummary(path.stem, None, None, str(error)))
            continue
        summaries.append(DatasetSummary(dataset.name, len(dataset.questions), dataset.sha256, None))
    return summaries


def dataset_path(evals_dir: Path, name: str) -> Path | None:
    """The dataset file with this name directly inside evals_dir, if it exists."""
    if not DATASET_NAME_PATTERN.match(name):
        return None
    path = evals_dir / f"{name}.jsonl"
    return path if path.is_file() else None


def list_runs(evals_dir: Path) -> list[tuple[str, RunRecord]]:
    """Every readable run, newest first; unreadable or older-format runs are skipped."""
    # shortcut: parses every run.json per call; fine for dozens of runs, index them if
    # the folder grows to thousands.
    runs_dir = evals_dir / "runs"
    if not runs_dir.is_dir():
        return []
    runs = []
    for run_dir in sorted(runs_dir.iterdir(), reverse=True):
        if RUN_ID_PATTERN.match(run_dir.name) and (record := _read_run(run_dir)) is not None:
            runs.append((run_dir.name, record))
    return runs


def load_run(evals_dir: Path, run_id: str) -> RunRecord | None:
    run_dir = _run_dir(evals_dir, run_id)
    return _read_run(run_dir) if run_dir is not None else None


def load_run_questions(evals_dir: Path, run_id: str) -> dict[str, EvaluationQuestion]:
    """The questions as the run saw them, from its own dataset copy; empty if unreadable."""
    run_dir = _run_dir(evals_dir, run_id)
    if run_dir is None:
        return {}
    try:
        dataset = load_evaluation_dataset(run_dir / "dataset.jsonl")
    except EvaluationDatasetError:
        logger.warning("Run %s has no readable dataset copy", run_id)
        return {}
    return {question.id: question for question in dataset.questions}


def _run_dir(evals_dir: Path, run_id: str) -> Path | None:
    if not RUN_ID_PATTERN.match(run_id):
        return None
    run_dir = evals_dir / "runs" / run_id
    return run_dir if run_dir.is_dir() else None


def _read_run(run_dir: Path) -> RunRecord | None:
    try:
        return RunRecord.model_validate_json((run_dir / "run.json").read_bytes())
    except OSError:
        logger.warning("Skipped run %s: run.json is missing or unreadable", run_dir.name)
    except ValidationError as error:
        # Error count only: the input holds question ids and Drive file ids.
        logger.warning(
            "Skipped run %s: run.json does not match the run format (%d problems)",
            run_dir.name,
            error.error_count(),
        )
    return None
