from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .common import created_at_column, updated_at_column, uuid_primary_key


class ChunkingMethod(Base):
    __tablename__ = "chunking_methods"
    __table_args__ = (
        UniqueConstraint("name", name="uq_chunking_methods_name"),
        CheckConstraint(
            "chunk_size IS NULL OR chunk_size > 0",
            name="ck_chunking_methods_size_positive",
        ),
        CheckConstraint(
            "chunk_overlap IS NULL OR chunk_overlap >= 0",
            name="ck_chunking_methods_overlap_nonnegative",
        ),
        CheckConstraint(
            "chunk_size IS NULL OR chunk_overlap IS NULL OR chunk_overlap < chunk_size",
            name="ck_chunking_methods_overlap_smaller_than_size",
        ),
    )

    id: Mapped[UUID] = uuid_primary_key()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    method: Mapped[str] = mapped_column(String(50), nullable=False)
    chunk_size: Mapped[int | None] = mapped_column(Integer)
    chunk_overlap: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
