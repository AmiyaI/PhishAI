"""Daily quotas: what is counted, the limits, and the UTC day arithmetic.

Every paid call increments two counters for its kind before it runs, one for the
learner and one shared by everyone, in a single atomic write. Either counter at its
limit refuses the call and neither is incremented, so a refused call never uses up
allowance and repeating it cannot push a counter past its limit. The public waitlist
counts the same way, with the caller's network (domain/waitlist.py) in place of the
learner.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum

# Counters stay readable for a day after their window closes, then DynamoDB TTL removes them
# (the privacy page states it: backend/tests/fixtures/waitlist_retention.json).
COUNTER_RETENTION = timedelta(days=1)


class QuotaKind(StrEnum):
    """What a counter counts. Each kind has its own per learner and global limits."""

    MODEL = "model"  # Bedrock calls for one learner: generateScenario and analyzeMessage
    AUDIO = "audio"  # Polly synthesis that actually runs (cached audio is free)
    POOL = "pool"  # Bedrock calls that generate shared practice pool items
    WAITLIST = "waitlist"  # joinWaitlist requests, per network address (not a paid call)


class QuotaScope(StrEnum):
    """Which counter refused a call."""

    USER = "user"
    TEAM = "team"  # the caller's team together (docs/architecture.md, Team mode)
    GLOBAL = "global"


@dataclass(frozen=True, slots=True)
class QuotaLimits:
    """Calls allowed per UTC day: for one caller (a learner, or for the waitlist a network
    address), and for everyone together."""

    per_user: int
    global_: int

    def __post_init__(self) -> None:
        if self.per_user < 1 or self.global_ < 1:
            raise ValueError("quota limits must be at least 1")


@dataclass(frozen=True, slots=True)
class TeamShare:
    """What one team may use of a global limit in a day: `percent` of it, so the rest is
    left for everyone else, but never less than one person's own limit. Each member's own
    limit still applies as well.

    While the global limit is small the share is no more than one person's own, so one
    person can use up their team's day and the others get nothing. The join page says that
    a team shares its limits, and the plan warns the owner (infra/variables.tf,
    team_daily_limits)."""

    percent: int

    def __post_init__(self) -> None:
        if not 1 <= self.percent <= 100:  # noqa: PLR2004 - a percentage
            raise ValueError("a team's share is a percentage from 1 to 100")

    def limit(self, limits: QuotaLimits) -> int:
        return max(limits.per_user, limits.global_ * self.percent // 100)


@dataclass(frozen=True, slots=True)
class QuotaPolicy:
    limits: Mapping[QuotaKind, QuotaLimits]

    def __post_init__(self) -> None:
        if set(self.limits) != set(QuotaKind):
            raise ValueError("a quota policy sets limits for every quota kind")

    def for_kind(self, kind: QuotaKind) -> QuotaLimits:
        return self.limits[kind]


def _utc(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError("quota arithmetic needs a timezone aware datetime")
    return now.astimezone(UTC)


def _next_midnight(now: datetime) -> datetime:
    return datetime.combine(_utc(now).date() + timedelta(days=1), time(), tzinfo=UTC)


def quota_day(now: datetime) -> str:
    """The UTC calendar day a request counts against, as yyyy-mm-dd."""
    return _utc(now).date().isoformat()


def seconds_until_reset(now: datetime) -> int:
    """Whole seconds until the next UTC midnight, rounded up so it is never zero."""
    return math.ceil((_next_midnight(now) - _utc(now)).total_seconds())


def quota_expiry(now: datetime) -> int:
    """Epoch seconds at which the day's counter may be deleted by TTL."""
    return int((_next_midnight(now) + COUNTER_RETENTION).timestamp())
