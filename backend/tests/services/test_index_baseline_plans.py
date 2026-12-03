import io
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import index_baseline_plans
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.processing_plans import ProcessingPlanError

DOCUMENTS = [
    (SimpleNamespace(id=f"doc-{n}"), SimpleNamespace(content=f"text {n}", content_hash=f"h{n}"))
    for n in range(3)
]


class FakeSession:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail
        self.rollbacks = 0

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, _statement: object) -> SimpleNamespace:
        if self.fail:
            raise self.fail
        return SimpleNamespace(all=lambda: DOCUMENTS)

    def rollback(self) -> None:
        self.rollbacks += 1


def _run(
    monkeypatch: pytest.MonkeyPatch,
    session: FakeSession,
    *,
    failing_documents: set[str] = frozenset(),  # type: ignore[assignment]
    active_plan: object = SimpleNamespace(embedding_method=SimpleNamespace(name="emb")),
    provider_error: Exception | None = None,
) -> tuple[int, str, str, list[tuple[str, str]]]:
    indexed: list[tuple[str, str]] = []

    def get_active(_session: Session) -> object:
        if isinstance(active_plan, Exception):
            raise active_plan
        return active_plan

    def ensure(_session: Session, baseline: str, _embedding: object) -> object:
        return SimpleNamespace(
            name=f"{baseline}--emb",
            chunking_method=SimpleNamespace(
                method="fixed_tokens", chunk_size=500, chunk_overlap=50
            ),
        )

    def index(_session: Session, document: SimpleNamespace, *args: object) -> None:
        plan = cast(SimpleNamespace, args[2])
        if document.id in failing_documents:
            raise RuntimeError("embedding failed")
        indexed.append((plan.name, document.id))

    def provider() -> EmbeddingProvider:
        if provider_error:
            raise provider_error
        return cast(EmbeddingProvider, object())

    monkeypatch.setattr(index_baseline_plans, "get_active_processing_plan", get_active)
    monkeypatch.setattr(index_baseline_plans, "ensure_fixed_baseline_plan", ensure)
    monkeypatch.setattr(index_baseline_plans, "create_document_chunk_set", index)
    stdout, stderr = io.StringIO(), io.StringIO()
    exit_code = index_baseline_plans.main(lambda: cast(Session, session), provider, stdout, stderr)
    return exit_code, stdout.getvalue(), stderr.getvalue(), indexed


def test_indexes_every_document_under_both_baselines(monkeypatch: pytest.MonkeyPatch) -> None:
    exit_code, stdout, stderr, indexed = _run(monkeypatch, FakeSession())

    assert exit_code == 0, stderr
    assert "fixed-500-50--emb: 3 of 3 documents ready" in stdout
    assert "fixed-1000-100--emb: 3 of 3 documents ready" in stdout
    assert len(indexed) == 6


def test_a_failed_document_is_counted_and_the_rest_continue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()

    exit_code, stdout, _, indexed = _run(monkeypatch, session, failing_documents={"doc-1"})

    assert exit_code == 1
    assert "fixed-500-50--emb: 2 of 3 documents ready, 1 failed (see the log)" in stdout
    assert ("fixed-1000-100--emb", "doc-2") in indexed
    assert session.rollbacks == 2


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"provider_error": HTTPException(status_code=503)}, "OPENAI_API_KEY"),
        (
            {"active_plan": ProcessingPlanError("No active processing plan is available")},
            "No active processing plan",
        ),
    ],
)
def test_setup_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, object], message: str
) -> None:
    exit_code, _, stderr, indexed = _run(monkeypatch, FakeSession(), **kwargs)  # type: ignore[arg-type]

    assert exit_code == 1
    assert message in stderr
    assert indexed == []


def test_database_failures_are_reported_without_details(monkeypatch: pytest.MonkeyPatch) -> None:
    failure = OperationalError("SELECT", {}, Exception("password=hunter2"))

    exit_code, _, stderr, _ = _run(monkeypatch, FakeSession(fail=failure))

    assert exit_code == 1
    assert "database is unavailable" in stderr
    assert "hunter2" not in stderr
