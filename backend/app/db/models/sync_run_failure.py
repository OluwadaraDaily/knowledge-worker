from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .common import created_at_column, uuid_primary_key


class SyncRunFailure(Base):
    """One document that a sync run could not process, with a safe reason code."""

    __tablename__ = "sync_run_failures"

    id: Mapped[UUID] = uuid_primary_key()
    sync_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("sync_runs.id", ondelete="CASCADE"), index=True
    )
    google_file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    web_url: Mapped[str | None] = mapped_column(Text)
    # "ingestion" (fetching from Google) or "indexing" (chunking and embedding).
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    # A short code such as "rate_limit" or "malformed"; never raw error text.
    reason: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
