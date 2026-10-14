from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .common import created_at_column, updated_at_column, uuid_primary_key


class EmbeddingMethod(Base):
    __tablename__ = "embedding_methods"
    __table_args__ = (
        UniqueConstraint("name", name="uq_embedding_methods_name"),
        CheckConstraint(
            "dimensions > 0",
            name="ck_embedding_methods_dimensions_positive",
        ),
    )

    id: Mapped[UUID] = uuid_primary_key()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
