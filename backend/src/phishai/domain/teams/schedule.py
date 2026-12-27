"""Assigned training: its periods, and whether a person did each one.

Every date is a calendar day in the team's time zone. An assignment's periods are computed
from it, never stored: the first runs from the day it was created to its first due date,
and each later one from the day after a due date to the next, which keeps the first due
date's day of the month (the last day of a shorter month). A round counts for the period
its day falls in, so one round is never counted for two periods of one assignment.
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from phishai.domain.teams.errors import DueDateError
from phishai.domain.teams.model import TeamAssignment, TeamRepeat

# How far back a report goes, and the furthest ahead a first due date may be.
REPORT_DAYS = 730
MAX_DUE_DAYS = 366
# A period in the report started at most this long ago: the round days it needs are kept.
KEPT_DAYS = REPORT_DAYS + MAX_DUE_DAYS + 1

_MONTHS = {TeamRepeat.MONTHLY: 1, TeamRepeat.QUARTERLY: 3, TeamRepeat.YEARLY: 12}
_MONTHS_A_YEAR = 12


class TrainingStatus(StrEnum):
    DONE = "done"
    DONE_LATE = "done_late"
    TO_DO = "to_do"
    NOT_DONE = "not_done"
    NOT_EXPECTED = "not_expected"


@dataclass(frozen=True, slots=True)
class Period:
    assignment: TeamAssignment
    number: int  # from 0
    starts_on: date
    due_on: date

    @property
    def id(self) -> str:
        return f"{self.assignment.id}.{self.number}"


@dataclass(frozen=True, slots=True)
class Outcome:
    status: TrainingStatus
    rounds_done: int  # at most what was asked
    completed_on: date | None = None


def report_since(today: date) -> date:
    return today - timedelta(days=REPORT_DAYS)


def check_first_due(due: date, today: date) -> None:
    if not today <= due <= today + timedelta(days=MAX_DUE_DAYS):
        raise DueDateError


def due_date(assignment: TeamAssignment, number: int) -> date:
    first = assignment.first_due
    if number == 0:
        return first
    months = first.month - 1 + number * _MONTHS[assignment.repeat]
    year, month = first.year + months // _MONTHS_A_YEAR, months % _MONTHS_A_YEAR + 1
    return date(year, month, min(first.day, calendar.monthrange(year, month)[1]))


def periods(assignment: TeamAssignment, today: date) -> tuple[Period, ...]:
    """The periods that have started, oldest first, as far back as a report goes. Ending
    an assignment withdraws the period it ended in and every later one."""
    since = report_since(today)
    found: list[Period] = []
    starts, number = assignment.created_on, 0
    while starts <= today:
        due = due_date(assignment, number)
        if assignment.ended_on is not None and due >= assignment.ended_on:
            break
        if due >= since:
            found.append(Period(assignment, number, starts, due))
        if assignment.repeat is TeamRepeat.ONCE:
            break
        starts, number = due + timedelta(days=1), number + 1
    return tuple(found)


def running(assignment: TeamAssignment, today: date) -> bool:
    """Whether a period is still open today or another will follow."""
    if assignment.ended_on is not None:
        return False
    return assignment.repeat is not TeamRepeat.ONCE or today <= assignment.first_due


def outcome(period: Period, round_days: Sequence[date], joined_on: date, today: date) -> Outcome:
    """Whether a person did a period's training. `round_days` holds the day of each round
    that counts, oldest first."""
    needed = period.assignment.rounds
    # Only an assignment that does not repeat can be done late: otherwise a later round
    # belongs to the next period.
    late_allowed = period.assignment.repeat is TeamRepeat.ONCE
    counted = [
        d for d in round_days if d >= period.starts_on and (late_allowed or d <= period.due_on)
    ]
    done = min(len(counted), needed)
    if joined_on > period.due_on:
        return Outcome(TrainingStatus.NOT_EXPECTED, 0)
    if len(counted) >= needed:
        completed = counted[needed - 1]
        late = completed > period.due_on
        return Outcome(TrainingStatus.DONE_LATE if late else TrainingStatus.DONE, done, completed)
    open_ = today <= period.due_on
    return Outcome(TrainingStatus.TO_DO if open_ else TrainingStatus.NOT_DONE, done)
