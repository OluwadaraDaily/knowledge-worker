"""Caps on demo chats, so visitors on the owner's OpenAI key can only cost so much."""

import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, date, datetime
from threading import Lock
from typing import Literal

HOUR_SECONDS = 60 * 60

DemoLimit = Literal["address", "day"]


class DemoChatLimiter:
    """Allows a set number of chats per address per hour, and per UTC day across all visitors.

    shortcut: counts live in this process, so they reset on restart and are per instance;
    move them to Postgres or Redis before running more than one backend instance.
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
        self._lock = Lock()
        self._recent: dict[str, deque[float]] = {}
        self._day: date | None = None
        self._today = 0

    def take(self, address: str) -> DemoLimit | None:
        """Count one chat for the address; returns the limit it hit instead, counting nothing."""
        now = self._clock()
        today = datetime.fromtimestamp(now, UTC).date()
        with self._lock:
            if today != self._day:
                # A new day: the daily count resets, and addresses idle for an hour are dropped.
                self._day, self._today = today, 0
                self._recent = {
                    key: times
                    for key, times in self._recent.items()
                    if times[-1] > now - HOUR_SECONDS
                }
            if self._today >= self._per_day:
                return "day"
            times = self._recent.setdefault(address, deque())
            while times and times[0] <= now - HOUR_SECONDS:
                times.popleft()
            if len(times) >= self._per_address_per_hour:
                return "address"
            times.append(now)
            self._today += 1
            return None
