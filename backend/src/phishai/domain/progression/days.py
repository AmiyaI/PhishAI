"""Time: durations on UTC instants, calendar questions on local dates.

Two kinds of question, never mixed:
- A duration (a time limit, a grace period, a retake wait, a round's expiry) is arithmetic
  on UTC instants. Python adds a timedelta to an aware datetime on its wall clock, so 30
  minutes after 01:50 on the night clocks go back would be 90 elapsed minutes; every
  instant is therefore converted to UTC first (`utc`, and the `Instant` type, which every
  model field uses), where the wall clock and elapsed time agree.
- A calendar question (which local day is this, which ISO week, a date some months later)
  is answered on the local date of an instant in the learner's IANA zone (`local_date`).
  A gap between days is a count of local dates, never elapsed time divided by 24 hours.

The learner's day. The streak, the daily XP caps and the first round bonus all ask the same
question: is this a new day for the learner? `day_step` answers it for an instant and the
zone the learner gives (the zone is client supplied, so the answer must hold up against
someone changing it at will). The current day is kept as a DayMark: its local date and the
instant that date ended in the zone it was counted in. An instant starts a new day when
its local date, in the zone given now, is later than the counted date and later than every
local date in this zone that the counted day overlapped. So:
- in one zone this is plain calendar arithmetic: a new date is a new day, 23:59 and 00:01
  are two days, a 23 or 25 hour day across a clock change is one day;
- a new day always begins after the previous one ended in real time, so changing zone can
  never start a second day while the first is still running anywhere, and a date label is
  never counted twice;
- the days counted missed between two days are the local dates of the current zone that
  lie strictly between them and exist there (a date a zone skipped, as Samoa skipped
  30 December 2011, was not missed).
Consecutive days are therefore disjoint local days, each at least as long as the shortest
local day in the zone database (22 hours for any date from 2025 on, 17 hours since 1970),
which bounds how many days any sequence of zones can fit into a period; docs/progression.md
works out the numbers.
"""

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime

from phishai.domain.models import DomainModel
from phishai.domain.stored import StoredModel

_DAY = timedelta(days=1)
_TICK = timedelta(microseconds=1)


def utc(instant: datetime) -> datetime:
    """The same instant in UTC. Refuses a naive datetime: it names no instant."""
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("an instant needs a timezone aware datetime")
    return instant.astimezone(UTC)


Instant = Annotated[AwareDatetime, AfterValidator(utc)]


def local_date(instant: datetime, zone: tzinfo) -> date:
    """The learner's calendar date at `instant` in `zone`."""
    return utc(instant).astimezone(zone).date()


def day_start(day: date, zone: tzinfo) -> datetime:
    """The first instant of `day` in `zone`, in UTC. A midnight that a clock change skips
    resolves to the moment of the change; a date the zone skipped entirely starts where
    the next date does (see `day_exists`)."""
    return utc(datetime.combine(day, time(), tzinfo=zone))


def day_exists(day: date, zone: tzinfo) -> bool:
    return local_date(day_start(day, zone), zone) == day


def day_end(day: date, zone: tzinfo) -> datetime:
    """The first instant, in UTC, at which the local date in `zone` is later than `day`."""
    return day_start(day + _DAY, zone)


class DayMark(StoredModel):
    """The learner's current day: its local date and when it ended where it was counted."""

    day: date
    ends_at: Instant


class DayStep(DomainModel):
    day: date  # the local date of the instant, in the zone given
    new: bool  # whether the instant starts a new day
    missed: int  # local dates missed between the counted day and this one: 0, 1, or 2 for more
    missed_day: date | None = None  # the missed date, when exactly one was missed
    mark: DayMark  # the current day after this step (unchanged when not new)


_MORE_THAN_ONE = 2


def mark_day(instant: datetime, zone: tzinfo) -> DayMark:
    day = local_date(instant, zone)
    return DayMark(day=day, ends_at=day_end(day, zone))


def day_step(mark: DayMark | None, instant: datetime, zone: tzinfo) -> DayStep:
    """Whether `instant`, in the learner's `zone`, starts a new day after `mark`."""
    today = local_date(instant, zone)
    if mark is None:
        return DayStep(day=today, new=True, missed=0, mark=mark_day(instant, zone))
    covered = max(mark.day, local_date(mark.ends_at - _TICK, zone))
    if today <= covered:
        return DayStep(day=today, new=False, missed=0, mark=mark)
    missed: list[date] = []
    candidate = covered + _DAY
    while candidate < today and len(missed) < _MORE_THAN_ONE:
        if day_exists(candidate, zone):
            missed.append(candidate)
        candidate += _DAY
    return DayStep(
        day=today,
        new=True,
        missed=len(missed),
        missed_day=missed[0] if len(missed) == 1 else None,
        mark=mark_day(instant, zone),
    )
