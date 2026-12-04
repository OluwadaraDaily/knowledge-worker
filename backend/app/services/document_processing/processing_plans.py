from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_state import SyncState
from app.services.document_processing.chunking import BASELINE_FIXED_CONFIGURATIONS

HEADING_AWARE_METHOD: Literal["heading_aware"] = "heading_aware"
FIXED_TOKENS_METHOD: Literal["fixed_tokens"] = "fixed_tokens"
DEFAULT_HEADING_AWARE_MAX_TOKENS = 800
NAME_MAX_LENGTH = 100


class ProcessingPlanError(ValueError):
    """Raised when a processing method or plan is invalid or unavailable."""


@dataclass(frozen=True)
class DefaultProcessingPlan:
    plan: ProcessingPlan
    chunking_method: ChunkingMethod
    embedding_method: EmbeddingMethod
    created: tuple[str, ...]
    replaced_plan_name: str | None


def validate_chunking_method(
    *,
    name: str,
    method: str,
    chunk_size: int | None,
    chunk_overlap: int | None,
) -> None:
    if not name.strip() or not method.strip():
        raise ProcessingPlanError("Chunking method names and methods are required")
    if chunk_size is not None and chunk_size <= 0:
        raise ProcessingPlanError("Chunk size must be positive")
    if chunk_overlap is not None and chunk_overlap < 0:
        raise ProcessingPlanError("Chunk overlap must not be negative")
    if chunk_size is not None and chunk_overlap is not None and chunk_overlap >= chunk_size:
        raise ProcessingPlanError("Chunk overlap must be smaller than chunk size")


def validate_embedding_method(*, name: str, model: str, dimensions: int) -> None:
    if not name.strip() or not model.strip():
        raise ProcessingPlanError("Embedding method names and models are required")
    if dimensions <= 0:
        raise ProcessingPlanError("Embedding dimensions must be positive")


def validate_processing_plan(
    *, name: str, retrieval_settings: Mapping[str, object] | None = None
) -> None:
    if not name.strip():
        raise ProcessingPlanError("Processing plan names are required")
    if retrieval_settings is not None and not isinstance(retrieval_settings, Mapping):
        raise ProcessingPlanError("Retrieval settings must be an object")


def create_chunking_method(
    session: Session,
    *,
    name: str,
    method: str,
    chunk_size: int | None,
    chunk_overlap: int | None,
) -> ChunkingMethod:
    validate_chunking_method(
        name=name,
        method=method,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunking_method = ChunkingMethod(
        name=name,
        method=method,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    session.add(chunking_method)
    _commit(session)
    return chunking_method


def create_embedding_method(
    session: Session,
    *,
    name: str,
    model: str,
    dimensions: int,
) -> EmbeddingMethod:
    validate_embedding_method(name=name, model=model, dimensions=dimensions)
    embedding_method = EmbeddingMethod(name=name, model=model, dimensions=dimensions)
    session.add(embedding_method)
    _commit(session)
    return embedding_method


def create_processing_plan(
    session: Session,
    *,
    name: str,
    chunking_method_id: UUID,
    embedding_method_id: UUID,
    retrieval_settings: Mapping[str, object] | None = None,
    is_active: bool = False,
) -> ProcessingPlan:
    validate_processing_plan(name=name, retrieval_settings=retrieval_settings)
    if is_active:
        _deactivate_all(session)
    plan = ProcessingPlan(
        name=name,
        chunking_method_id=chunking_method_id,
        embedding_method_id=embedding_method_id,
        retrieval_settings=(dict(retrieval_settings) if retrieval_settings is not None else None),
        is_active=is_active,
    )
    session.add(plan)
    _commit(session)
    return plan


def get_active_processing_plan(session: Session) -> ProcessingPlan:
    plan = session.scalar(select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True)))
    if plan is None:
        raise ProcessingPlanError("No active processing plan is available")
    return plan


def activate_processing_plan(session: Session, plan_id: UUID) -> ProcessingPlan:
    plan = session.get(ProcessingPlan, plan_id)
    if plan is None:
        raise ProcessingPlanError("Processing plan was not found")
    _deactivate_all(session)
    plan.is_active = True
    _commit(session)
    return plan


def ensure_default_processing_plan(
    session: Session, *, embedding_model: str, embedding_dimensions: int
) -> DefaultProcessingPlan:
    """Create or reuse the heading-aware default plan for the configured embeddings."""
    chunking_name = f"heading-aware-{DEFAULT_HEADING_AWARE_MAX_TOKENS}"
    embedding_name = f"{embedding_model}-{embedding_dimensions}"
    plan_name = f"{chunking_name}--{embedding_name}"
    validate_embedding_method(
        name=embedding_name, model=embedding_model, dimensions=embedding_dimensions
    )
    if len(plan_name) > NAME_MAX_LENGTH:
        raise ProcessingPlanError("Embedding model name is too long for a processing plan name")

    created: list[str] = []
    chunking_method = _find_by_name(session, ChunkingMethod, chunking_name)
    if chunking_method is None:
        chunking_method = create_chunking_method(
            session,
            name=chunking_name,
            method=HEADING_AWARE_METHOD,
            chunk_size=DEFAULT_HEADING_AWARE_MAX_TOKENS,
            chunk_overlap=None,
        )
        created.append("chunking method")
    elif (
        chunking_method.method,
        chunking_method.chunk_size,
        chunking_method.chunk_overlap,
    ) != (HEADING_AWARE_METHOD, DEFAULT_HEADING_AWARE_MAX_TOKENS, None):
        raise ProcessingPlanError(f"Chunking method {chunking_name!r} has different settings")

    embedding_method = _find_by_name(session, EmbeddingMethod, embedding_name)
    if embedding_method is None:
        embedding_method = create_embedding_method(
            session, name=embedding_name, model=embedding_model, dimensions=embedding_dimensions
        )
        created.append("embedding method")
    elif (embedding_method.model, embedding_method.dimensions) != (
        embedding_model,
        embedding_dimensions,
    ):
        raise ProcessingPlanError(f"Embedding method {embedding_name!r} has different settings")

    plan = _find_by_name(session, ProcessingPlan, plan_name)
    if plan is None:
        plan = create_processing_plan(
            session,
            name=plan_name,
            chunking_method_id=chunking_method.id,
            embedding_method_id=embedding_method.id,
        )
        created.append("processing plan")
    elif (plan.chunking_method_id, plan.embedding_method_id) != (
        chunking_method.id,
        embedding_method.id,
    ):
        raise ProcessingPlanError(f"Processing plan {plan_name!r} uses different methods")

    active_plan = session.scalar(select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True)))
    replaced_plan_name = None
    if active_plan is None or active_plan.id != plan.id:
        replaced_plan_name = active_plan.name if active_plan is not None else None
        plan = activate_processing_plan(session, plan.id)

    return DefaultProcessingPlan(
        plan=plan,
        chunking_method=chunking_method,
        embedding_method=embedding_method,
        created=tuple(created),
        replaced_plan_name=replaced_plan_name,
    )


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
    return _find_by_name(session, ProcessingPlan, spec.plan_name)


def ensure_plan(session: Session, spec: PlanSpec) -> ProcessingPlan:
    """Create or reuse the methods and the (inactive) plan this spec describes."""
    overlap = spec.chunk_overlap if spec.method == FIXED_TOKENS_METHOD else None
    chunking_method = _find_by_name(session, ChunkingMethod, spec.chunking_name)
    if chunking_method is None:
        chunking_method = create_chunking_method(
            session,
            name=spec.chunking_name,
            method=spec.method,
            chunk_size=spec.chunk_size,
            chunk_overlap=overlap,
        )
    elif (chunking_method.method, chunking_method.chunk_size, chunking_method.chunk_overlap) != (
        spec.method,
        spec.chunk_size,
        overlap,
    ):
        raise ProcessingPlanError(f"Chunking method {spec.chunking_name!r} has different settings")

    embedding_method = _find_by_name(session, EmbeddingMethod, spec.embedding_name)
    if embedding_method is None:
        embedding_method = create_embedding_method(
            session, name=spec.embedding_name, model=spec.model, dimensions=spec.dimensions
        )
    elif (embedding_method.model, embedding_method.dimensions) != (spec.model, spec.dimensions):
        raise ProcessingPlanError(
            f"Embedding method {spec.embedding_name!r} has different settings"
        )

    plan = find_plan(session, spec)
    if plan is None:
        return create_processing_plan(
            session,
            name=spec.plan_name,
            chunking_method_id=chunking_method.id,
            embedding_method_id=embedding_method.id,
        )
    if (plan.chunking_method_id, plan.embedding_method_id) != (
        chunking_method.id,
        embedding_method.id,
    ):
        raise ProcessingPlanError(f"Processing plan {spec.plan_name!r} uses different methods")
    return plan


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


def _find_by_name[NamedModel: (ChunkingMethod, EmbeddingMethod, ProcessingPlan)](
    session: Session, model: type[NamedModel], name: str
) -> NamedModel | None:
    return session.scalar(select(model).where(model.name == name))


def _deactivate_all(session: Session) -> None:
    for plan in session.scalars(select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True))):
        plan.is_active = False
    # Incremental syncs only process edited Docs, so the new active plan would never get
    # chunks for the rest. Dropping every bookmark makes the next sync a full one; Docs
    # already indexed under that plan are still skipped there.
    session.execute(update(SyncState).values(change_page_token=None))
    # Write deactivations before any activation so the one-active-plan index never sees two.
    session.flush()


def _commit(session: Session) -> None:
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
