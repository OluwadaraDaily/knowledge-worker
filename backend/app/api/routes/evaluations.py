import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import configured_openai_api_key
from app.api.dependencies.google import require_google_connection
from app.core.config import get_settings
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_engine, get_session
from app.integrations.openai.embeddings import OpenAIEmbeddingProvider
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_indexing import (
    EMBEDDING_MODELS,
    documents_needing_index,
    estimate_indexing,
    index_plan,
)
from app.services.document_processing.processing_plans import (
    PlanSpec,
    ProcessingPlanError,
    ensure_plan,
    find_plan,
)
from app.services.evaluation.datasets import (
    EvaluationDataset,
    EvaluationDatasetError,
    load_evaluation_dataset,
)
from app.services.evaluation.execution import MAX_TOP_K, Strategy, execute_run
from app.services.evaluation.jobs import (
    Job,
    JobAlreadyRunningError,
    active_job,
    fail_job,
    finish_job,
    get_job,
    record_progress,
    start_job,
)
from app.services.evaluation.run_store import (
    RunMetrics,
    RunPlan,
    RunRecord,
    dataset_path,
    list_datasets,
    list_runs,
    load_run,
    load_run_questions,
)
from app.services.synchronization.full_sync import find_live_sync_run

logger = logging.getLogger(__name__)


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


class StartRunRequest(BaseModel):
    dataset: str = Field(min_length=1, max_length=200)
    plan_id: UUID
    strategy: Strategy
    top_k: int = Field(default=10, ge=1, le=MAX_TOP_K)


class JobResponse(BaseModel):
    id: str
    kind: Literal["evaluation", "indexing"]
    status: Literal["running", "completed", "failed"]
    label: str
    total: int
    done: int
    failed: int
    result_id: str | None
    error: str | None


def _job_response(job: Job) -> JobResponse:
    return JobResponse.model_validate(job, from_attributes=True)


def _run_in_background(
    job_id: str,
    user_id: UUID,
    path: Path,
    dataset: EvaluationDataset,
    plan_id: UUID,
    strategy: Strategy,
    top_k: int,
    provider: EmbeddingProvider | None,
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
            )
    except Exception:
        # Failed questions are recorded inside the run; reaching here means nothing was saved.
        logger.exception("Evaluation job %s failed", job_id)
        fail_job(job_id, "The evaluation could not be completed. Check the backend log.")
        return
    finish_job(job_id, run_dir.name)
    logger.info("Evaluation job %s saved run %s", job_id, run_dir.name)


@evaluations_router.post(
    "/runs",
    response_model=JobResponse,
    status_code=202,
    summary="Start an evaluation run in the background",
)
def start_run(
    request: StartRunRequest,
    background_tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> JobResponse:
    path = dataset_path(get_settings().evals_dir, request.dataset)
    if path is None:
        raise HTTPException(status_code=404, detail="Question set was not found")
    try:
        dataset = load_evaluation_dataset(path)
    except EvaluationDatasetError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    plan = session.get(ProcessingPlan, request.plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Processing plan was not found")
    provider: EmbeddingProvider | None = None
    if request.strategy != "keyword":
        api_key = configured_openai_api_key()
        if api_key is None:
            raise HTTPException(status_code=503, detail="Embedding provider is not configured")
        # Questions must be embedded like the plan's chunks, not with the .env default.
        method = plan.embedding_method
        provider = OpenAIEmbeddingProvider(
            api_key, model=method.model, dimensions=method.dimensions
        )
    try:
        job = start_job("evaluation", dataset.name, len(dataset.questions))
    except JobAlreadyRunningError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    # shortcut: in-process background task; see the note in evaluation/jobs.py.
    background_tasks.add_task(
        _run_in_background,
        job.id,
        connection.user_id,
        path,
        dataset,
        request.plan_id,
        request.strategy,
        request.top_k,
        provider,
    )
    return _job_response(job)


@evaluations_router.get(
    "/jobs/active",
    response_model=JobResponse,
    summary="Return the evaluation or indexing job running now",
)
def get_active_job(
    _connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> JobResponse:
    job = active_job()
    if job is None:
        raise HTTPException(status_code=404, detail="Nothing is running")
    return _job_response(job)


@evaluations_router.get(
    "/jobs/{job_id}",
    response_model=JobResponse,
    summary="Return the progress of a job started from the API",
)
def get_job_progress(
    job_id: str,
    _connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> JobResponse:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job was not found")
    return _job_response(job)


class PlanSpecRequest(BaseModel):
    method: Literal["heading_aware", "fixed_tokens"]
    chunk_size: int = Field(ge=100, le=2000)
    chunk_overlap: int = Field(default=0, ge=0)  # fixed-token chunking only
    model: Literal["text-embedding-3-small", "text-embedding-3-large"]
    dimensions: int

    @model_validator(mode="after")
    def _supported(self) -> "PlanSpecRequest":
        if self.method == "fixed_tokens" and self.chunk_overlap * 2 > self.chunk_size:
            raise ValueError("Overlap can be at most half the chunk size")
        supported = EMBEDDING_MODELS[self.model][1]
        if self.dimensions not in supported:
            choices = ", ".join(str(dimensions) for dimensions in supported)
            raise ValueError(f"{self.model} supports {choices} dimensions")
        return self

    def spec(self) -> PlanSpec:
        overlap = self.chunk_overlap if self.method == "fixed_tokens" else None
        return PlanSpec(self.method, self.chunk_size, overlap, self.model, self.dimensions)


class IndexingEstimateResponse(BaseModel):
    plan_name: str
    plan_exists: bool
    documents_total: int
    documents_to_index: int
    chunks: int
    tokens: int
    cost_usd: float


@evaluations_router.post(
    "/plans/estimate",
    response_model=IndexingEstimateResponse,
    summary="Estimate what indexing a plan would embed and cost, without calling OpenAI",
)
def estimate_plan(
    request: PlanSpecRequest,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> IndexingEstimateResponse:
    spec = request.spec()
    estimate = estimate_indexing(session, connection.user_id, spec)
    return IndexingEstimateResponse(
        plan_name=spec.plan_name,
        plan_exists=estimate.plan_exists,
        documents_total=estimate.documents_total,
        documents_to_index=estimate.documents_to_index,
        chunks=estimate.chunks,
        tokens=estimate.tokens,
        cost_usd=estimate.cost_usd,
    )


def _index_in_background(
    job_id: str, user_id: UUID, plan_id: UUID, provider: EmbeddingProvider
) -> None:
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


@evaluations_router.post(
    "/plans",
    response_model=JobResponse,
    status_code=202,
    summary="Create or reuse a processing plan and index its missing documents",
)
def index_new_plan(
    request: PlanSpecRequest,
    background_tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    connection: Annotated[GoogleConnection, Depends(require_google_connection)],
) -> JobResponse:
    api_key = configured_openai_api_key()
    if api_key is None:
        raise HTTPException(status_code=503, detail="Embedding provider is not configured")
    if find_live_sync_run(session, connection.user_id) is not None:
        raise HTTPException(
            status_code=409, detail="Wait for the running sync to finish, then index the plan"
        )
    spec = request.spec()
    pending = len(documents_needing_index(session, connection.user_id, find_plan(session, spec)))
    try:
        job = start_job("indexing", spec.plan_name, pending)
    except JobAlreadyRunningError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    try:
        plan = ensure_plan(session, spec)
    except ProcessingPlanError as error:
        # A same-named method with other settings: refuse rather than mix the two.
        fail_job(job.id, str(error))
        raise HTTPException(status_code=409, detail=str(error)) from error
    provider = OpenAIEmbeddingProvider(api_key, model=spec.model, dimensions=spec.dimensions)
    # shortcut: in-process background task; see the note in evaluation/jobs.py.
    background_tasks.add_task(_index_in_background, job.id, connection.user_id, plan.id, provider)
    return _job_response(job)
