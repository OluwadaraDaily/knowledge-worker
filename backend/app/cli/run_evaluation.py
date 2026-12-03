"""Run an evaluation dataset against one processing plan and retrieval strategy."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.db.models.document import Document
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.user import User
from app.db.session import get_engine
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.evaluation.datasets import EvaluationDatasetError, load_evaluation_dataset
from app.services.evaluation.metrics import calculate_metrics
from app.services.evaluation.runner import RetrievedChunk, run_questions
from app.services.retrieval.hybrid_retrieval import HybridSearchResult, search_hybrid
from app.services.retrieval.keyword_retrieval import KeywordSearchResult, search_by_keyword
from app.services.retrieval.vector_retrieval import VectorSearchResult, search_by_vector

STRATEGIES = ("vector", "keyword", "hybrid")


class RunError(Exception):
    pass


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[], EmbeddingProvider] = get_embedding_provider,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.run_evaluation")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--strategy", choices=STRATEGIES, required=True)
    parser.add_argument("--plan", help="processing plan name (default: the active plan)")
    parser.add_argument("--top-k", type=int, default=10, choices=range(1, 51), metavar="1-50")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)

    try:
        dataset = load_evaluation_dataset(args.dataset)
    except EvaluationDatasetError as error:
        stderr.write(f"Invalid dataset: {error}\n")
        return 1

    started_at = datetime.now(UTC)
    try:
        with (session_factory or _default_session)() as session:
            plan = _plan(session, args.plan)
            user_id = _single_user_id(session)
            provider = None if args.strategy == "keyword" else _provider(provider_factory)
            file_ids = _file_ids_by_document(session, user_id)
            search = _searcher(
                session, user_id, plan, provider, args.strategy, args.top_k, file_ids
            )
            results = run_questions(dataset, search)
            config = {
                "processing_plan": {
                    "id": str(plan.id),
                    "name": plan.name,
                    "chunking_name": plan.chunking_method.name,
                    "chunking_method": plan.chunking_method.method,
                    "chunk_size": plan.chunking_method.chunk_size,
                    "chunk_overlap": plan.chunking_method.chunk_overlap,
                    "embedding_model": plan.embedding_method.model,
                    "embedding_dimensions": plan.embedding_method.dimensions,
                },
                "strategy": args.strategy,
                "top_k": args.top_k,
            }
    except (RunError, RuntimeError) as error:
        stderr.write(f"Could not run the evaluation: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not run the evaluation: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1
    finished_at = datetime.now(UTC)

    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    chunking = config["processing_plan"]["chunking_name"]
    run_dir = args.dataset.parent / "runs" / f"{stamp}-{dataset.name}-{chunking}-{args.strategy}"
    run_dir.mkdir(parents=True, exist_ok=False)
    # The copy keeps the exact questions this run used; re-run by passing it as the dataset.
    (run_dir / "dataset.jsonl").write_bytes(args.dataset.read_bytes())
    metrics = calculate_metrics(results, args.top_k)
    record = {
        "dataset": {"name": dataset.name, "sha256": dataset.sha256},
        **config,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "metrics": asdict(metrics),
        "results": [asdict(result) for result in results],
    }
    (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    hits = ", ".join(f"Hit@{k} {value:.2f}" for k, value in metrics.hit_at.items())
    lines = [f"{metrics.questions} questions: {hits}, MRR {metrics.mrr:.3f}"]
    if metrics.not_found:
        lines.append(f"Not found in the top {args.top_k}: {', '.join(metrics.not_found)}")
    if metrics.failed:
        lines.append(
            "Failed: " + ", ".join(f"{id} ({error})" for id, error in metrics.failed.items())
        )
    stdout.write("\n".join([*lines, f"Saved {run_dir}"]) + "\n")
    return 0


def _plan(session: Session, name: str | None) -> ProcessingPlan:
    condition = ProcessingPlan.name == name if name else ProcessingPlan.is_active.is_(True)
    plan = session.scalar(select(ProcessingPlan).where(condition))
    if plan is None:
        raise RunError(f"no processing plan named {name}" if name else "no active processing plan")
    return plan


def _single_user_id(session: Session) -> UUID:
    user_ids = session.scalars(select(User.id)).all()
    if len(user_ids) != 1:
        raise RunError(f"expected one local user, found {len(user_ids)}")
    return user_ids[0]


def _provider(factory: Callable[[], EmbeddingProvider]) -> EmbeddingProvider:
    try:
        return factory()
    except HTTPException:
        raise RunError("the embedding provider is not configured; set OPENAI_API_KEY") from None


def _file_ids_by_document(session: Session, user_id: UUID) -> dict[UUID, str]:
    rows = session.execute(
        select(Document.id, Document.google_file_id).where(Document.user_id == user_id)
    )
    return {document_id: file_id for document_id, file_id in rows}


def _searcher(
    session: Session,
    user_id: UUID,
    plan: ProcessingPlan,
    provider: EmbeddingProvider | None,
    strategy: str,
    top_k: int,
    file_ids: dict[UUID, str],
) -> Callable[[str], Sequence[RetrievedChunk]]:
    def search(query: str) -> Sequence[RetrievedChunk]:
        results: Sequence[KeywordSearchResult | VectorSearchResult | HybridSearchResult]
        if strategy == "keyword":
            results = search_by_keyword(session, user_id, query, plan, top_k=top_k)
        elif strategy == "vector":
            assert provider is not None
            results = search_by_vector(session, user_id, query, plan, provider, top_k=top_k)
        else:
            assert provider is not None
            results = search_hybrid(session, user_id, query, plan, provider, top_k=top_k)
        return [RetrievedChunk(file_ids[r.document_id], r.chunk_number, r.content) for r in results]

    return search


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
