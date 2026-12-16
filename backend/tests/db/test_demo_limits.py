from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.db.models.demo_chat_usage import DemoChatUsage
from app.db.session import get_test_database_url
from app.services.demo.limits import DemoChatLimiter

NOON = datetime(2026, 12, 16, 12, 30, tzinfo=UTC).timestamp()


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_an_address_is_capped_per_hour_and_others_are_not(session: Session) -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=2, per_day=100, clock=clock)

    assert [limiter.take(session, "1.1.1.1") for _ in range(3)] == [None, None, "address"]
    assert limiter.take(session, "2.2.2.2") is None

    clock.now += timedelta(hours=1).total_seconds()
    assert limiter.take(session, "1.1.1.1") is None


def test_the_day_is_capped_across_addresses_and_resets_at_utc_midnight(session: Session) -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=100, per_day=3, clock=clock)

    results = [limiter.take(session, f"10.0.0.{n}") for n in range(5)]
    assert results == [None, None, None, "day", "day"]

    clock.now = datetime(2026, 12, 17, 0, 0, 1, tzinfo=UTC).timestamp()
    assert limiter.take(session, "10.0.0.9") is None


def test_a_refused_chat_is_not_counted(session: Session) -> None:
    limiter = DemoChatLimiter(per_address_per_hour=1, per_day=2, clock=Clock(NOON))

    assert limiter.take(session, "1.1.1.1") is None
    assert limiter.take(session, "1.1.1.1") == "address"
    # The refused try above left the day's count at 1, so another visitor still fits.
    assert limiter.take(session, "2.2.2.2") is None
    assert limiter.take(session, "3.3.3.3") == "day"


def test_counts_survive_a_new_limiter(session: Session) -> None:
    # A restart builds a new limiter; the counts are in the database, not the object.
    DemoChatLimiter(per_address_per_hour=1, per_day=100, clock=Clock(NOON)).take(session, "1.1.1.1")

    after_restart = DemoChatLimiter(per_address_per_hour=1, per_day=100, clock=Clock(NOON))

    assert after_restart.take(session, "1.1.1.1") == "address"


def test_a_new_day_deletes_windows_that_ended_long_ago(session: Session) -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=5, per_day=100, clock=clock)
    limiter.take(session, "1.1.1.1")

    clock.now += timedelta(days=3).total_seconds()
    limiter.take(session, "1.1.1.1")

    buckets = session.scalars(select(DemoChatUsage.bucket)).all()
    assert len(buckets) == 2
    assert all("2026-12-19" in bucket for bucket in buckets)


def test_concurrent_chats_never_pass_the_cap(session: Session) -> None:
    # `session` only skips this without a test database. Each thread uses its own
    # connection and commits, so the rows really contend, unlike inside one transaction.
    engine = create_engine(get_test_database_url(), poolclass=NullPool)
    far_future = Clock(NOON + timedelta(days=400).total_seconds())
    limiter = DemoChatLimiter(per_address_per_hour=5, per_day=1000, clock=far_future)
    address = "203.0.113.7"

    def take(_: int) -> str | None:
        with Session(engine) as own:
            return limiter.take(own, address)

    try:
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(take, range(20)))
        with Session(engine) as check:
            total = check.scalar(
                select(func.sum(DemoChatUsage.count)).where(
                    DemoChatUsage.bucket.like(f"address:{address}:%")
                )
            )
    finally:
        with Session(engine) as cleanup:
            cleanup.query(DemoChatUsage).delete()
            cleanup.commit()
        engine.dispose()

    assert results.count(None) == 5
    assert results.count("address") == 15
    assert total == 5
