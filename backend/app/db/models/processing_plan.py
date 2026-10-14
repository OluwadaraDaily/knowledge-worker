from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .chunking_method import ChunkingMethod
from .common import created_at_column, updated_at_column, uuid_primary_key
from .embedding_method import EmbeddingMethod


class ProcessingPlan(Base):
    __tablename__ = "processing_plans"
    __table_args__ = (
        Index(
            "uq_processing_plans_one_active",
            "is_active",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
    )

    id: Mapped[UUID] = uuid_primary_key()
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    chunking_method_id: Mapped[UUID] = mapped_column(
        ForeignKey("chunking_methods.id", ondelete="RESTRICT"), nullable=False
    )
    embedding_method_id: Mapped[UUID] = mapped_column(
        ForeignKey("embedding_methods.id", ondelete="RESTRICT"), nullable=False
    )
    retrieval_settings: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    chunking_method: Mapped[ChunkingMethod] = relationship()
    embedding_method: Mapped[EmbeddingMethod] = relationship()
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
