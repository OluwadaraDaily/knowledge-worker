"""Run a dataset against one plan and strategy, and save the run; shared by the CLI and API."""

import json
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.document import Document
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.evaluation.datasets import EvaluationDataset
from app.services.evaluation.metrics import RunMetrics, calculate_metrics
from app.services.evaluation.runner import RetrievedChunk, run_questions
from app.services.retrieval.hybrid_retrieval import HybridSearchResult, Reranker, search_hybrid
from app.services.retrieval.keyword_retrieval import KeywordSearchResult, search_by_keyword
from app.services.retrieval.vector_retrieval import VectorSearchResult, search_by_vector

Strategy = Literal["vector", "keyword", "hybrid", "hybrid_rerank"]
STRATEGIES: tuple[Strategy, ...] = get_args(Strategy)
MAX_TOP_K = 50
# Far above chat's limit, so a slow CPU doesn't fail questions; a run measures quality, not speed.
EVAL_RERANK_TIMEOUT_SECONDS = 30.0


class RerankerFallbackError(RuntimeError):
    """The reranker failed and hybrid fell back to RRF, so the question can't count as reranked."""


def searcher(
    session: Session,
    user_id: UUID,
    plan: ProcessingPlan,
    provider: EmbeddingProvider | None,
    strategy: Strategy,
    top_k: int,
    reranker: Reranker | None = None,
) -> Callable[[str], Sequence[RetrievedChunk]]:
    file_ids = {
        document_id: file_id
        for document_id, file_id in session.execute(
            select(Document.id, Document.google_file_id).where(Document.user_id == user_id)
        )
    }

    def search(query: str) -> Sequence[RetrievedChunk]:
        results: Sequence[KeywordSearchResult | VectorSearchResult | HybridSearchResult]
        if strategy == "keyword":
            results = search_by_keyword(session, user_id, query, plan, top_k=top_k)
        elif strategy == "vector":
            assert provider is not None
            results = search_by_vector(session, user_id, query, plan, provider, top_k=top_k)
        else:
            assert provider is not None
            rerank = reranker if strategy == "hybrid_rerank" else None
            assert strategy == "hybrid" or rerank is not None
            hybrid = search_hybrid(
                session,
                user_id,
                query,
                plan,
                provider,
                top_k=top_k,
                reranker=rerank,
                rerank_timeout=EVAL_RERANK_TIMEOUT_SECONDS,
            )
            if rerank is not None and hybrid and hybrid[0].rerank_score is None:
                raise RerankerFallbackError
            results = hybrid
        return [RetrievedChunk(file_ids[r.document_id], r.chunk_number, r.content) for r in results]

    return search


def execute_run(
    session: Session,
    user_id: UUID,
    dataset_path: Path,
    dataset: EvaluationDataset,
    plan: ProcessingPlan,
    strategy: Strategy,
    top_k: int,
    provider: EmbeddingProvider | None,
    *,
    on_question: Callable[[], None] = lambda: None,
    reranker: Reranker | None = None,
) -> tuple[Path, RunMetrics]:
    """Ask every question, then save run.json and a copy of the exact dataset used."""
    started_at = datetime.now(UTC)
    search = searcher(session, user_id, plan, provider, strategy, top_k, reranker)

    def search_and_report(query: str) -> Sequence[RetrievedChunk]:
        try:
            return search(query)
        finally:
            on_question()

    results = run_questions(dataset, search_and_report)
    finished_at = datetime.now(UTC)
    metrics = calculate_metrics(results, top_k)

    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    chunking = plan.chunking_method.name
    run_dir = dataset_path.parent / "runs" / f"{stamp}-{dataset.name}-{chunking}-{strategy}"
    run_dir.mkdir(parents=True, exist_ok=False)
    # The copy keeps the exact questions this run used; re-run by passing it as the dataset.
    (run_dir / "dataset.jsonl").write_bytes(dataset_path.read_bytes())
    record = {
        "dataset": {"name": dataset.name, "sha256": dataset.sha256},
        "processing_plan": {
            "id": str(plan.id),
            "name": plan.name,
            "chunking_name": chunking,
            "chunking_method": plan.chunking_method.method,
            "chunk_size": plan.chunking_method.chunk_size,
            "chunk_overlap": plan.chunking_method.chunk_overlap,
            "embedding_model": plan.embedding_method.model,
            "embedding_dimensions": plan.embedding_method.dimensions,
        },
        "strategy": strategy,
        "top_k": top_k,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "metrics": asdict(metrics),
        "results": [asdict(result) for result in results],
    }
    (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return run_dir, metrics
