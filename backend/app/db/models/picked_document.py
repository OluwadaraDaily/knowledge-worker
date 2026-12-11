from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .common import created_at_column, uuid_primary_key


class PickedDocument(Base):
    """A Doc the user chose by itself, indexed whether or not its folder is selected."""

    __tablename__ = "picked_documents"
    __table_args__ = (
        UniqueConstraint("user_id", "google_file_id", name="uq_picked_documents_user_file"),
    )

    id: Mapped[UUID] = uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    google_file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    # For showing the pick; sync always uses the title Drive reports.
    name: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
