"""Caps on demo chats, so visitors on the owner's OpenAI key can only cost so much."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models.demo_chat_usage import DemoChatUsage

DemoLimit = Literal["address", "day"]

# Rows this far past their window are deleted when a new day's row is made.
_KEEP_ENDED_WINDOWS = timedelta(days=1)


class DemoChatLimiter:
    """Allows a set number of chats per address per clock hour, and per UTC day overall.

    Counts live in Postgres, so they survive restarts and are shared by every instance.
    """

    def __init__(
        self,
        per_address_per_hour: int,
        per_day: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._per_address_per_hour = per_address_per_hour
        self._per_day = per_day
        self._clock = clock

    def take(self, session: Session, address: str) -> DemoLimit | None:
        """Count one chat for the address; returns the limit it hit instead, counting nothing."""
        now = datetime.fromtimestamp(self._clock(), UTC)
        hour = now.replace(minute=0, second=0, microsecond=0)
        day = hour.replace(hour=0)
        try:
            day_count = _count(session, f"day:{day.date()}", day + timedelta(days=1), self._per_day)
            if day_count is None:
                session.rollback()
                return "day"
            address_count = _count(
                session,
                f"address:{address}:{hour.isoformat()}",
                hour + timedelta(hours=1),
                self._per_address_per_hour,
            )
            if address_count is None:
                # Undo the day's count too: a refused chat counts toward nothing.
                session.rollback()
                return "address"
            if day_count == 1:
                session.execute(
                    delete(DemoChatUsage).where(
                        DemoChatUsage.window_ends_at < now - _KEEP_ENDED_WINDOWS
                    )
                )
            session.commit()
        except Exception:
            session.rollback()
            raise
        return None


def _count(session: Session, bucket: str, window_ends_at: datetime, limit: int) -> int | None:
    """Add one to the bucket unless it is at the limit; the new count, or None when full.

    One statement, so concurrent requests queue on the row and can never pass the limit.
    """
    statement = (
        insert(DemoChatUsage)
        .values(bucket=bucket, count=1, window_ends_at=window_ends_at)
        .on_conflict_do_update(
            index_elements=[DemoChatUsage.bucket],
            set_={"count": DemoChatUsage.count + 1},
            where=DemoChatUsage.count < limit,
        )
        .returning(DemoChatUsage.count)
    )
    return session.scalar(statement)
