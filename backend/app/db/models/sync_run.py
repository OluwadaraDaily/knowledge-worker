from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .common import created_at_column, timestamp_column, updated_at_column, uuid_primary_key
from .sync_run_failure import SyncRunFailure


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (
        CheckConstraint("documents_discovered >= 0", name="ck_sync_runs_discovered_nonnegative"),
        CheckConstraint("documents_ingested >= 0", name="ck_sync_runs_ingested_nonnegative"),
        CheckConstraint("documents_indexed >= 0", name="ck_sync_runs_indexed_nonnegative"),
        CheckConstraint("documents_skipped >= 0", name="ck_sync_runs_skipped_nonnegative"),
        CheckConstraint("documents_deleted >= 0", name="ck_sync_runs_deleted_nonnegative"),
        CheckConstraint("documents_failed >= 0", name="ck_sync_runs_failed_nonnegative"),
        CheckConstraint("files_unsupported >= 0", name="ck_sync_runs_unsupported_nonnegative"),
        Index("ix_sync_runs_pending", "created_at", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[UUID] = uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Set on runs queued for the sync worker; CLI syncs run inline and leave it empty.
    google_connection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("google_connections.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    sync_type: Mapped[str] = mapped_column(String(30), nullable=False)
    documents_discovered: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    documents_ingested: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    documents_indexed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    documents_skipped: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    documents_deleted: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    documents_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Files in the selected folders that are not Google Docs (Word files, PDFs...), so not synced.
    files_unsupported: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # The sync worker's claim: renewed by its heartbeat; once it lapses, the run is claimed again.
    lease_expires_at: Mapped[datetime | None] = timestamp_column()
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    started_at: Mapped[datetime | None] = timestamp_column()
    completed_at: Mapped[datetime | None] = timestamp_column()
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
    # Loaded with the run so status responses can list failed documents.
    failures: Mapped[list[SyncRunFailure]] = relationship(
        lazy="selectin", order_by=SyncRunFailure.created_at
    )
