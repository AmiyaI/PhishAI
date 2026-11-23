"""The daily streak: consecutive local calendar days on which the learner finished a round.

Days are calendar dates in the learner's IANA time zone, so a day is whatever the learner's
clock calls a day: 23 or 25 hours long across a daylight saving change, and 23:59 and 00:01
are two days.

One missed day is forgiven by a free freeze, at most one per ISO week (the week of the
missed day), applied automatically and recorded so it can be shown. The frozen day keeps
the streak alive but does not add to it, so the count is always the number of days played.
A longer gap, or a missed day with the week's freeze already used, starts the streak again
at 1; the longest streak is kept.

Zone changes (travel, or a phone that changes zone). Missed days are counted two ways, and
the smaller count is used:
- calendar days, between the last counted day and the completion's date in the current zone;
- whole 24 hour periods since the last counted day ended in the zone where it was counted,
  later extended to the end of the local day of any completion that did not count.
So a completion extends the streak only when it falls on a new day both ways (moving east
never counts a day early, moving west never counts the same day twice), and a day is missed
only when it was missed both ways (moving east never skips a day the learner had). Two
completions at most 24 hours apart therefore never break a streak, whatever the zones. The
cost of that guarantee is that a round trip can delay the streak's growth by a day. In one
zone the second count only differs from the calendar in the first hour after clocks go
forward, and only toward keeping the streak.

The zone is a tzinfo the caller resolves from the learner's IANA name (zoneinfo.ZoneInfo),
so the state needs no zone of its own.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, model_validator

from phishai.domain.models import DomainModel

MILESTONES: Sequence[int] = (3, 7, 30, 100)

_DAY = timedelta(days=1)
_ONE_MISSED_DAY = 2  # the gap, in days, that a freeze can cover

Count = Annotated[int, Field(ge=0)]


class StreakState(DomainModel):
    current: Count = 0
    longest: Count = 0
    last_day: date | None = None  # the last counted day, in the zone it was counted in
    day_ends_at: AwareDatetime | None = None  # when that day ended there (see the module doc)
    last_freeze_day: date | None = None  # the most recent day a freeze covered

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.last_day is None) != (self.day_ends_at is None):
            raise ValueError("a streak records its last day and when that day ends together")
        if (self.last_day is None) != (self.current == 0):
            raise ValueError("a streak has a last day exactly when it has a current count")
        if self.longest < self.current:
            raise ValueError("the longest streak is at least the current one")
        return self


class StreakChange(StrEnum):
    EXTENDED = "extended"  # a new day, the next one after the last counted (or the first ever)
    FREEZE_USED = "freeze_used"  # one missed day forgiven, then extended
    RESET = "reset"  # the gap was too long: the streak starts again at 1
    ALREADY_COUNTED = "already_counted"  # the same local day as the last counted one
    KEPT = "kept"  # an earlier local day than the last counted (moved west): nothing changes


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
    FREEZE_PENDING = "freeze_pending"  # yesterday was missed; a round today uses the freeze
    PAUSED = "paused"  # a round today starts again at 1


class StreakView(DomainModel):
    days: Count  # what to show now: 0 once the streak can no longer continue
    longest: Count
    status: StreakStatus
    freeze_available_this_week: bool


def _aware(instant: datetime) -> datetime:
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("streak arithmetic needs a timezone aware datetime")
    return instant


def local_day(instant: datetime, zone: tzinfo) -> date:
    """The learner's calendar date at `instant`. Also the day for daily XP limits."""
    return _aware(instant).astimezone(zone).date()


def _day_end(day: date, zone: tzinfo) -> datetime:
    return datetime.combine(day + _DAY, time(), tzinfo=zone).astimezone(UTC)


def _gap(last_day: date, day_ends_at: datetime, instant: datetime, zone: tzinfo) -> int:
    """Days from the last counted day to the completion's day, counted both ways."""
    calendar = (local_day(instant, zone) - last_day).days
    elapsed = instant - day_ends_at
    periods = 0 if elapsed < timedelta(0) else 1 + elapsed // _DAY
    return min(calendar, periods)


def _freeze_available(state: StreakState, missed: date) -> bool:
    used = state.last_freeze_day
    return used is None or used.isocalendar()[:2] != missed.isocalendar()[:2]


def record_completion(state: StreakState, completed_at: datetime, zone: tzinfo) -> StreakUpdate:
    """The streak after a round finished at `completed_at` in the learner's `zone`.

    Recording the same completion again is ALREADY_COUNTED and leaves the state as it is.
    """
    day = local_day(completed_at, zone)
    if state.last_day is None or state.day_ends_at is None:  # the validator sets both or neither
        return _counted(state, StreakChange.EXTENDED, 1, day, zone)
    gap = _gap(state.last_day, state.day_ends_at, completed_at, zone)
    if gap <= 0:
        # Not a new day. Moving west, the local day may end later than the counted one did:
        # remember that, so 24 hours from this completion still keeps the streak.
        ends = max(state.day_ends_at, _day_end(day, zone))
        change = StreakChange.ALREADY_COUNTED if gap == 0 else StreakChange.KEPT
        return StreakUpdate(
            state=state.model_copy(update={"day_ends_at": ends}), change=change, day=day
        )
    if gap == 1:
        return _counted(state, StreakChange.EXTENDED, state.current + 1, day, zone)
    missed = state.last_day + _DAY
    if gap == _ONE_MISSED_DAY and _freeze_available(state, missed):
        return _counted(
            state, StreakChange.FREEZE_USED, state.current + 1, day, zone, frozen_day=missed
        )
    return _counted(state, StreakChange.RESET, 1, day, zone)


def _counted(
    state: StreakState,
    change: StreakChange,
    current: int,
    day: date,
    zone: tzinfo,
    *,
    frozen_day: date | None = None,
) -> StreakUpdate:
    new_state = StreakState(
        current=current,
        longest=max(state.longest, current),
        last_day=day,
        day_ends_at=_day_end(day, zone),
        last_freeze_day=frozen_day or state.last_freeze_day,
    )
    reached = change is not StreakChange.RESET and current in MILESTONES
    return StreakUpdate(
        state=new_state,
        change=change,
        day=day,
        frozen_day=frozen_day,
        milestone=current if reached else None,
    )


def streak_status(state: StreakState, now: datetime, zone: tzinfo) -> StreakView:
    """The streak as it stands at `now`, for display, without recording anything."""
    today = local_day(now, zone)
    freeze_free = _freeze_available(state, today)
    if state.last_day is None or state.day_ends_at is None:
        status = StreakStatus.NOT_STARTED
    else:
        gap = _gap(state.last_day, state.day_ends_at, now, zone)
        if gap <= 0:
            status = StreakStatus.DONE_TODAY
        elif gap == 1:
            status = StreakStatus.DUE_TODAY
        elif gap == _ONE_MISSED_DAY and _freeze_available(state, state.last_day + _DAY):
            status = StreakStatus.FREEZE_PENDING
        else:
            status = StreakStatus.PAUSED
    alive = status not in {StreakStatus.NOT_STARTED, StreakStatus.PAUSED}
    return StreakView(
        days=state.current if alive else 0,
        longest=state.longest,
        status=status,
        freeze_available_this_week=freeze_free,
    )
