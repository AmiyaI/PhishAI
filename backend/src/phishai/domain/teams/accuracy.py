"""The team's accuracy: one figure a month, that says nothing about any one person.

A total over a group gives a person away when two totals can be compared: the team's
figure before and after somebody's round, or with and without somebody who left. So there
is only ever one figure for a month. It appears when the month is over, by when no round
adds to it (a tally goes to the month it is written in, and the first day of the next month
is left for a write still on its way), and when somebody leaves, the figures of the months
that are over are kept as they were (`freeze`) before their numbers are erased. It needs at
least MIN_PEOPLE people who practised that month, it is a whole percentage, and how many
people or answers it was made of is not told.

It is the average of each person's own share of right answers, everyone counting the same.
A share of all the answers together would mostly be that of whoever practised most, and the
report says how many rounds each person did.
"""

from collections.abc import Mapping
from datetime import date, timedelta
from fractions import Fraction
from zoneinfo import ZoneInfo

from phishai.domain.progression.days import local_date
from phishai.domain.teams.model import MemberProgress, TeamAccuracyFigure, TeamState

MIN_PEOPLE = 5
MONTHS_SHOWN = 12
_MONTHS_A_YEAR = 12


def month_of(day: date) -> str:
    return f"{day.year:04}-{day.month:02}"


def _shifted(day: date, months: int) -> date:
    """The first day of the month `months` after the day's."""
    at = day.year * _MONTHS_A_YEAR + day.month - 1 + months
    return date(at // _MONTHS_A_YEAR, at % _MONTHS_A_YEAR + 1, 1)


def first_month_kept(today: date) -> str:
    """The oldest month whose tallies a report may still read."""
    return month_of(_shifted(today, -MONTHS_SHOWN - 1))


def _finished_months(state: TeamState, today: date) -> list[str]:
    """The months to show, oldest first: over for at least a day, since the team began."""
    running = _shifted(today - timedelta(days=1), 0)
    started = month_of(local_date(state.created_at, ZoneInfo(state.time_zone)))
    months = [month_of(_shifted(running, -n)) for n in range(MONTHS_SHOWN, 0, -1)]
    return [m for m in months if m >= started]


def _figure(progress: Mapping[str, MemberProgress], month: str) -> TeamAccuracyFigure:
    # Exact, so that the same shares always add up to the same figure, in any order.
    shares = [
        Fraction(m.correct, m.answered)
        for p in progress.values()
        for m in p.months
        if m.month == month and m.answered
    ]
    if len(shares) < MIN_PEOPLE:
        return TeamAccuracyFigure(month=month)
    return TeamAccuracyFigure(month=month, percent=round(100 * sum(shares) / len(shares)))


def figures(
    state: TeamState, progress: Mapping[str, MemberProgress], today: date
) -> tuple[TeamAccuracyFigure, ...]:
    """`progress` is every member's, by member id."""
    kept = {f.month: f for f in state.accuracy}
    return tuple(kept.get(m) or _figure(progress, m) for m in _finished_months(state, today))


# What a person's leaving writes into the team's record, before their numbers go: every
# figure a report shows today, as it stands. Months already kept stay as they were.
freeze = figures
