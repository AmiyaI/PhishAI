"""The daily quota check every paid call passes first, shared by the services."""

from collections.abc import Callable
from datetime import datetime

from phishai.domain.errors import QuotaExceededError
from phishai.domain.quota import (
    QuotaKind,
    QuotaLimits,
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
        self._consume(user_id, kind, self._quotas.for_kind(kind))

    def consume_system(self, principal: str, kind: QuotaKind) -> None:
        """Count one paid call made by the system itself (the scheduled pool filler), which
        only the global limit bounds: its own counter shares the global limit."""
        limits = self._quotas.for_kind(kind)
        self._consume(principal, kind, QuotaLimits(per_user=limits.global_, global_=limits.global_))

    def _consume(self, user_id: str, kind: QuotaKind, limits: QuotaLimits) -> None:
        now = self._clock()
        exhausted = self._repo.consume_quota(
            user_id, kind, quota_day(now), limits, quota_expiry(now)
        )
        if exhausted is not None:
            logger.info("quota exhausted", extra={"quota_kind": kind, "quota_scope": exhausted})
            raise QuotaExceededError(kind, exhausted, seconds_until_reset(now))
