from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan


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


def _deactivate_all(session: Session) -> None:
    for plan in session.scalars(select(ProcessingPlan).where(ProcessingPlan.is_active.is_(True))):
        plan.is_active = False


def _commit(session: Session) -> None:
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
