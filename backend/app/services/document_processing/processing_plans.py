"""Processing plan rows: validating, creating and activating plans and their methods."""

from collections.abc import Mapping
from typing import Literal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_state import SyncState

HEADING_AWARE_METHOD: Literal["heading_aware"] = "heading_aware"
FIXED_TOKENS_METHOD: Literal["fixed_tokens"] = "fixed_tokens"
DEFAULT_HEADING_AWARE_MAX_TOKENS = 800
NAME_MAX_LENGTH = 100


class ProcessingPlanError(ValueError):
    """Raised when a processing method or plan is invalid or unavailable."""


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


def find_by_name[NamedModel: (ChunkingMethod, EmbeddingMethod, ProcessingPlan)](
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
