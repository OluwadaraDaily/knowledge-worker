"""Evaluation and plan-indexing work run after the API request that started it returns."""

import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_engine
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_indexing import index_plan
from app.services.evaluation.datasets import EvaluationDataset
from app.services.evaluation.execution import Strategy, execute_run
from app.services.evaluation.jobs import fail_job, finish_job, record_progress
from app.services.retrieval.hybrid_retrieval import Reranker

logger = logging.getLogger(__name__)


def run_evaluation_job(
    job_id: str,
    user_id: UUID,
    path: Path,
    dataset: EvaluationDataset,
    plan_id: UUID,
    strategy: Strategy,
    top_k: int,
    provider: EmbeddingProvider | None,
    reranker: Reranker | None = None,
) -> None:
    """Run with its own session (the request's is closed) and record the outcome."""
    try:
        with Session(get_engine()) as session:
            plan = session.get(ProcessingPlan, plan_id)
            if plan is None:
                fail_job(job_id, "The processing plan no longer exists.")
                return
            run_dir, _metrics = execute_run(
                session,
                user_id,
                path,
                dataset,
                plan,
                strategy,
                top_k,
                provider,
                on_question=lambda: record_progress(job_id),
                reranker=reranker,
            )
    except Exception:
        # Failed questions are recorded inside the run; reaching here means nothing was saved.
        logger.exception("Evaluation job %s failed", job_id)
        fail_job(job_id, "The evaluation could not be completed. Check the backend log.")
        return
    finish_job(job_id, run_dir.name)
    logger.info("Evaluation job %s saved run %s", job_id, run_dir.name)


def index_plan_job(job_id: str, user_id: UUID, plan_id: UUID, provider: EmbeddingProvider) -> None:
    """Index with its own session (the request's is closed) and record the outcome."""
    try:
        with Session(get_engine()) as session:
            plan = session.get(ProcessingPlan, plan_id)
            if plan is None:
                fail_job(job_id, "The processing plan no longer exists.")
                return
            index_plan(
                session,
                user_id,
                plan,
                provider,
                on_document=lambda failed: record_progress(job_id, failed=failed),
            )
    except Exception:
        # Per-document failures are counted inside; reaching here means the run stopped.
        logger.exception("Indexing job %s failed", job_id)
        fail_job(job_id, "Indexing stopped before it finished. Check the backend log.")
        return
    finish_job(job_id, str(plan_id))
