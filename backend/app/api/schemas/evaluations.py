"""Request and response models for the evaluations API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.services.document_processing.plan_indexing import EMBEDDING_MODELS
from app.services.document_processing.processing_plans import PlanSpec
from app.services.evaluation.execution import MAX_TOP_K, Strategy
from app.services.evaluation.run_store import (
    RunMetrics,
    RunPlan,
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
