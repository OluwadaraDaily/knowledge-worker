import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import asc, desc, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.document import Document

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MetadataSearchResult:
    document_id: UUID
    title: str
    document_type: str | None
    web_url: str | None
    google_created_at: datetime | None
    google_modified_at: datetime | None
    parent_folder_ids: tuple[str, ...]


def search_by_metadata(
    session: Session,
    user_id: UUID,
    *,
    title: str | None = None,
    document_type: str | None = None,
    folder_id: str | None = None,
    modified_after: datetime | None = None,
    modified_before: datetime | None = None,
    sort_by: str = "modified_at",
    descending: bool = True,
    limit: int = 10,
) -> tuple[MetadataSearchResult, ...]:
    """Filter and sort a user's document metadata without embedding a query."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    if sort_by not in {"created_at", "modified_at", "title"}:
        raise ValueError("sort_by must be created_at, modified_at, or title")
    if (
        modified_after is not None
        and modified_before is not None
        and modified_after > modified_before
    ):
        raise ValueError("modified_after must not be later than modified_before")

    statement = select(Document).where(Document.user_id == user_id)
    if title:
        statement = statement.where(Document.title.ilike(f"%{title}%"))
    if document_type:
        statement = statement.where(Document.document_type == document_type)
    if folder_id:
        statement = statement.where(Document.parent_folder_ids.contains([folder_id]))
    if modified_after is not None:
        statement = statement.where(Document.google_modified_at >= modified_after)
    if modified_before is not None:
        statement = statement.where(Document.google_modified_at <= modified_before)

    sort_column = {
        "created_at": Document.google_created_at,
        "modified_at": Document.google_modified_at,
        "title": Document.title,
    }[sort_by]
    statement = statement.order_by((desc if descending else asc)(sort_column)).limit(limit)

    try:
        documents = session.scalars(statement).all()
    except SQLAlchemyError:
        session.rollback()
        raise

    logger.info("Metadata search returned %d documents sorted by %s", len(documents), sort_by)
    return tuple(
        MetadataSearchResult(
            document_id=document.id,
            title=document.title,
            document_type=document.document_type,
            web_url=document.web_url,
            google_created_at=document.google_created_at,
            google_modified_at=document.google_modified_at,
            parent_folder_ids=tuple(document.parent_folder_ids),
        )
        for document in documents
    )
