from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies.google import require_google_connection
from app.core.config import get_settings
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.services.evaluation.run_store import (
    RunMetrics,
    RunPlan,
    RunRecord,
    list_datasets,
    list_runs,
    load_run,
    load_run_questions,
)


class DatasetResponse(BaseModel):
    name: str
    questions: int | None
    sha256: str | None
    error: str | None


class PlanResponse(BaseModel):
    id: UUID
    name: str
    is_active: bool
    chunking_name: str
    chunking_method: str
    chunk_size: int | None
    chunk_overlap: int | None
    embedding_model: str
    embedding_dimensions: int
    indexed_documents: int
    total_documents: int


class RunSummaryResponse(BaseModel):
    id: str
    dataset_name: str
    dataset_sha256: str
    plan: RunPlan
    strategy: str
    top_k: int
    started_at: datetime
    finished_at: datetime
    metrics: RunMetrics


class RetrievedChunkResponse(BaseModel):
    google_file_id: str
    chunk_number: int | None


class RunQuestionResponse(BaseModel):
    id: str
    question: str | None  # None when the run's dataset copy is missing or unreadable
    category: str | None
    expected_file_ids: list[str]
    rank: int | None
    error: str | None
    retrieved: list[RetrievedChunkResponse]


class RunDetailResponse(RunSummaryResponse):
    questions: list[RunQuestionResponse]
    document_titles: dict[str, str]  # google_file_id -> title, for every Doc the run names


evaluations_router = APIRouter(prefix="/evals")


def _summary(run_id: str, record: RunRecord) -> RunSummaryResponse:
    return RunSummaryResponse(
        id=run_id,
        dataset_name=record.dataset.name,
        dataset_sha256=record.dataset.sha256,
        plan=record.processing_plan,
        strategy=record.strategy,
        top_k=record.top_k,
        started_at=record.started_at,
        finished_at=record.finished_at,
        metrics=record.metrics,
    )


@evaluations_router.get(
    "/datasets", response_model=list[DatasetResponse], summary="List evaluation datasets"
)
def get_datasets(
    _connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[DatasetResponse]:
    return [
        DatasetResponse(
            name=dataset.name,
            questions=dataset.questions,
            sha256=dataset.sha256,
            error=dataset.error,
        )
        for dataset in list_datasets(get_settings().evals_dir)
    ]


@evaluations_router.get(
    "/plans",
    response_model=list[PlanResponse],
    summary="List processing plans and how many documents each has indexed",
)
def get_plans(
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[PlanResponse]:
    indexed = {
        plan_id: count
        for plan_id, count in session.execute(
            select(DocumentChunkSet.processing_plan_id, func.count(DocumentChunkSet.id))
            .join(Document, DocumentChunkSet.document_id == Document.id)
            .where(
                Document.user_id == connection.user_id,
                DocumentChunkSet.status == "ready",
                # Only the current content version counts as indexed.
                DocumentChunkSet.content_hash == Document.content_hash,
            )
            .group_by(DocumentChunkSet.processing_plan_id)
        )
    }
    total = session.scalar(
        select(func.count(Document.id)).where(Document.user_id == connection.user_id)
    )
    plans = session.scalars(select(ProcessingPlan).order_by(ProcessingPlan.name))
    return [
        PlanResponse(
            id=plan.id,
            name=plan.name,
            is_active=plan.is_active,
            chunking_name=plan.chunking_method.name,
            chunking_method=plan.chunking_method.method,
            chunk_size=plan.chunking_method.chunk_size,
            chunk_overlap=plan.chunking_method.chunk_overlap,
            embedding_model=plan.embedding_method.model,
            embedding_dimensions=plan.embedding_method.dimensions,
            indexed_documents=indexed.get(plan.id, 0),
            total_documents=total or 0,
        )
        for plan in plans
    ]


@evaluations_router.get(
    "/runs", response_model=list[RunSummaryResponse], summary="List saved evaluation runs"
)
def get_runs(
    _connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> list[RunSummaryResponse]:
    return [_summary(run_id, record) for run_id, record in list_runs(get_settings().evals_dir)]


@evaluations_router.get(
    "/runs/{run_id}",
    response_model=RunDetailResponse,
    summary="Return one evaluation run with per-question ranks",
)
def get_run(
    run_id: str,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> RunDetailResponse:
    evals_dir = get_settings().evals_dir
    record = load_run(evals_dir, run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Evaluation run was not found")
    questions = load_run_questions(evals_dir, run_id)
    file_ids = {file_id for result in record.results for file_id, _ in result.retrieved} | {
        source.google_file_id for question in questions.values() for source in question.sources
    }
    titles = {
        file_id: title
        for file_id, title in session.execute(
            select(Document.google_file_id, Document.title).where(
                Document.user_id == connection.user_id, Document.google_file_id.in_(file_ids)
            )
        )
    }
    return RunDetailResponse(
        **_summary(run_id, record).model_dump(),
        questions=[
            RunQuestionResponse(
                id=result.id,
                question=question.question if (question := questions.get(result.id)) else None,
                category=question.category if question else None,
                expected_file_ids=[s.google_file_id for s in question.sources] if question else [],
                rank=result.rank,
                error=result.error,
                retrieved=[
                    RetrievedChunkResponse(google_file_id=file_id, chunk_number=chunk_number)
                    for file_id, chunk_number in result.retrieved
                ],
            )
            for result in record.results
        ],
        document_titles=titles,
    )
