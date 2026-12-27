"""The daily quota check every paid call passes first, shared by the services."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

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
from phishai.observability import logger
from phishai.ports import QuotaCounters, TeamLookup, TeamQuota
from phishai.team_membership import find_membership


@dataclass(frozen=True, slots=True)
class TeamQuotas:
    """Team mode's part of the check: a call by someone in a team counts against the
    team's share of the global limit too, so one team's people together cannot use up what
    everyone shares (docs/architecture.md, Team mode)."""

    teams: TeamLookup
    share: TeamShare

    def of(self, user_id: str, limits: QuotaLimits) -> TeamQuota | None:
        mine, _ = find_membership(self.teams, user_id)
        return None if mine is None else TeamQuota(mine.state.id, self.share.limit(limits))


class QuotaGate:
    def __init__(
        self,
        repository: QuotaCounters,
        quotas: QuotaPolicy,
        clock: Callable[[], datetime],
        teams: TeamQuotas | None = None,
    ) -> None:
        self._teams = teams
        self._repo = repository
        self._quotas = quotas
        self._clock = clock

    def consume(self, user_id: str, kind: QuotaKind) -> None:
        """Count one paid call. Storage errors propagate, so the call is refused.

        Persistent contention on the counters raises ServiceBusyError (retry later)."""
        limits = self._quotas.for_kind(kind)
        self._consume(user_id, kind, limits, self._team(user_id, limits))

    def _team(self, user_id: str, limits: QuotaLimits) -> TeamQuota | None:
        return self._teams.of(user_id, limits) if self._teams else None

    def available(self, user_id: str, kind: QuotaKind) -> int:
        """Calls the learner's, their team's and the global limit still allow today, read
        now. A read, not a reservation: other learners share the last two."""
        now = self._clock()
        limits = self._quotas.for_kind(kind)
        team = self._team(user_id, limits)
        counts = self._repo.quota_counts(
            user_id, kind, quota_day(now), team.team_id if team else None
        )
        left = [limits.per_user - counts.user, limits.global_ - counts.global_]
        if team is not None:
            left.append(team.limit - counts.team)
        return max(0, min(left))

    def consume_system(self, principal: str, kind: QuotaKind, daily_cap: int) -> None:
        """Count one paid call made by the system itself (the scheduled pool filler) under
        its own daily cap, and against the kind's global limit like any learner's call. The
        cap is set so that cap + a learner's own limit <= the global limit (settings,
        Terraform), so the system can never use the room a learner's fill needs. A cap of
        0 refuses every call without counting."""
        if daily_cap < 1:
            raise QuotaExceededError(kind, QuotaScope.USER, seconds_until_reset(self._clock()))
        limits = self._quotas.for_kind(kind)
        self._consume(principal, kind, QuotaLimits(per_user=daily_cap, global_=limits.global_))

    def _consume(
        self, user_id: str, kind: QuotaKind, limits: QuotaLimits, team: TeamQuota | None = None
    ) -> None:
        now = self._clock()
        exhausted = self._repo.consume_quota(
            user_id, kind, quota_day(now), limits, quota_expiry(now), team=team
        )
        if exhausted is not None:
            logger.info("quota exhausted", extra={"quota_kind": kind, "quota_scope": exhausted})
            raise QuotaExceededError(kind, exhausted, seconds_until_reset(now))
