"""Plans described by a spec (chunking setup plus embedding model), created or reused by name."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.chunking import BASELINE_FIXED_CONFIGURATIONS
from app.services.document_processing.processing_plans import (
    DEFAULT_HEADING_AWARE_MAX_TOKENS,
    FIXED_TOKENS_METHOD,
    HEADING_AWARE_METHOD,
    NAME_MAX_LENGTH,
    ProcessingPlanError,
    activate_processing_plan,
    create_chunking_method,
    create_embedding_method,
    create_processing_plan,
    find_by_name,
    validate_embedding_method,
)


@dataclass(frozen=True)
class DefaultProcessingPlan:
    plan: ProcessingPlan
    chunking_method: ChunkingMethod
    embedding_method: EmbeddingMethod
    created: tuple[str, ...]
    replaced_plan_name: str | None


@dataclass(frozen=True)
class PlanSpec:
    """A chunking setup plus an embedding model; names follow the plans made so far."""

    method: Literal["heading_aware", "fixed_tokens"]
    chunk_size: int
    chunk_overlap: int | None  # fixed-token chunking only
    model: str
    dimensions: int

    @property
    def chunking_name(self) -> str:
        if self.method == HEADING_AWARE_METHOD:
            return f"heading-aware-{self.chunk_size}"
        return f"fixed-{self.chunk_size}-{self.chunk_overlap or 0}"

    @property
    def embedding_name(self) -> str:
        return f"{self.model}-{self.dimensions}"

    @property
    def plan_name(self) -> str:
        return f"{self.chunking_name}--{self.embedding_name}"


def find_plan(session: Session, spec: PlanSpec) -> ProcessingPlan | None:
    return find_by_name(session, ProcessingPlan, spec.plan_name)


def ensure_plan(session: Session, spec: PlanSpec) -> ProcessingPlan:
    """Create or reuse the methods and the (inactive) plan this spec describes."""
    plan, _chunking_method, _embedding_method, _created = _ensure_rows(session, spec)
    return plan


def ensure_default_processing_plan(
    session: Session, *, embedding_model: str, embedding_dimensions: int
) -> DefaultProcessingPlan:
    """Create or reuse the heading-aware default plan for the configured embeddings."""
    spec = PlanSpec(
        HEADING_AWARE_METHOD,
        DEFAULT_HEADING_AWARE_MAX_TOKENS,
        None,
        embedding_model,
        embedding_dimensions,
    )
    validate_embedding_method(
        name=spec.embedding_name, model=embedding_model, dimensions=embedding_dimensions
    )
    if len(spec.plan_name) > NAME_MAX_LENGTH:
        raise ProcessingPlanError("Embedding model name is too long for a processing plan name")

    plan, chunking_method, embedding_method, created = _ensure_rows(session, spec)

    active_plan = session.scalar(select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True)))
    replaced_plan_name = None
    if active_plan is None or active_plan.id != plan.id:
        replaced_plan_name = active_plan.name if active_plan is not None else None
        plan = activate_processing_plan(session, plan.id)

    return DefaultProcessingPlan(
        plan=plan,
        chunking_method=chunking_method,
        embedding_method=embedding_method,
        created=created,
        replaced_plan_name=replaced_plan_name,
    )


def _ensure_rows(
    session: Session, spec: PlanSpec
) -> tuple[ProcessingPlan, ChunkingMethod, EmbeddingMethod, tuple[str, ...]]:
    """Find or create the spec's chunking method, embedding method and plan.

    Returns them with the names of the rows it had to create. Refuses a same-named row
    with other settings rather than mixing the two.
    """
    created: list[str] = []
    overlap = spec.chunk_overlap if spec.method == FIXED_TOKENS_METHOD else None
    chunking_method = find_by_name(session, ChunkingMethod, spec.chunking_name)
    if chunking_method is None:
        chunking_method = create_chunking_method(
            session,
            name=spec.chunking_name,
            method=spec.method,
            chunk_size=spec.chunk_size,
            chunk_overlap=overlap,
        )
        created.append("chunking method")
    elif (chunking_method.method, chunking_method.chunk_size, chunking_method.chunk_overlap) != (
        spec.method,
        spec.chunk_size,
        overlap,
    ):
        raise ProcessingPlanError(f"Chunking method {spec.chunking_name!r} has different settings")

    embedding_method = find_by_name(session, EmbeddingMethod, spec.embedding_name)
    if embedding_method is None:
        embedding_method = create_embedding_method(
            session, name=spec.embedding_name, model=spec.model, dimensions=spec.dimensions
        )
        created.append("embedding method")
    elif (embedding_method.model, embedding_method.dimensions) != (spec.model, spec.dimensions):
        raise ProcessingPlanError(
            f"Embedding method {spec.embedding_name!r} has different settings"
        )

    plan = find_plan(session, spec)
    if plan is None:
        plan = create_processing_plan(
            session,
            name=spec.plan_name,
            chunking_method_id=chunking_method.id,
            embedding_method_id=embedding_method.id,
        )
        created.append("processing plan")
    elif (plan.chunking_method_id, plan.embedding_method_id) != (
        chunking_method.id,
        embedding_method.id,
    ):
        raise ProcessingPlanError(f"Processing plan {spec.plan_name!r} uses different methods")
    return plan, chunking_method, embedding_method, tuple(created)


def ensure_fixed_baseline_plan(
    session: Session, baseline: str, embedding_method: EmbeddingMethod
) -> ProcessingPlan:
    """Create or reuse an inactive fixed-token plan that shares the given embeddings."""
    configuration = BASELINE_FIXED_CONFIGURATIONS.get(baseline)
    if configuration is None:
        raise ProcessingPlanError(f"Unknown baseline chunking configuration: {baseline}")
    chunk_size, chunk_overlap = configuration
    return ensure_plan(
        session,
        PlanSpec(
            FIXED_TOKENS_METHOD,
            chunk_size,
            chunk_overlap,
            embedding_method.model,
            embedding_method.dimensions,
        ),
    )
