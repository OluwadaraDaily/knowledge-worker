import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.google import require_google_connection
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app

QUESTION = {
    "id": "q-01",
    "question": "What do coral reefs shelter?",
    "reference_answer": "Fish.",
    "category": "direct_fact",
    "sources": [{"google_file_id": "doc-oceans", "keywords": ["coral"]}],
}


def _run(strategy: str, mrr: float) -> dict[str, object]:
    return {
        "dataset": {"name": "my-docs", "sha256": "abc"},
        "processing_plan": {
            "id": str(uuid4()),
            "name": "heading-aware-800--text-embedding-3-small-1536",
            "chunking_name": "heading-aware-800",
            "chunking_method": "heading_aware",
            "chunk_size": 800,
            "chunk_overlap": None,
            "embedding_model": "text-embedding-3-small",
            "embedding_dimensions": 1536,
        },
        "strategy": strategy,
        "top_k": 10,
        "started_at": "2026-12-04T14:02:43+00:00",
        "finished_at": "2026-12-04T14:02:50+00:00",
        "metrics": {
            "questions": 1,
            "hit_at": {"1": 1.0, "3": 1.0, "5": 1.0, "10": 1.0},
            "mrr": mrr,
            "not_found": [],
            "failed": {},
        },
        "results": [
            {"id": "q-01", "rank": 1, "retrieved": [["doc-oceans", 0], ["doc-planets", 1]]}
        ],
    }


def _save_run(evals_dir: Path, run_id: str, record: object, *, with_copy: bool = True) -> None:
    run_dir = evals_dir / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(record))
    if with_copy:
        (run_dir / "dataset.jsonl").write_text(json.dumps(QUESTION) + "\n")


class TitleSession:
    def execute(self, _statement: object) -> list[tuple[str, str]]:
        return [("doc-oceans", "Oceans"), ("doc-planets", "Planets")]


@pytest.fixture
def evals_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("EVALS_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[require_google_connection] = lambda: SimpleNamespace(user_id=uuid4())
    app.dependency_overrides[get_session] = TitleSession
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_runs_are_listed_newest_first_and_broken_runs_are_skipped(
    evals_dir: Path, client: TestClient
) -> None:
    _save_run(evals_dir, "20261203T124359Z-my-docs-heading-aware-800-vector", _run("vector", 0.88))
    _save_run(evals_dir, "20261204T140243Z-my-docs-heading-aware-800-hybrid", _run("hybrid", 0.85))
    # An early-format run (empty metrics) and a folder the CLI would never name.
    _save_run(evals_dir, "20261202T200659Z-my-docs-keyword", {**_run("keyword", 0), "metrics": {}})
    _save_run(evals_dir, "notes", _run("vector", 0.5))

    response = client.get("/api/v1/evals/runs")

    assert response.status_code == 200
    runs = response.json()
    assert [run["id"] for run in runs] == [
        "20261204T140243Z-my-docs-heading-aware-800-hybrid",
        "20261203T124359Z-my-docs-heading-aware-800-vector",
    ]
    assert runs[0]["strategy"] == "hybrid"
    assert runs[0]["metrics"]["mrr"] == 0.85
    assert runs[0]["plan"]["chunking_name"] == "heading-aware-800"
    assert "results" not in runs[0]


def test_run_detail_joins_question_text_expected_docs_and_titles(
    evals_dir: Path, client: TestClient
) -> None:
    run_id = "20261204T140243Z-my-docs-heading-aware-800-hybrid"
    _save_run(evals_dir, run_id, _run("hybrid", 0.85))

    response = client.get(f"/api/v1/evals/runs/{run_id}")

    assert response.status_code == 200
    detail = response.json()
    assert detail["questions"] == [
        {
            "id": "q-01",
            "question": "What do coral reefs shelter?",
            "category": "direct_fact",
            "expected_file_ids": ["doc-oceans"],
            "rank": 1,
            "error": None,
            "retrieved": [
                {"google_file_id": "doc-oceans", "chunk_number": 0},
                {"google_file_id": "doc-planets", "chunk_number": 1},
            ],
        }
    ]
    assert detail["document_titles"] == {"doc-oceans": "Oceans", "doc-planets": "Planets"}


def test_run_detail_without_its_dataset_copy_still_returns_ranks(
    evals_dir: Path, client: TestClient
) -> None:
    run_id = "20261204T140243Z-my-docs-heading-aware-800-hybrid"
    _save_run(evals_dir, run_id, _run("hybrid", 0.85), with_copy=False)

    response = client.get(f"/api/v1/evals/runs/{run_id}")

    assert response.status_code == 200
    [question] = response.json()["questions"]
    assert (question["question"], question["expected_file_ids"], question["rank"]) == (
        None,
        [],
        1,
    )


@pytest.mark.parametrize(
    "run_id", ["20261299T000000Z-missing", "..", "..%2F..%2Fetc", "20261204T140243Z-.."]
)
def test_unknown_or_unsafe_run_ids_are_not_found(
    evals_dir: Path, client: TestClient, run_id: str
) -> None:
    (evals_dir / "run.json").write_text(json.dumps(_run("vector", 0.9)))

    response = client.get(f"/api/v1/evals/runs/{run_id}")

    assert response.status_code == 404


def test_datasets_report_question_counts_and_unusable_files(
    evals_dir: Path, client: TestClient
) -> None:
    (evals_dir / "my-docs.jsonl").write_text(json.dumps(QUESTION) + "\n")
    (evals_dir / "broken.jsonl").write_text("{not json\n")

    response = client.get("/api/v1/evals/datasets")

    assert response.status_code == 200
    assert response.json() == [
        {
            "name": "broken",
            "questions": None,
            "sha256": None,
            "error": "broken.jsonl line 1: invalid JSON",
        },
        {
            "name": "my-docs",
            "questions": 1,
            "sha256": response.json()[1]["sha256"],
            "error": None,
        },
    ]


def test_evals_api_requires_a_google_connection(evals_dir: Path) -> None:
    app = create_app()
    app.dependency_overrides[get_session] = object  # no cookie, so it is never queried
    with TestClient(app) as test_client:
        responses = [
            test_client.get(f"/api/v1/evals/{path}")
            for path in ("datasets", "plans", "runs", "runs/20261204T140243Z-x")
        ]

    assert [response.status_code for response in responses] == [401, 401, 401, 401]
