"""Arithmetic for the per user, per UTC day request quota."""

import math
from datetime import UTC, datetime, time, timedelta

# Counters stay readable for a day after their window closes, then DynamoDB TTL removes them.
_RETENTION = timedelta(days=1)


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
    return int((_next_midnight(now) + _RETENTION).timestamp())
