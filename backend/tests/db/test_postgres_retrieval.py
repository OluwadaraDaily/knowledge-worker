"""Integration checks against the migrated isolated test database.

Skipped locally when TEST_DATABASE_URL is unset, unreachable, or unmigrated; in CI
these are failures, so the checks can never silently stop running. Every test runs
inside a transaction that is always rolled back.
"""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.routes.evaluations import get_plans, get_run
from app.core.config import get_settings
from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.document_content import DocumentContent
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.user import User
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.document_processing.chunking import HeadingAwareChunker, chunker_for
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.plan_indexing import (
    documents_needing_index,
    estimate_indexing,
    index_plan,
)
from app.services.document_processing.plan_specs import (
    PlanSpec,
    ensure_default_processing_plan,
    ensure_fixed_baseline_plan,
    ensure_plan,
)
from app.services.evaluation.datasets import load_evaluation_dataset
from app.services.evaluation.execution import execute_run
from app.services.evaluation.metrics import RunMetrics
from app.services.retrieval.hybrid_retrieval import Reranker, search_hybrid
from app.services.retrieval.keyword_retrieval import search_by_keyword
from app.services.retrieval.vector_retrieval import search_by_vector
from app.services.synchronization.document_sync import unchanged_indexed_document

CONTENT = "# Planets\nMars has red dust storms.\n\n# Oceans\nCoral reefs shelter fish."


class TopicProvider:
    """Deterministic embeddings: planet text and ocean text point in different directions."""

    model = "integration-test-model"
    dimensions = 3

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return tuple(
            (1.0, 0.0, 0.0) if "mars" in text.lower() else (0.0, 1.0, 0.0) for text in texts
        )


def _indexed_document(session: Session) -> tuple[User, ProcessingPlan]:
    provider = TopicProvider()
    plan = ensure_default_processing_plan(
        session, embedding_model=provider.model, embedding_dimensions=provider.dimensions
    ).plan
    user = User(email="integration@example.com")
    session.add(user)
    session.flush()
    document = Document(
        user_id=user.id,
        google_file_id="integration-doc",
        title="Integration document",
        mime_type="application/vnd.google-apps.document",
    )
    session.add(document)
    session.flush()

    chunk_set, chunks = create_document_chunk_set(
        session, document, CONTENT, "integration-hash", plan, HeadingAwareChunker(), provider
    )

    assert chunk_set.status == "ready"
    assert len(chunks) == 2
    assert all(chunk.embedding is not None for chunk in chunks)
    return user, plan


def test_chunks_are_persisted_with_generated_search_vectors_and_embeddings(
    session: Session,
) -> None:
    _indexed_document(session)


def test_vector_search_ranks_the_semantically_closest_chunk_first(session: Session) -> None:
    user, plan = _indexed_document(session)

    results = search_by_vector(session, user.id, "mars", plan, TopicProvider(), top_k=2)

    assert [result.heading for result in results] == ["Planets", "Oceans"]


def test_keyword_search_matches_generated_search_vector(session: Session) -> None:
    user, plan = _indexed_document(session)

    results = search_by_keyword(session, user.id, "coral", plan, top_k=5)

    assert [result.heading for result in results] == ["Oceans"]


def test_hybrid_search_combines_vector_and_keyword_results(session: Session) -> None:
    user, plan = _indexed_document(session)

    results = search_hybrid(session, user.id, "mars", plan, TopicProvider(), top_k=2)

    assert results[0].heading == "Planets"


def test_deleting_a_user_cascades_through_every_dependent_table(session: Session) -> None:
    user, _plan = _indexed_document(session)
    document_ids = list(session.scalars(select(Document.id).where(Document.user_id == user.id)))
    chunk_set_ids = list(
        session.scalars(
            select(DocumentChunkSet.id).where(DocumentChunkSet.document_id.in_(document_ids))
        )
    )
    assert document_ids and chunk_set_ids

    session.execute(delete(User).where(User.id == user.id))
    session.flush()

    remaining = (
        select(func.count()).select_from(Document).where(Document.id.in_(document_ids)),
        select(func.count())
        .select_from(DocumentContent)
        .where(DocumentContent.document_id.in_(document_ids)),
        select(func.count())
        .select_from(DocumentChunkSet)
        .where(DocumentChunkSet.id.in_(chunk_set_ids)),
        select(func.count())
        .select_from(Chunk)
        .where(Chunk.document_chunk_set_id.in_(chunk_set_ids)),
    )
    assert [session.scalar(query) for query in remaining] == [0, 0, 0, 0]


class CountingProvider(TopicProvider):
    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.calls += 1
        return super().embed(texts)


def test_switching_plans_and_back_reuses_the_first_plans_chunks(session: Session) -> None:
    user, plan_a = _indexed_document(session)
    document = session.scalars(select(Document).where(Document.user_id == user.id)).one()
    modified_at = datetime(2026, 1, 1, tzinfo=UTC)
    document.google_modified_at = modified_at
    document.content_hash = "integration-hash"
    session.add(
        DocumentContent(
            document_id=document.id,
            content=CONTENT,
            content_hash="integration-hash",
            extracted_at=modified_at,
        )
    )
    session.flush()
    drive_file = GoogleDriveFile(
        id=document.google_file_id,
        name=document.title,
        mime_type=document.mime_type,
        parents=(),
        created_at=None,
        modified_at=modified_at,
        web_url=None,
    )
    plan_b = ensure_fixed_baseline_plan(session, "fixed-500-50", plan_a.embedding_method)

    # Plan B has no chunks for this Doc yet, so a sync under B must process it.
    assert unchanged_indexed_document(session, user.id, drive_file, plan_b) is None
    create_document_chunk_set(
        session,
        document,
        CONTENT,
        "integration-hash",
        plan_b,
        chunker_for(plan_b.chunking_method),
        TopicProvider(),
    )

    # Back on plan A with unchanged content: skipped, and nothing is embedded again.
    assert unchanged_indexed_document(session, user.id, drive_file, plan_a) is document
    provider = CountingProvider()
    create_document_chunk_set(
        session, document, CONTENT, "integration-hash", plan_a, HeadingAwareChunker(), provider
    )
    assert provider.calls == 0

    # An edit in Drive while plan B was active means plan A must process the Doc again.
    edited = replace(drive_file, modified_at=modified_at + timedelta(days=1))
    assert unchanged_indexed_document(session, user.id, edited, plan_a) is None


def test_keyword_search_matches_natural_questions_not_every_word(session: Session) -> None:
    user, plan = _indexed_document(session)

    # Every word used to be required, so a full question like this matched nothing.
    results = search_by_keyword(session, user.id, "What do coral reefs protect?", plan, top_k=5)

    assert [result.heading for result in results] == ["Oceans"]


def test_keyword_search_stems_words(session: Session) -> None:
    user, plan = _indexed_document(session)

    # The chunk says "storms"; the question says "storm".
    results = search_by_keyword(session, user.id, "Is there a storm on Mars?", plan, top_k=5)

    assert [result.heading for result in results] == ["Planets"]


def test_keyword_search_ranks_chunks_matching_more_words_first(session: Session) -> None:
    user, plan = _indexed_document(session)

    results = search_by_keyword(session, user.id, "red dust or reefs", plan, top_k=5)

    assert [result.heading for result in results] == ["Planets", "Oceans"]


def test_keyword_search_with_only_stop_words_returns_nothing(session: Session) -> None:
    user, plan = _indexed_document(session)

    assert search_by_keyword(session, user.id, "what is the", plan, top_k=5) == ()


def test_plan_list_counts_only_current_ready_documents_of_this_user(session: Session) -> None:
    user, plan_a = _indexed_document(session)
    document = session.scalars(select(Document).where(Document.user_id == user.id)).one()
    document.content_hash = "integration-hash"
    plan_b = ensure_fixed_baseline_plan(session, "fixed-500-50", plan_a.embedding_method)
    # Plan B only has chunks for an older version of the Doc, so it has not indexed it.
    create_document_chunk_set(
        session,
        document,
        CONTENT,
        "older-hash",
        plan_b,
        chunker_for(plan_b.chunking_method),
        TopicProvider(),
    )
    other_user = User(email="someone-else@example.com")
    session.add(other_user)
    session.flush()
    session.add(
        Document(
            user_id=other_user.id,
            google_file_id="other-doc",
            title="Other",
            mime_type="application/vnd.google-apps.document",
        )
    )
    session.flush()

    plans = {
        plan.name: (plan.indexed_documents, plan.total_documents, plan.is_active)
        for plan in get_plans(session, SimpleNamespace(user_id=user.id))  # type: ignore[arg-type]
    }

    assert plans[plan_a.name] == (1, 1, True)
    assert plans[plan_b.name] == (0, 1, False)


def test_run_detail_reads_document_titles_from_the_database(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _plan = _indexed_document(session)
    run_id = "20261204T140243Z-my-docs-heading-aware-800-vector"
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "dataset": {"name": "my-docs", "sha256": "abc"},
                "processing_plan": {
                    "id": "plan",
                    "name": "plan",
                    "chunking_method": "heading_aware",
                    "chunk_size": 800,
                    "chunk_overlap": None,
                    "embedding_model": "integration-test-model",
                    "embedding_dimensions": 3,
                },
                "strategy": "vector",
                "top_k": 10,
                "started_at": "2026-12-04T14:02:43+00:00",
                "finished_at": "2026-12-04T14:02:50+00:00",
                "metrics": {
                    "questions": 1,
                    "hit_at": {"1": 1.0},
                    "mrr": 1.0,
                    "not_found": [],
                    "failed": {},
                },
                "results": [{"id": "q-01", "rank": 1, "retrieved": [["integration-doc", 0]]}],
            }
        )
    )
    monkeypatch.setenv("EVALS_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        detail = get_run(run_id, session, SimpleNamespace(user_id=user.id))  # type: ignore[arg-type]
    finally:
        get_settings.cache_clear()

    assert detail.document_titles == {"integration-doc": "Integration document"}


def test_an_evaluation_run_searches_the_database_and_saves_its_record(
    session: Session, tmp_path: Path
) -> None:
    user, plan = _indexed_document(session)
    dataset_file = tmp_path / "reefs.jsonl"
    dataset_file.write_text(
        json.dumps(
            {
                "id": "q-01",
                "question": "What do coral reefs shelter?",
                "reference_answer": "Fish.",
                "category": "direct_fact",
                "sources": [{"google_file_id": "integration-doc", "keywords": ["coral"]}],
            }
        )
        + "\n"
    )
    answered: list[None] = []

    run_dir, metrics = execute_run(
        session,
        user.id,
        dataset_file,
        load_evaluation_dataset(dataset_file),
        plan,
        "keyword",
        5,
        None,
        on_question=lambda: answered.append(None),
    )

    assert (metrics.mrr, len(answered)) == (1.0, 1)
    record = json.loads((run_dir / "run.json").read_text())
    assert record["results"][0]["retrieved"][0] == ["integration-doc", 1]
    assert (run_dir / "dataset.jsonl").read_bytes() == dataset_file.read_bytes()
    assert run_dir.parent == tmp_path / "runs"


class ConstantReranker:
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return [1.0] * len(texts)


class CrashingReranker:
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        raise RuntimeError("model crashed")


def test_a_reranked_run_is_saved_as_its_own_strategy_and_a_fallback_fails_the_question(
    session: Session, tmp_path: Path
) -> None:
    user, plan = _indexed_document(session)

    def run(folder: str, reranker: Reranker) -> tuple[Path, RunMetrics]:
        # A folder each: two runs in the same second would share a run directory name.
        dataset_file = tmp_path / folder / "reefs.jsonl"
        dataset_file.parent.mkdir()
        dataset_file.write_text(
            json.dumps(
                {
                    "id": "q-01",
                    "question": "What do coral reefs shelter?",
                    "reference_answer": "Fish.",
                    "category": "direct_fact",
                    "sources": [{"google_file_id": "integration-doc", "keywords": ["coral"]}],
                }
            )
            + "\n"
        )
        return execute_run(
            session,
            user.id,
            dataset_file,
            load_evaluation_dataset(dataset_file),
            plan,
            "hybrid_rerank",
            5,
            TopicProvider(),
            reranker=reranker,
        )

    run_dir, metrics = run("ok", ConstantReranker())
    _, fallback = run("crash", CrashingReranker())

    assert metrics.mrr == 1.0
    assert run_dir.name.endswith("-hybrid_rerank")
    assert json.loads((run_dir / "run.json").read_text())["strategy"] == "hybrid_rerank"
    # Scored as plain hybrid, it would look like the reranker worked.
    assert (fallback.mrr, fallback.failed) == (0.0, {"q-01": "RerankerFallbackError"})


class FailingTopicProvider(TopicProvider):
    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        raise RuntimeError("embedding service down")


def test_estimate_counts_only_documents_the_plan_has_not_indexed(session: Session) -> None:
    user, plan_a = _indexed_document(session)
    document = session.scalars(select(Document).where(Document.user_id == user.id)).one()
    document.content_hash = "integration-hash"
    session.add(
        DocumentContent(
            document_id=document.id,
            content=CONTENT,
            content_hash="integration-hash",
            extracted_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    session.flush()

    new_plan = estimate_indexing(
        session, user.id, PlanSpec("fixed_tokens", 100, 10, "text-embedding-3-small", 512)
    )

    words = len(CONTENT.split())
    assert (new_plan.plan_exists, new_plan.documents_total, new_plan.documents_to_index) == (
        False,
        1,
        1,
    )
    assert (new_plan.chunks, new_plan.tokens) == (1, round(words * 4 / 3))
    assert new_plan.cost_usd == pytest.approx(new_plan.tokens / 1_000_000 * 0.02)
    # The plan that already indexed this content version has nothing left to do.
    assert documents_needing_index(session, user.id, plan_a) == []


def test_indexing_a_plan_embeds_missing_documents_once_and_keeps_failures_pending(
    session: Session,
) -> None:
    user, _plan_a = _indexed_document(session)
    document = session.scalars(select(Document).where(Document.user_id == user.id)).one()
    document.content_hash = "integration-hash"
    session.add(
        DocumentContent(
            document_id=document.id,
            content=CONTENT,
            content_hash="integration-hash",
            extracted_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    session.flush()
    spec = PlanSpec("fixed_tokens", 100, 10, TopicProvider.model, TopicProvider.dimensions)
    plan = ensure_plan(session, spec)

    failures: list[bool] = []
    assert (
        index_plan(session, user.id, plan, FailingTopicProvider(), on_document=failures.append) == 1
    )
    assert failures == [True]
    assert len(documents_needing_index(session, user.id, plan)) == 1

    provider = CountingProvider()
    assert index_plan(session, user.id, plan, provider) == 0
    assert provider.calls == 1
    assert documents_needing_index(session, user.id, plan) == []
    # Nothing left: a second run makes no embedding calls.
    assert index_plan(session, user.id, plan, provider) == 0
    assert provider.calls == 1
    assert (plan.name, plan.is_active) == (
        "fixed-100-10--integration-test-model-3",
        False,
    )
