from datetime import UTC, datetime

from app.services.demo.limits import HOUR_SECONDS, DemoChatLimiter

NOON = datetime(2026, 12, 16, 12, tzinfo=UTC).timestamp()


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_an_address_is_capped_per_hour_and_others_are_not() -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=2, per_day=100, clock=clock)

    assert [limiter.take("1.1.1.1") for _ in range(3)] == [None, None, "address"]
    assert limiter.take("2.2.2.2") is None

    clock.now += HOUR_SECONDS
    assert limiter.take("1.1.1.1") is None


def test_the_day_is_capped_across_addresses_and_resets_at_utc_midnight() -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=100, per_day=3, clock=clock)

    results = [limiter.take(f"10.0.0.{n}") for n in range(5)]
    assert results == [None, None, None, "day", "day"]

    clock.now = datetime(2026, 12, 17, 0, 0, 1, tzinfo=UTC).timestamp()
    assert limiter.take("10.0.0.9") is None


def test_a_refused_chat_is_not_counted() -> None:
    clock = Clock(NOON)
    limiter = DemoChatLimiter(per_address_per_hour=1, per_day=2, clock=clock)

    assert limiter.take("1.1.1.1") is None
    assert limiter.take("1.1.1.1") == "address"
    # The refused try above left the day's count at 1, so another visitor still fits.
    assert limiter.take("2.2.2.2") is None
    assert limiter.take("3.3.3.3") == "day"
