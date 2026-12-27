"""What a finished round adds to a member's part of the team record."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Self
from zoneinfo import ZoneInfo

from phishai.domain.progression.days import local_date
from phishai.domain.progression.learner import ClosedRecord, RoundKind
from phishai.domain.progression.rounds import RoundStatus
from phishai.domain.stored import revised
from phishai.domain.teams.accuracy import first_month_kept, month_of
from phishai.domain.teams.model import MemberProgress, MonthTally
from phishai.domain.teams.schedule import KEPT_DAYS, report_since


@dataclass(frozen=True, slots=True)
class FinishedRound:
    """All a team's record learns of a round: when, and how many first answers were right.
    Not which message, module or kind of message was missed, so nothing can show it."""

    opened_at: datetime
    closed_at: datetime
    answered: int
    correct: int

    @classmethod
    def of(cls, record: ClosedRecord) -> Self | None:
        """The round as the team counts it, or None: exactly the rounds that earn their
        completion bonus count (docs/progression.md), so not a fix-it check, an unfinished
        round or one of scenarios met before."""
        if record.kind is not RoundKind.PRACTICE:
            return None
        if record.summary.status is not RoundStatus.COUNTS:
            return None
        served = record.round.items
        return cls(
            opened_at=record.round.opened_at,
            closed_at=record.summary.closed_at,
            answered=len(record.answers),
            correct=sum(
                s.item.id in record.answers and record.answers[s.item.id].verdict is s.item.answer
                for s in served
            ),
        )


def _tallied(months: Sequence[MonthTally], month: str, round_: FinishedRound) -> MonthTally:
    found = next((m for m in months if m.month == month), None)
    tally = found or MonthTally(month=month, answered=0, correct=0)
    return revised(
        tally,
        answered=tally.answered + round_.answered,
        correct=tally.correct + round_.correct,
    )


def credited(
    progress: MemberProgress,
    round_: FinishedRound,
    time_zone: str,
    joined_at: datetime,
    now: datetime,
) -> MemberProgress | None:
    """The member's part with the round in it, or None when the round began before they
    joined: nothing from before is shared, not even a round they finished after.

    The tally goes to the month it is written in, not the one the round closed in, so a
    month that is over can no longer change (phishai.domain.teams.accuracy)."""
    if round_.opened_at < joined_at:
        return None
    zone = ZoneInfo(time_zone)
    day, today = local_date(round_.closed_at, zone), local_date(now, zone)
    oldest = today - timedelta(days=KEPT_DAYS)
    month, first = month_of(today), first_month_kept(today)
    tally = _tallied(progress.months, month, round_)
    kept = [m for m in progress.months if m.month >= first and m.month != month]
    return revised(
        progress,
        version=progress.version + 1,
        round_days=tuple(sorted(d for d in (*progress.round_days, day) if d >= oldest)),
        months=tuple(sorted((*kept, tally), key=lambda m: m.month)),
    )


def reported_days(progress: MemberProgress, today: date) -> tuple[date, ...]:
    """The round days inside the time a report covers."""
    since = report_since(today)
    return tuple(d for d in progress.round_days if d >= since)
