from datetime import UTC, datetime, timedelta, timezone

import pytest

from phishai.domain.quota import (
    QuotaKind,
    QuotaLimits,
    QuotaPolicy,
    quota_day,
    quota_expiry,
    seconds_until_reset,
)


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


def test_kinds_are_model_and_audio() -> None:
    assert [k.value for k in QuotaKind] == ["model", "audio"]


def test_policy_needs_limits_for_every_kind() -> None:
    limits = QuotaLimits(per_user=20, global_=50)
    with pytest.raises(ValueError, match="every quota kind"):
        QuotaPolicy({QuotaKind.MODEL: limits})
    policy = QuotaPolicy({QuotaKind.MODEL: limits, QuotaKind.AUDIO: QuotaLimits(5, 10)})
    assert policy.for_kind(QuotaKind.AUDIO).global_ == 10


@pytest.mark.parametrize(("per_user", "global_"), [(0, 10), (5, 0)])
def test_limits_are_positive(per_user: int, global_: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        QuotaLimits(per_user=per_user, global_=global_)
