from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class DemoChatUsage(Base):
    """Demo chats counted per window: one row per address per hour, and one per UTC day."""

    __tablename__ = "demo_chat_usage"
    __table_args__ = (Index("ix_demo_chat_usage_window_ends_at", "window_ends_at"),)

    # "address:<ip>:<hour start>" or "day:<date>"; one row per window, so counts are atomic upserts.
    bucket: Mapped[str] = mapped_column(String(255), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    window_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
