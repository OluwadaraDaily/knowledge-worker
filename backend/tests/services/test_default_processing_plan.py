import io
from typing import cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.cli import seed_processing_plan
from app.core.config import get_settings
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.plan_specs import (
    ensure_default_processing_plan,
    ensure_fixed_baseline_plan,
)
from app.services.document_processing.processing_plans import (
    ProcessingPlanError,
    activate_processing_plan,
)

MODEL = "text-embedding-3-small"
PLAN_NAME = "heading-aware-800--text-embedding-3-small-1536"

Row = ChunkingMethod | EmbeddingMethod | ProcessingPlan


class FakeSession:
    """In-memory stand-in that answers the by-name and active-plan queries used here."""

    def __init__(self, *, fail_commit: bool = False) -> None:
        self.rows: list[Row] = []
        self.fail_commit = fail_commit
        self.rollbacks = 0
        self.active_states_at_flush: list[int] = []
        self.executed: list[str] = []

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def add(self, row: Row) -> None:
        if getattr(row, "id", None) is None:  # unset until flushed, despite the type
            row.id = uuid4()
        self.rows.append(row)

    def get(self, model: type[Row], row_id: UUID) -> Row | None:
        return next(
            (row for row in self.rows if isinstance(row, model) and row.id == row_id),
            None,
        )

    def scalar(self, statement: Select[tuple[Row]]) -> Row | None:
        return next(iter(self.scalars(statement)), None)

    def scalars(self, statement: Select[tuple[Row]]) -> list[Row]:
        model = statement.column_descriptions[0]["entity"]
        params = statement.compile().params
        rows = [row for row in self.rows if isinstance(row, model)]
        if "name_1" in params:
            return [row for row in rows if row.name == params["name_1"]]
        return [row for row in rows if isinstance(row, ProcessingPlan) and row.is_active]

    def execute(self, statement: object) -> None:
        self.executed.append(str(statement))

    def flush(self) -> None:
        self.active_states_at_flush.append(self._active_count())

    def commit(self) -> None:
        if self.fail_commit:
            raise OperationalError("COMMIT", {}, Exception("connection lost"))
        if self._active_count() > 1:
            raise AssertionError("more than one active processing plan")

    def rollback(self) -> None:
        self.rollbacks += 1

    def plans(self) -> list[ProcessingPlan]:
        return [row for row in self.rows if isinstance(row, ProcessingPlan)]

    def _active_count(self) -> int:
        return sum(1 for plan in self.plans() if plan.is_active)


def _seed(session: FakeSession, *, dimensions: int = 1536) -> object:
    return ensure_default_processing_plan(
        cast(Session, session), embedding_model=MODEL, embedding_dimensions=dimensions
    )


def test_seed_creates_and_activates_heading_aware_plan_for_configured_embeddings() -> None:
    session = FakeSession()

    result = ensure_default_processing_plan(
        cast(Session, session), embedding_model=MODEL, embedding_dimensions=1536
    )

    assert result.plan.name == PLAN_NAME
    assert result.plan.is_active is True
    assert result.chunking_method.method == "heading_aware"
    assert result.chunking_method.chunk_size == 800
    assert (result.embedding_method.model, result.embedding_method.dimensions) == (MODEL, 1536)
    assert result.created == ("chunking method", "embedding method", "processing plan")
    assert result.replaced_plan_name is None


def test_seed_is_idempotent_and_reuses_existing_rows() -> None:
    session = FakeSession()
    _seed(session)
    row_count = len(session.rows)

    result = ensure_default_processing_plan(
        cast(Session, session), embedding_model=MODEL, embedding_dimensions=1536
    )

    assert len(session.rows) == row_count
    assert result.created == ()
    assert result.replaced_plan_name is None
    # Re-seeding the plan that is already active must not force a full sync.
    assert len(session.executed) == 1


def test_seed_replaces_another_active_plan_and_reports_it() -> None:
    session = FakeSession()
    session.add(
        ProcessingPlan(
            name="experiment",
            chunking_method_id=uuid4(),
            embedding_method_id=uuid4(),
            is_active=True,
        )
    )

    result = ensure_default_processing_plan(
        cast(Session, session), embedding_model=MODEL, embedding_dimensions=1536
    )

    assert result.replaced_plan_name == "experiment"
    assert [plan.name for plan in session.plans() if plan.is_active] == [PLAN_NAME]
    # The next sync must be a full one so every Doc gets chunks under the new plan.
    [reset] = session.executed
    assert reset.startswith("UPDATE sync_states SET change_page_token")


def test_activation_writes_deactivations_before_the_new_active_plan() -> None:
    session = FakeSession()
    old = ProcessingPlan(
        name="old", chunking_method_id=uuid4(), embedding_method_id=uuid4(), is_active=True
    )
    new = ProcessingPlan(
        name="new", chunking_method_id=uuid4(), embedding_method_id=uuid4(), is_active=False
    )
    session.add(old)
    session.add(new)

    activate_processing_plan(cast(Session, session), new.id)

    assert session.active_states_at_flush == [0]
    assert (old.is_active, new.is_active) == (False, True)


def test_seed_rejects_an_existing_embedding_method_with_different_settings() -> None:
    session = FakeSession()
    session.add(EmbeddingMethod(name=f"{MODEL}-1536", model="other-model", dimensions=1536))

    with pytest.raises(ProcessingPlanError, match="different settings"):
        _seed(session)

    assert session.plans() == []


def test_seed_rejects_an_existing_chunking_method_with_different_settings() -> None:
    session = FakeSession()
    session.add(
        ChunkingMethod(
            name="heading-aware-800", method="fixed_tokens", chunk_size=500, chunk_overlap=50
        )
    )

    with pytest.raises(ProcessingPlanError, match="different settings"):
        _seed(session)


@pytest.mark.parametrize(("model", "dimensions"), [(" ", 1536), (MODEL, 0), ("m" * 200, 1536)])
def test_seed_rejects_invalid_embedding_settings_before_writing(
    model: str, dimensions: int
) -> None:
    session = FakeSession()

    with pytest.raises(ProcessingPlanError):
        ensure_default_processing_plan(
            cast(Session, session), embedding_model=model, embedding_dimensions=dimensions
        )

    assert session.rows == []


def test_command_reports_the_active_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", MODEL)
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "1536")
    get_settings.cache_clear()
    session = FakeSession()
    stdout, stderr = io.StringIO(), io.StringIO()

    exit_code = seed_processing_plan.main(lambda: cast(Session, session), stdout, stderr)

    assert exit_code == 0
    assert f"Active processing plan: {PLAN_NAME}" in stdout.getvalue()
    assert "Created: chunking method, embedding method, processing plan" in stdout.getvalue()
    assert stderr.getvalue() == ""


def test_command_reports_database_failures_without_details() -> None:
    session = FakeSession(fail_commit=True)
    stdout, stderr = io.StringIO(), io.StringIO()

    exit_code = seed_processing_plan.main(lambda: cast(Session, session), stdout, stderr)

    assert exit_code == 1
    assert session.rollbacks == 1
    assert "database is unavailable or not migrated" in stderr.getvalue()
    assert "connection lost" not in stderr.getvalue()
    assert stdout.getvalue() == ""


def test_command_reports_a_missing_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_database() -> Session:
        raise RuntimeError("DATABASE_URL is not configured")

    stdout, stderr = io.StringIO(), io.StringIO()

    exit_code = seed_processing_plan.main(no_database, stdout, stderr)

    assert exit_code == 1
    assert "DATABASE_URL is not configured" in stderr.getvalue()


def test_baseline_plan_is_created_inactive_and_shares_the_embeddings() -> None:
    session = FakeSession()
    _seed(session)
    [embedding] = [row for row in session.rows if isinstance(row, EmbeddingMethod)]

    plan = ensure_fixed_baseline_plan(cast(Session, session), "fixed-500-50", embedding)
    again = ensure_fixed_baseline_plan(cast(Session, session), "fixed-500-50", embedding)

    assert again is plan
    assert plan.name == "fixed-500-50--text-embedding-3-small-1536"
    assert plan.embedding_method_id == embedding.id
    assert not plan.is_active
    assert [p.name for p in session.plans() if p.is_active] == [PLAN_NAME]
    chunking = cast(ChunkingMethod | None, session.get(ChunkingMethod, plan.chunking_method_id))
    assert chunking is not None
    assert (chunking.method, chunking.chunk_size, chunking.chunk_overlap) == (
        "fixed_tokens",
        500,
        50,
    )


def test_baseline_plan_rejects_unknown_names_and_conflicting_methods() -> None:
    session = FakeSession()
    embedding = EmbeddingMethod(name="e", model=MODEL, dimensions=1536)
    session.add(embedding)
    session.add(ChunkingMethod(name="fixed-1000-100", method="fixed_tokens", chunk_size=900))

    with pytest.raises(ProcessingPlanError, match="Unknown baseline"):
        ensure_fixed_baseline_plan(cast(Session, session), "fixed-200-20", embedding)
    with pytest.raises(ProcessingPlanError, match="different settings"):
        ensure_fixed_baseline_plan(cast(Session, session), "fixed-1000-100", embedding)
    assert session.plans() == []
