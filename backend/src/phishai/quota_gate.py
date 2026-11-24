"""The daily quota check every paid call passes first, shared by the services."""

from collections.abc import Callable
from datetime import datetime

from phishai.domain.errors import QuotaExceededError
from phishai.domain.quota import (
    QuotaKind,
    QuotaPolicy,
    quota_day,
    quota_expiry,
    seconds_until_reset,
)
from phishai.observability import logger
from phishai.ports import Repository


class QuotaGate:
    def __init__(
        self, repository: Repository, quotas: QuotaPolicy, clock: Callable[[], datetime]
    ) -> None:
        self._repo = repository
        self._quotas = quotas
        self._clock = clock

    def consume(self, user_id: str, kind: QuotaKind) -> None:
        """Count one paid call. Storage errors propagate, so the call is refused.

        Persistent contention on the counters raises ServiceBusyError (retry later)."""
        now = self._clock()
        exhausted = self._repo.consume_quota(
            user_id, kind, quota_day(now), self._quotas.for_kind(kind), quota_expiry(now)
        )
        if exhausted is not None:
            logger.info("quota exhausted", extra={"quota_kind": kind, "quota_scope": exhausted})
            raise QuotaExceededError(kind, exhausted, seconds_until_reset(now))
