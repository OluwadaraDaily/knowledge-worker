import io
import json
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import run_evaluation
from app.integrations.openai.client import OpenAIError
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.evaluation import execution, runner
from app.services.evaluation.datasets import EvaluationQuestion, load_evaluation_dataset
from app.services.evaluation.runner import RetrievedChunk, first_relevant_rank, run_questions


def _question(
    id: str = "q-1", text: str = "secret salary question", **sources: list[str]
) -> dict[str, object]:
    return {
        "id": id,
        "question": text,
        "reference_answer": "secret salary answer",
        "category": "spanning" if len(sources) > 1 else "direct_fact",
        "sources": [
            {"google_file_id": file_id, "keywords": keywords}
            for file_id, keywords in (sources or {"doc_a": ["Founded in 2015"]}).items()
        ],
    }


def _chunk(file_id: str, content: str, number: int = 0) -> RetrievedChunk:
    return RetrievedChunk(file_id, number, content)


@pytest.mark.parametrize(
    ("chunks", "rank"),
    [
        ([_chunk("doc_a", "it was founded in 2015.")], 1),  # case-insensitive
        ([_chunk("doc_b", "Founded in 2015"), _chunk("doc_a", "Founded in 2015")], 2),
        ([_chunk("doc_a", "Founded long ago"), _chunk("doc_b", "Founded in 2015")], None),
        ([], None),
    ],
)
def test_a_relevant_chunk_is_from_an_expected_doc_and_holds_its_keywords(
    chunks: list[RetrievedChunk], rank: int | None
) -> None:
    question = EvaluationQuestion.model_validate(_question())

    assert first_relevant_rank(question, chunks) == rank


def test_a_chunk_needs_all_keywords_and_any_expected_source_can_match() -> None:
    question = EvaluationQuestion.model_validate(
        _question(doc_a=["Avery", "2015"], doc_b=["Ibadan"])
    )
    chunks = [_chunk("doc_a", "Avery spoke."), _chunk("doc_b", "The retreat was in Ibadan.")]

    assert first_relevant_rank(question, chunks) == 2


def _dataset(tmp_path: Path, *questions: dict[str, object]) -> Path:
    path = tmp_path / "my-docs.jsonl"
    path.write_text("".join(json.dumps(q) + "\n" for q in questions), encoding="utf-8")
    return path


def test_failed_questions_are_recorded_and_the_run_continues(tmp_path: Path) -> None:
    dataset = load_evaluation_dataset(
        _dataset(tmp_path, _question("q-1"), _question("q-2"), _question("q-3"), _question("q-4"))
    )
    outcomes: dict[str, Exception | list[RetrievedChunk]] = {
        "q-1": OpenAIError("slow down", kind="rate_limit"),
        "q-2": ValueError("secret salary question"),
        "q-3": [_chunk("doc_b", "x", 4), _chunk("doc_a", "Founded in 2015", 7)],
        "q-4": [_chunk("doc_b", "x", 4)],
    }
    by_text = iter(outcomes.values())

    def search(_query: str) -> Sequence[RetrievedChunk]:
        outcome = next(by_text)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    results = run_questions(dataset, search)

    assert [(r.id, r.rank, r.error) for r in results] == [
        ("q-1", None, "OpenAIError:rate_limit"),
        ("q-2", None, "ValueError"),
        ("q-3", 2, None),
        ("q-4", None, None),
    ]
    assert results[2].retrieved == (("doc_b", 4), ("doc_a", 7))
    # Searches that answered are timed; failed ones are not.
    assert [r.latency_ms is not None and r.latency_ms >= 0 for r in results] == [
        False,
        False,
        True,
        True,
    ]


PLAN = SimpleNamespace(
    id=UUID(int=1),
    name="heading-aware-800",
    chunking_method=SimpleNamespace(
        name="heading-aware-800", method="heading_aware", chunk_size=800, chunk_overlap=None
    ),
    embedding_method=SimpleNamespace(model="text-embedding-3-small", dimensions=1536),
)


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    *,
    plan: object = PLAN,
    provider: Callable[[Any], EmbeddingProvider | None] | None = None,
    chunks: Sequence[RetrievedChunk] | Exception = (),
    reranker: Callable[[], Any] = object,
) -> tuple[int, str, str]:
    def find_plan(_session: Session, name: str | None) -> object:
        if isinstance(plan, Exception):
            raise plan
        return plan

    def searcher(*_args: object) -> Callable[[str], Sequence[RetrievedChunk]]:
        def search(_query: str) -> Sequence[RetrievedChunk]:
            if isinstance(chunks, Exception):
                raise chunks
            return chunks

        return search

    monkeypatch.setattr(run_evaluation, "_plan", find_plan)
    monkeypatch.setattr(run_evaluation, "_single_user_id", lambda _session: UUID(int=2))
    monkeypatch.setattr(execution, "searcher", searcher)
    stdout, stderr = io.StringIO(), io.StringIO()
    exit_code = run_evaluation.main(
        args,
        lambda: cast(Session, nullcontext()),
        provider or (lambda _method: cast(EmbeddingProvider, object())),
        stdout,
        stderr,
        reranker,
    )
    return exit_code, stdout.getvalue(), stderr.getvalue()


def test_command_saves_the_dataset_copy_and_a_text_free_run_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _dataset(tmp_path, _question("q-1"), _question("q-2", doc_z=["absent"]))

    exit_code, stdout, stderr = _run(
        tmp_path,
        monkeypatch,
        [str(path), "--strategy", "vector", "--top-k", "5"],
        chunks=[_chunk("doc_a", "Founded in 2015", 3)],
    )

    assert exit_code == 0, stderr
    assert "2 questions: Hit@1 0.50, Hit@3 0.50, Hit@5 0.50, MRR 0.500" in stdout
    assert "Not found in the top 5: q-2" in stdout
    assert "Search time: p50 " in stdout
    [run_dir] = (tmp_path / "runs").iterdir()
    assert run_dir.name.endswith("-my-docs-heading-aware-800-vector")
    assert (run_dir / "dataset.jsonl").read_bytes() == path.read_bytes()
    record_text = (run_dir / "run.json").read_text(encoding="utf-8")
    record = json.loads(record_text)
    assert record["dataset"]["sha256"] == load_evaluation_dataset(path).sha256
    assert record["processing_plan"]["name"] == "heading-aware-800"
    assert (record["strategy"], record["top_k"]) == ("vector", 5)
    assert record["started_at"] <= record["finished_at"]
    assert record["metrics"]["hit_at"] == {"1": 0.5, "3": 0.5, "5": 0.5}
    assert record["metrics"]["latency_p50_ms"] >= 0
    assert all(result["latency_ms"] >= 0 for result in record["results"])
    assert [(r["id"], r["rank"], r["error"]) for r in record["results"]] == [
        ("q-1", 1, None),
        ("q-2", None, None),
    ]
    assert "secret salary" not in record_text
    assert "Founded" not in record_text
    assert load_evaluation_dataset(run_dir / "dataset.jsonl").sha256 == record["dataset"]["sha256"]


def test_command_reports_failed_questions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _dataset(tmp_path, _question())

    exit_code, stdout, _ = _run(
        tmp_path,
        monkeypatch,
        [str(path), "--strategy", "hybrid"],
        chunks=OpenAIError("x", kind="transient"),
    )

    assert exit_code == 0
    assert "Hit@10 0.00, MRR 0.000" in stdout
    assert "Failed: q-1 (OpenAIError:transient)" in stdout


def test_keyword_runs_do_not_need_an_embedding_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_provider(_method: object) -> None:
        return None

    path = _dataset(tmp_path, _question())

    assert (
        _run(tmp_path, monkeypatch, [str(path), "--strategy", "keyword"], provider=no_provider)[0]
        == 0
    )
    exit_code, _, stderr = _run(
        tmp_path, monkeypatch, [str(path), "--strategy", "vector"], provider=no_provider
    )
    assert exit_code == 1
    assert "set OPENAI_API_KEY" in stderr


def test_questions_are_embedded_with_the_plans_model_not_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    large = SimpleNamespace(
        **{
            **vars(PLAN),
            "embedding_method": SimpleNamespace(model="text-embedding-3-large", dimensions=3072),
        }
    )
    asked: list[object] = []

    def provider(method: object) -> EmbeddingProvider:
        asked.append(method)
        return cast(EmbeddingProvider, object())

    path = _dataset(tmp_path, _question())
    exit_code, _, _ = _run(
        tmp_path, monkeypatch, [str(path), "--strategy", "vector"], plan=large, provider=provider
    )

    assert exit_code == 0
    assert asked == [large.embedding_method]


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        (run_evaluation.RunError("no processing plan named fixed-500"), "no processing plan named"),
        (RuntimeError("DATABASE_URL is not configured"), "DATABASE_URL is not configured"),
        (OperationalError("SELECT", {}, Exception("password=hunter2")), "database is unavailable"),
    ],
)
def test_command_reports_setup_failures_and_saves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: Exception, message: str
) -> None:
    path = _dataset(tmp_path, _question())

    exit_code, _, stderr = _run(
        tmp_path, monkeypatch, [str(path), "--strategy", "vector"], plan=plan
    )

    assert exit_code == 1
    assert message in stderr
    assert "hunter2" not in stderr
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["x.jsonl"],
        ["x.jsonl", "--strategy", "bm25"],
        ["x.jsonl", "--strategy", "vector", "--top-k", "0"],
    ],
)
def test_command_rejects_bad_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    assert _run(tmp_path, monkeypatch, args)[0] == 2


def test_command_rejects_an_invalid_dataset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exit_code, _, stderr = _run(
        tmp_path, monkeypatch, [str(tmp_path / "missing.jsonl"), "--strategy", "keyword"]
    )

    assert exit_code == 1
    assert "Invalid dataset" in stderr


def test_a_reranked_run_reports_a_model_that_cannot_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> Any:
        raise OSError("no network")

    exit_code, _, stderr = _run(
        tmp_path,
        monkeypatch,
        [str(_dataset(tmp_path, _question())), "--strategy", "hybrid_rerank"],
        reranker=broken,
    )

    assert exit_code == 1
    assert stderr == "Could not run the evaluation: could not load the reranker model (OSError)\n"
    assert not (tmp_path / "runs").exists()


def test_search_time_stops_when_the_search_returns_not_after_grading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset = load_evaluation_dataset(_dataset(tmp_path, _question("q-1")))
    now = [10.0]
    # Only the runner's clock: pytest times itself with the real one.
    monkeypatch.setattr(
        "app.services.evaluation.runner.time", SimpleNamespace(perf_counter=lambda: now[0])
    )
    grade = runner.first_relevant_rank

    def slow_grading(*args: Any) -> int | None:
        now[0] += 5  # grading takes 5 s, which must not count as search time
        return grade(*args)

    def search(_query: str) -> list[RetrievedChunk]:
        now[0] += 0.25
        return [_chunk("doc_a", "Founded in 2015", 0)]

    monkeypatch.setattr(runner, "first_relevant_rank", slow_grading)

    [result] = run_questions(dataset, search)

    assert (result.rank, result.latency_ms) == (1, 250)
