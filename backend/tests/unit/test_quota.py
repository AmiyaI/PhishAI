from datetime import UTC, datetime, timedelta, timezone

import pytest

from phishai.domain.quota import quota_day, quota_expiry, seconds_until_reset


def test_day_is_the_utc_calendar_day() -> None:
    late_evening_new_york = datetime(2026, 11, 23, 21, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert quota_day(late_evening_new_york) == "2026-11-24"


def test_seconds_until_reset_counts_to_next_utc_midnight() -> None:
    assert seconds_until_reset(datetime(2026, 11, 23, 23, 59, 30, tzinfo=UTC)) == 30
    assert seconds_until_reset(datetime(2026, 11, 23, 0, 0, tzinfo=UTC)) == 86400


def test_seconds_until_reset_rounds_partial_seconds_up() -> None:
    now = datetime(2026, 11, 23, 23, 59, 59, 500000, tzinfo=UTC)
    assert seconds_until_reset(now) == 1


def test_expiry_keeps_the_counter_one_day_past_its_window() -> None:
    expiry = quota_expiry(datetime(2026, 11, 23, 8, 0, tzinfo=UTC))
    assert expiry == int(datetime(2026, 11, 25, tzinfo=UTC).timestamp())


@pytest.mark.parametrize("func", [quota_day, quota_expiry, seconds_until_reset])
def test_naive_datetimes_are_rejected(func: object) -> None:
    assert callable(func)
    with pytest.raises(ValueError, match="timezone"):
        func(datetime(2026, 11, 23))  # noqa: DTZ001
