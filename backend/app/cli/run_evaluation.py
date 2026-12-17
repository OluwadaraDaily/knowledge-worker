"""Run an evaluation dataset against one processing plan and retrieval strategy."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import embedding_provider_for
from app.api.dependencies.reranking import get_cross_encoder
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.user import User
from app.db.session import get_engine
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.evaluation.datasets import EvaluationDatasetError, load_evaluation_dataset
from app.services.evaluation.execution import MAX_TOP_K, STRATEGIES, execute_run
from app.services.retrieval.hybrid_retrieval import Reranker


class RunError(Exception):
    pass


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[EmbeddingMethod], EmbeddingProvider | None] = (
        lambda method: embedding_provider_for(method.model, method.dimensions)
    ),
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
    reranker_factory: Callable[[], Reranker] = get_cross_encoder,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.run_evaluation")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--strategy", choices=STRATEGIES, required=True)
    parser.add_argument("--plan", help="processing plan name (default: the active plan)")
    parser.add_argument(
        "--top-k", type=int, default=10, choices=range(1, MAX_TOP_K + 1), metavar=f"1-{MAX_TOP_K}"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)

    try:
        dataset = load_evaluation_dataset(args.dataset)
    except EvaluationDatasetError as error:
        stderr.write(f"Invalid dataset: {error}\n")
        return 1

    try:
        with (session_factory or _default_session)() as session:
            plan = _plan(session, args.plan)
            user_id = _single_user_id(session)
            provider = None if args.strategy == "keyword" else _provider(provider_factory, plan)
            reranker = _reranker(reranker_factory) if args.strategy == "hybrid_rerank" else None
            run_dir, metrics = execute_run(
                session,
                user_id,
                args.dataset,
                dataset,
                plan,
                args.strategy,
                args.top_k,
                provider,
                reranker=reranker,
            )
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

    hits = ", ".join(f"Hit@{k} {value:.2f}" for k, value in metrics.hit_at.items())
    lines = [f"{metrics.questions} questions: {hits}, MRR {metrics.mrr:.3f}"]
    if metrics.latency_p50_ms is not None:
        lines.append(
            f"Search time: p50 {metrics.latency_p50_ms} ms, p95 {metrics.latency_p95_ms} ms"
        )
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


def _provider(
    factory: Callable[[EmbeddingMethod], EmbeddingProvider | None], plan: ProcessingPlan
) -> EmbeddingProvider:
    # Questions must be embedded like the plan's chunks, not with the .env default.
    provider = factory(plan.embedding_method)
    if provider is None:
        raise RunError("the embedding provider is not configured; set OPENAI_API_KEY")
    return provider


def _default_session() -> Session:
    return Session(get_engine())


def _reranker(factory: Callable[[], Reranker]) -> Reranker:
    try:
        return factory()  # the first load downloads the model
    except Exception as error:
        raise RunError(f"could not load the reranker model ({type(error).__name__})") from error


if __name__ == "__main__":
    raise SystemExit(main())
