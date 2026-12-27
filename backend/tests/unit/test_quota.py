from datetime import UTC, datetime, timedelta, timezone

import pytest

from phishai.domain.errors import QuotaExceededError
from phishai.domain.quota import (
    QuotaKind,
    QuotaLimits,
    QuotaPolicy,
    QuotaScope,
    TeamShare,
    quota_day,
    quota_expiry,
    seconds_until_reset,
)
from phishai.ports import TeamQuota
from phishai.quota_gate import QuotaGate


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


def test_kinds_are_model_audio_pool_and_waitlist() -> None:
    assert [k.value for k in QuotaKind] == ["model", "audio", "pool", "waitlist"]


class _Counters:
    def __init__(self) -> None:
        self.calls: list[tuple[str, QuotaKind, QuotaLimits]] = []

    def consume_quota(
        self,
        user_id: str,
        kind: QuotaKind,
        day: str,
        limits: QuotaLimits,
        expires_at: int,
        *,
        team: TeamQuota | None = None,
    ) -> QuotaScope | None:
        self.calls.append((user_id, kind, limits))
        return None


def test_the_system_principal_counts_under_its_own_cap_and_the_global_limit() -> None:
    """The scheduled filler counts under its own principal and daily cap, against the same
    global limit as learners, so with cap + a learner's limit <= global it can never use
    the room a learner's fill needs. A cap of 0 refuses without touching the counters."""
    policy = QuotaPolicy(
        {
            QuotaKind.MODEL: QuotaLimits(20, 30),
            QuotaKind.AUDIO: QuotaLimits(3, 5),
            QuotaKind.POOL: QuotaLimits(6, 12),
            QuotaKind.WAITLIST: QuotaLimits(5, 500),
        }
    )
    counters = _Counters()
    gate = QuotaGate(counters, policy, lambda: datetime(2026, 11, 24, tzinfo=UTC))  # type: ignore[arg-type]
    gate.consume_system("system:pool-filler", QuotaKind.POOL, 6)
    gate.consume("learner", QuotaKind.POOL)
    assert counters.calls == [
        ("system:pool-filler", QuotaKind.POOL, QuotaLimits(6, 12)),
        ("learner", QuotaKind.POOL, QuotaLimits(6, 12)),
    ]
    with pytest.raises(QuotaExceededError) as refused:
        gate.consume_system("system:pool-filler", QuotaKind.POOL, 0)
    assert refused.value.scope is QuotaScope.USER
    assert len(counters.calls) == 2


def test_policy_needs_limits_for_every_kind() -> None:
    limits = QuotaLimits(per_user=20, global_=50)
    with pytest.raises(ValueError, match="every quota kind"):
        QuotaPolicy({QuotaKind.MODEL: limits})
    policy = QuotaPolicy(
        {
            QuotaKind.MODEL: limits,
            QuotaKind.AUDIO: QuotaLimits(5, 10),
            QuotaKind.POOL: QuotaLimits(4, 12),
            QuotaKind.WAITLIST: QuotaLimits(5, 500),
        }
    )
    assert policy.for_kind(QuotaKind.AUDIO).global_ == 10


@pytest.mark.parametrize(("per_user", "global_"), [(0, 10), (5, 0)])
def test_limits_are_positive(per_user: int, global_: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        QuotaLimits(per_user=per_user, global_=global_)


# Team mode: a team shares a part of the global limit


@pytest.mark.parametrize(
    ("percent", "per_user", "global_", "limit"),
    [
        (50, 20, 300, 150),
        (50, 20, 301, 150),  # rounded down: never more than the share
        (10, 20, 100, 20),  # never less than one person's own limit
        (100, 20, 300, 300),
        (1, 1, 1, 1),
    ],
)
def test_a_teams_share_of_a_limit(percent: int, per_user: int, global_: int, limit: int) -> None:
    assert TeamShare(percent).limit(QuotaLimits(per_user, global_)) == limit


@pytest.mark.parametrize("percent", [0, 101])
def test_a_teams_share_is_a_percentage(percent: int) -> None:
    with pytest.raises(ValueError, match="percentage"):
        TeamShare(percent)
