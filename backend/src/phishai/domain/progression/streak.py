"""The daily streak: consecutive local calendar days on which the learner finished a round.

A day is a local calendar date in the learner's IANA time zone, decided by
phishai.domain.progression.days.day_step (the rule the daily XP ledger uses too): in one
zone a new date is a new day, so 23:59 and 00:01 are two days and a 23 or 25 hour day
across a clock change is one; after a zone change a new day can only begin once the
counted one has ended in real time, and a date is never counted twice. Gaps are counted
in local dates, never in elapsed hours.

The streak rewards showing up for a real round, so it asks what the round bonus asks
(RoundStatus.COUNTS: finished, with at least 6 fresh items, whatever kinds): an abandoned
round, a small one, or one of items already seen never extends a streak.

One missed date is forgiven by a free freeze, at most one per ISO week (the week of the
missed date, compared by ISO year and week), applied automatically and recorded so it can
be shown. The frozen date keeps the streak alive but does not add to it, so the count is
always the number of days played. Two or more missed dates, or a missed date in a week
whose freeze is used, start the streak again at 1; the longest streak is kept.
"""

from collections.abc import Sequence
from datetime import date, datetime, tzinfo
from enum import StrEnum
from typing import Self

from pydantic import model_validator

from phishai.domain.models import DomainModel
from phishai.domain.progression.days import DayMark, DayStep, day_step, local_date
from phishai.domain.progression.items import Count
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    ClosedRound,
    RoundRules,
    RoundStatus,
)
from phishai.domain.stored import StoredModel, revised

MILESTONES: Sequence[int] = (3, 7, 30, 100)


class StreakState(StoredModel):
    current: Count = 0
    longest: Count = 0
    day: DayMark | None = None  # the last counted day
    last_freeze_day: date | None = None  # the most recent date a freeze covered

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.day is None) != (self.current == 0):
            raise ValueError("a streak has a last day exactly when it has a current count")
        if self.longest < self.current:
            raise ValueError("the longest streak is at least the current one")
        return self


class StreakChange(StrEnum):
    EXTENDED = "extended"  # a new day, the next one after the last counted (or the first ever)
    FREEZE_USED = "freeze_used"  # one missed date forgiven, then extended
    RESET = "reset"  # the gap was too long: the streak starts again at 1
    ALREADY_COUNTED = "already_counted"  # not a new day
    NOT_COUNTED = "not_counted"  # not a real round


class StreakUpdate(DomainModel):
    state: StreakState
    change: StreakChange
    day: date  # the completion's local date
    frozen_day: date | None = None
    milestone: int | None = None  # set when this completion reached 3, 7, 30 or 100 days


class StreakStatus(StrEnum):
    NOT_STARTED = "not_started"
    DONE_TODAY = "done_today"
    DUE_TODAY = "due_today"  # alive; a round today extends it
    FREEZE_PENDING = "freeze_pending"  # one date was missed; a round today uses the freeze
    PAUSED = "paused"  # a round today starts again at 1


class StreakView(DomainModel):
    days: Count  # what to show now: 0 once the streak can no longer continue
    longest: Count
    status: StreakStatus
    freeze_available_this_week: bool


def _freeze_available(state: StreakState, missed: date) -> bool:
    used = state.last_freeze_day
    return used is None or used.isocalendar()[:2] != missed.isocalendar()[:2]


def _change(state: StreakState, step: DayStep) -> StreakChange:
    if not step.new:
        return StreakChange.ALREADY_COUNTED
    if step.missed == 0:
        return StreakChange.EXTENDED
    if step.missed_day is not None and _freeze_available(state, step.missed_day):
        return StreakChange.FREEZE_USED
    return StreakChange.RESET


def record_completion(
    state: StreakState,
    closed: ClosedRound,
    zone: tzinfo,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> StreakUpdate:
    """The streak after a closed round, in the learner's `zone` when it closed.

    Recording the same round again is ALREADY_COUNTED and leaves the state as it is.
    """
    if closed.status(rules) is not RoundStatus.COUNTS:
        day = local_date(closed.closed_at, zone)
        return StreakUpdate(state=state, change=StreakChange.NOT_COUNTED, day=day)
    step = day_step(state.day, closed.closed_at, zone)
    change = _change(state, step)
    if change is StreakChange.ALREADY_COUNTED:
        return StreakUpdate(state=state, change=change, day=step.day)
    current = 1 if change is StreakChange.RESET else state.current + 1
    frozen = step.missed_day if change is StreakChange.FREEZE_USED else None
    new_state = revised(
        state,
        current=current,
        longest=max(state.longest, current),
        day=step.mark,
        last_freeze_day=frozen or state.last_freeze_day,
    )
    reached = change is not StreakChange.RESET and current in MILESTONES
    return StreakUpdate(
        state=new_state,
        change=change,
        day=step.day,
        frozen_day=frozen,
        milestone=current if reached else None,
    )


_STATUS = {
    StreakChange.ALREADY_COUNTED: StreakStatus.DONE_TODAY,
    StreakChange.EXTENDED: StreakStatus.DUE_TODAY,
    StreakChange.FREEZE_USED: StreakStatus.FREEZE_PENDING,
    StreakChange.RESET: StreakStatus.PAUSED,
}


def streak_status(state: StreakState, now: datetime, zone: tzinfo) -> StreakView:
    """The streak as it stands at `now`, for display, without recording anything: what a
    round finished now would do."""
    if state.day is None:
        status = StreakStatus.NOT_STARTED
    else:
        status = _STATUS[_change(state, day_step(state.day, now, zone))]
    alive = status not in {StreakStatus.NOT_STARTED, StreakStatus.PAUSED}
    return StreakView(
        days=state.current if alive else 0,
        longest=state.longest,
        status=status,
        freeze_available_this_week=_freeze_available(state, local_date(now, zone)),
    )
