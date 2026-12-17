import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api.dependencies import embeddings as embedding_dependencies
from app.api.dependencies.google import require_google_connection
from app.api.routes import evaluations as evaluations_module
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.services.document_processing.processing_plans import ProcessingPlanError
from app.services.evaluation import background_jobs as background_jobs_module
from app.services.evaluation import jobs as jobs_module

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
    app.dependency_overrides[require_google_connection] = lambda: SimpleNamespace(
        user_id=uuid4(), email="owner@example.com"
    )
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
    # Saved before search time was recorded, so it has none, and still loads.
    assert runs[0]["metrics"]["latency_p50_ms"] is None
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


PLAN_ID = uuid4()


class StartSession:
    """Answers plan lookups for the request and for the background job."""

    def __init__(self, *_args: object) -> None:
        pass

    def __enter__(self) -> "StartSession":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def get(self, _model: object, plan_id: object) -> object | None:
        if plan_id != PLAN_ID:
            return None
        # Differs from the .env default embeddings on purpose.
        method = SimpleNamespace(model="text-embedding-3-large", dimensions=3072)
        return SimpleNamespace(id=PLAN_ID, embedding_method=method)


@pytest.fixture
def no_jobs() -> Iterator[None]:
    jobs_module._jobs.clear()
    yield
    jobs_module._jobs.clear()


@pytest.fixture
def start_client(
    evals_dir: Path, no_jobs: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    (evals_dir / "my-docs.jsonl").write_text(
        json.dumps(QUESTION) + "\n" + json.dumps({**QUESTION, "id": "q-02"}) + "\n"
    )
    monkeypatch.setattr(background_jobs_module, "Session", StartSession)
    monkeypatch.setattr(background_jobs_module, "get_engine", lambda: None)
    monkeypatch.setattr(embedding_dependencies, "configured_openai_api_key", lambda: "sk-test")
    app = create_app()
    app.dependency_overrides[require_google_connection] = lambda: SimpleNamespace(
        user_id=uuid4(), email="owner@example.com"
    )
    app.dependency_overrides[get_session] = lambda: StartSession()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _start(client: TestClient, **overrides: object) -> Any:
    body: dict[str, object] = {
        "dataset": "my-docs",
        "plan_id": str(PLAN_ID),
        "strategy": "vector",
        "top_k": 5,
    }
    return client.post("/api/v1/evals/runs", json={**body, **overrides})


def test_starting_a_run_saves_it_in_the_background_and_reports_progress(
    start_client: TestClient, monkeypatch: pytest.MonkeyPatch, evals_dir: Path
) -> None:
    calls: list[dict[str, object]] = []

    def fake_execute(
        *args: Any, on_question: Callable[[], None], reranker: object
    ) -> tuple[Path, None]:
        _session, _user_id, path, dataset, _plan, strategy, top_k, provider = args
        calls.append(
            {
                "path": path,
                "strategy": strategy,
                "top_k": top_k,
                "embeddings": (provider.model, provider.dimensions),
            }
        )
        for _question in dataset.questions:
            on_question()
        return evals_dir / "runs" / "20261204T150000Z-my-docs-heading-aware-800-vector", None

    monkeypatch.setattr(background_jobs_module, "execute_run", fake_execute)

    started = _start(start_client)

    assert started.status_code == 202
    job = started.json()
    assert (job["kind"], job["status"], job["total"], job["label"]) == (
        "evaluation",
        "running",
        2,
        "my-docs",
    )
    # Questions are embedded with the plan's model, whatever .env configures.
    assert calls == [
        {
            "path": evals_dir / "my-docs.jsonl",
            "strategy": "vector",
            "top_k": 5,
            "embeddings": ("text-embedding-3-large", 3072),
        }
    ]
    finished = start_client.get(f"/api/v1/evals/jobs/{job['id']}").json()
    assert finished["status"] == "completed"
    assert finished["done"] == 2
    assert finished["result_id"] == "20261204T150000Z-my-docs-heading-aware-800-vector"
    assert start_client.get("/api/v1/evals/jobs/active").status_code == 404


def test_only_one_evaluation_runs_at_a_time(start_client: TestClient) -> None:
    running = jobs_module.start_job("indexing", "fixed-750-75--text-embedding-3-large-1024", 42)

    response = _start(start_client)

    assert response.status_code == 409
    assert response.json() == {"detail": "Plan indexing is already running"}
    active = start_client.get("/api/v1/evals/jobs/active").json()
    assert active["id"] == running.id


@pytest.mark.parametrize(
    ("overrides", "status_code", "detail"),
    [
        ({"dataset": "missing"}, 404, "Question set was not found"),
        ({"dataset": "../my-docs"}, 404, "Question set was not found"),
        ({"dataset": "broken"}, 422, "broken.jsonl line 1: invalid JSON"),
        ({"plan_id": str(uuid4())}, 404, "Processing plan was not found"),
    ],
)
def test_runs_with_an_unusable_question_set_or_plan_are_refused(
    start_client: TestClient,
    evals_dir: Path,
    overrides: dict[str, object],
    status_code: int,
    detail: str,
) -> None:
    (evals_dir / "broken.jsonl").write_text("{not json\n")

    response = _start(start_client, **overrides)

    assert (response.status_code, response.json()) == (status_code, {"detail": detail})
    assert jobs_module.active_job() is None


def test_vector_runs_need_an_embedding_key_but_keyword_runs_do_not(
    start_client: TestClient, monkeypatch: pytest.MonkeyPatch, evals_dir: Path
) -> None:
    monkeypatch.setattr(embedding_dependencies, "configured_openai_api_key", lambda: None)
    monkeypatch.setattr(
        background_jobs_module,
        "execute_run",
        lambda *_args, **_kwargs: (evals_dir / "runs" / "20261204T150000Z-x", None),
    )

    refused = _start(start_client, strategy="hybrid")
    started = _start(start_client, strategy="keyword")

    assert refused.status_code == 503
    assert refused.json() == {"detail": "Embedding provider is not configured"}
    assert started.status_code == 202


def test_reranked_runs_load_the_cross_encoder_and_other_runs_do_not(
    start_client: TestClient, monkeypatch: pytest.MonkeyPatch, evals_dir: Path
) -> None:
    cross_encoder = object()
    loads: list[None] = []
    passed: list[object] = []

    def load() -> object:
        loads.append(None)
        return cross_encoder

    def fake_execute(*_args: Any, on_question: Callable[[], None], reranker: object) -> Any:
        passed.append(reranker)
        return evals_dir / "runs" / "20261204T150000Z-x", None

    monkeypatch.setattr(evaluations_module, "get_cross_encoder", load)
    monkeypatch.setattr(background_jobs_module, "execute_run", fake_execute)

    assert _start(start_client, strategy="hybrid").status_code == 202
    assert _start(start_client, strategy="hybrid_rerank").status_code == 202

    assert passed == [None, cross_encoder]
    assert len(loads) == 1


def test_a_reranker_that_cannot_load_is_refused_before_a_job_starts(
    start_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> object:
        raise OSError("download failed for /private/cache/path")

    monkeypatch.setattr(evaluations_module, "get_cross_encoder", broken)

    refused = _start(start_client, strategy="hybrid_rerank")

    assert refused.status_code == 503
    assert refused.json() == {"detail": "Could not load the reranker model. Check the backend log."}
    assert jobs_module.active_job() is None


def test_a_run_that_cannot_finish_is_reported_without_its_error_text(
    start_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("question text that must not leak")

    monkeypatch.setattr(background_jobs_module, "execute_run", explode)

    job = _start(start_client).json()
    failed = start_client.get(f"/api/v1/evals/jobs/{job['id']}").json()

    assert failed["status"] == "failed"
    assert failed["error"] == "The evaluation could not be completed. Check the backend log."
    assert "must not leak" not in json.dumps(failed)
    # A failed job no longer blocks the next one.
    assert _start(start_client).status_code == 202


def test_unknown_jobs_are_not_found(start_client: TestClient) -> None:
    assert start_client.get("/api/v1/evals/jobs/nope").status_code == 404


SPEC = {
    "method": "fixed_tokens",
    "chunk_size": 750,
    "chunk_overlap": 75,
    "model": "text-embedding-3-large",
    "dimensions": 1024,
}


@pytest.fixture
def plan_client(no_jobs: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(embedding_dependencies, "configured_openai_api_key", lambda: "sk-test")
    monkeypatch.setattr(evaluations_module, "find_live_sync_run", lambda *_args: None)
    monkeypatch.setattr(evaluations_module, "find_plan", lambda *_args: None)
    monkeypatch.setattr(
        evaluations_module, "documents_needing_index", lambda *_args: [object(), object()]
    )
    monkeypatch.setattr(
        evaluations_module, "ensure_plan", lambda *_args: SimpleNamespace(id=PLAN_ID)
    )
    monkeypatch.setattr(background_jobs_module, "Session", StartSession)
    monkeypatch.setattr(background_jobs_module, "get_engine", lambda: None)
    app = create_app()
    app.dependency_overrides[require_google_connection] = lambda: SimpleNamespace(
        user_id=uuid4(), email="owner@example.com"
    )
    app.dependency_overrides[get_session] = lambda: StartSession()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"chunk_overlap": 400}, "Overlap can be at most half the chunk size"),
        ({"dimensions": 1536}, "text-embedding-3-large supports 256, 1024, 3072 dimensions"),
        ({"chunk_size": 50}, "greater than or equal to 100"),
        ({"model": "some-other-model"}, "Input should be"),
    ],
)
def test_plan_requests_outside_the_supported_setups_are_refused(
    plan_client: TestClient, overrides: dict[str, object], message: str
) -> None:
    response = plan_client.post("/api/v1/evals/plans/estimate", json={**SPEC, **overrides})

    assert response.status_code == 422
    assert message in json.dumps(response.json())


def test_indexing_a_plan_runs_in_the_background_and_counts_failed_documents(
    plan_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[object] = []

    def fake_index(
        _session: object,
        _user_id: object,
        plan: Any,
        provider: Any,
        *,
        on_document: Callable[[bool], None],
    ) -> int:
        seen.append((plan.id, provider.model, provider.dimensions))
        on_document(False)
        on_document(True)
        return 1

    monkeypatch.setattr(background_jobs_module, "index_plan", fake_index)

    started = plan_client.post("/api/v1/evals/plans", json=SPEC)

    assert started.status_code == 202
    job = started.json()
    assert (job["kind"], job["label"], job["total"]) == (
        "indexing",
        "fixed-750-75--text-embedding-3-large-1024",
        2,
    )
    assert seen == [(PLAN_ID, "text-embedding-3-large", 1024)]
    finished = plan_client.get(f"/api/v1/evals/jobs/{job['id']}").json()
    assert (finished["status"], finished["done"], finished["failed"]) == ("completed", 2, 1)
    assert finished["result_id"] == str(PLAN_ID)


def test_indexing_is_refused_without_a_key_during_a_sync_or_another_job(
    plan_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(embedding_dependencies, "configured_openai_api_key", lambda: None)
    no_key = plan_client.post("/api/v1/evals/plans", json=SPEC)
    monkeypatch.setattr(embedding_dependencies, "configured_openai_api_key", lambda: "sk-test")
    monkeypatch.setattr(evaluations_module, "find_live_sync_run", lambda *_args: object())
    syncing = plan_client.post("/api/v1/evals/plans", json=SPEC)
    monkeypatch.setattr(evaluations_module, "find_live_sync_run", lambda *_args: None)
    jobs_module.start_job("evaluation", "my-docs", 28)
    busy = plan_client.post("/api/v1/evals/plans", json=SPEC)

    assert (no_key.status_code, no_key.json()["detail"]) == (
        503,
        "Embedding provider is not configured",
    )
    assert (syncing.status_code, syncing.json()["detail"]) == (
        409,
        "Wait for the running sync to finish, then index the plan",
    )
    assert (busy.status_code, busy.json()["detail"]) == (409, "An evaluation is already running")


def test_a_name_clash_with_different_settings_is_refused_and_frees_the_job_slot(
    plan_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def clash(*_args: object) -> None:
        raise ProcessingPlanError("Chunking method 'fixed-750-75' has different settings")

    monkeypatch.setattr(evaluations_module, "ensure_plan", clash)

    response = plan_client.post("/api/v1/evals/plans", json=SPEC)

    assert response.status_code == 409
    assert response.json()["detail"] == "Chunking method 'fixed-750-75' has different settings"
    assert jobs_module.active_job() is None


def _eval_routes() -> list[tuple[str, str]]:
    return [
        (method, "/api/v1" + route.path.replace("{", "").replace("}", ""))
        for route in evaluations_module.evaluations_router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    ]


def test_every_eval_route_is_owner_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # Datasets and runs are shared files, so any route that forgets the check leaks them.
    monkeypatch.setenv("OWNER_EMAIL", "owner@example.com")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[require_google_connection] = lambda: SimpleNamespace(
        user_id=uuid4(), email="someone-else@example.com"
    )
    routes = _eval_routes()
    try:
        with TestClient(app) as test_client:
            statuses = {
                (method, path): test_client.request(method, path).status_code
                for method, path in routes
            }
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()

    assert routes
    assert set(statuses.values()) == {403}, statuses


def test_eval_routes_require_sign_in() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = TitleSession
    try:
        with TestClient(app) as test_client:
            response = test_client.get("/api/v1/evals/runs")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401


def test_the_owner_can_use_evals_in_production(
    monkeypatch: pytest.MonkeyPatch, evals_dir: Path, client: TestClient
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("OWNER_EMAIL", " Owner@Example.com ")
    get_settings.cache_clear()

    assert client.get("/api/v1/evals/runs").status_code == 200
