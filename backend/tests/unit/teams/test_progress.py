"""What a round adds to a team's record, and the team accuracy figure
(phishai.domain.teams.progress, phishai.domain.teams.accuracy)."""

from datetime import UTC, date, datetime, timedelta
from itertools import permutations

import pytest

from phishai.domain.stored import revised
from phishai.domain.teams.accuracy import MIN_PEOPLE, MONTHS_SHOWN, figures, freeze
from phishai.domain.teams.model import MemberProgress, MonthTally, TeamState
from phishai.domain.teams.progress import FinishedRound, credited
from phishai.domain.teams.schedule import KEPT_DAYS
from tests.unit.teams.factories import joined, team

JOINED = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
PARIS = "Europe/Paris"


def finished(
    closed_at: datetime, *, opened_at: datetime | None = None, answered: int = 6, correct: int = 4
) -> FinishedRound:
    return FinishedRound(
        opened_at=opened_at or closed_at - timedelta(minutes=5),
        closed_at=closed_at,
        answered=answered,
        correct=correct,
    )


def test_a_round_is_kept_as_its_day_in_the_teams_zone_and_its_months_tally() -> None:
    late = datetime(2026, 3, 31, 22, 30, tzinfo=UTC)  # already April in Paris
    after = credited(MemberProgress(), finished(late), PARIS, JOINED, late)
    assert after is not None
    assert after.version == 1
    assert after.round_days == (date(2026, 4, 1),)
    assert after.months == (MonthTally(month="2026-04", answered=6, correct=4),)
    again = credited(after, finished(late + timedelta(hours=1)), PARIS, JOINED, late)
    assert again is not None
    assert again.round_days == (date(2026, 4, 1),) * 2
    assert again.months == (MonthTally(month="2026-04", answered=12, correct=8),)


def test_a_round_started_before_joining_is_never_shared() -> None:
    before = finished(JOINED + timedelta(minutes=3), opened_at=JOINED - timedelta(seconds=1))
    assert credited(MemberProgress(), before, PARIS, JOINED, JOINED) is None
    at_once = finished(JOINED + timedelta(minutes=3), opened_at=JOINED)
    assert credited(MemberProgress(), at_once, PARIS, JOINED, JOINED) is not None


def test_days_no_report_can_need_are_dropped() -> None:
    now = datetime(2029, 6, 15, 12, tzinfo=UTC)
    oldest = now.date() - timedelta(days=KEPT_DAYS)
    stored = MemberProgress(
        version=3,
        round_days=(oldest - timedelta(days=1), oldest),
        months=tuple(
            MonthTally(month=f"{2027 + n // 12}-{n % 12 + 1:02}", answered=1, correct=1)
            for n in range(20)
        ),
    )
    after = credited(stored, finished(now), "UTC", JOINED, now)
    assert after is not None
    assert after.round_days == (oldest, now.date())
    # The month being written, and those a report still shows.
    assert len(after.months) <= MONTHS_SHOWN + 2
    assert after.months[-1].month == "2029-06"


# The team figure


def people(count: int, **tallies: tuple[int, int]) -> dict[str, MemberProgress]:
    """`count` people who all did the same: month (m2026_04) -> answered, correct."""
    months = tuple(
        MonthTally(month=k[1:].replace("_", "-"), answered=a, correct=c)
        for k, (a, c) in tallies.items()
    )
    return {f"member-{n}": MemberProgress(version=1, months=months) for n in range(count)}


def _percent(state: TeamState, progress: dict[str, MemberProgress], today: date) -> object:
    return {f.month: f.percent for f in figures(state, progress, today)}


def test_a_month_shows_once_it_is_over_with_a_day_to_spare() -> None:
    progress = people(5, m2026_03=(10, 7))
    assert _percent(team(), progress, date(2026, 3, 31)) == {}
    assert _percent(team(), progress, date(2026, 4, 1)) == {}
    assert _percent(team(), progress, date(2026, 4, 2)) == {"2026-03": 70}


def test_a_month_with_fewer_people_than_the_minimum_has_no_figure() -> None:
    today = date(2026, 4, 2)
    few = people(MIN_PEOPLE - 1, m2026_03=(10, 7))
    assert _percent(team(), few, today) == {"2026-03": None}
    # Someone who answered nothing that month is not one of them.
    few["member-idle"] = MemberProgress(version=1)
    few["member-empty"] = MemberProgress(
        version=1, months=(MonthTally(month="2026-03", answered=0, correct=0),)
    )
    assert _percent(team(), few, today) == {"2026-03": None}


def test_months_start_with_the_teams_and_only_the_last_year_is_shown() -> None:
    found = figures(team(), {}, date(2026, 6, 2))
    assert [f.month for f in found] == ["2026-03", "2026-04", "2026-05"]
    long_after = figures(team(), {}, date(2028, 6, 2))
    assert len(long_after) == MONTHS_SHOWN
    assert long_after[-1].month == "2028-05"


@pytest.mark.parametrize("starting", [5, 6])
def test_nobody_leaving_changes_a_figure_already_shown(starting: int) -> None:
    today = date(2026, 4, 20)
    state = joined(team(), "one")
    progress = people(starting, m2026_03=(10, 7), m2026_04=(4, 1))
    progress["member-0"] = MemberProgress(
        version=1, months=(MonthTally(month="2026-03", answered=10, correct=0),)
    )
    before = _percent(state, progress, today)
    state = revised(state, accuracy=freeze(state, progress, today))
    del progress["member-0"]
    assert _percent(state, progress, today) == before
    # The month still running holds what is left, and shows only at its end: there never
    # was another figure to compare it with.
    later = _percent(state, progress, date(2026, 5, 2))
    assert later == {**before, "2026-04": 25 if starting == 6 else None}  # type: ignore[dict-item]


def test_a_month_kept_without_a_figure_never_gets_one() -> None:
    today = date(2026, 4, 2)
    progress = people(4, m2026_03=(10, 7))
    state = revised(team(), accuracy=freeze(team(), progress, today))
    assert _percent(state, people(9, m2026_03=(10, 7)), today) == {"2026-03": None}


def _tally(answered: int, correct: int) -> MemberProgress:
    month = MonthTally(month="2026-03", answered=answered, correct=correct)
    return MemberProgress(version=1, months=(month,))


def test_a_person_who_did_most_of_the_rounds_counts_no_more_than_anyone_else() -> None:
    """A manager knows how many rounds each person did. In a figure of all answers together
    one keen person's 240 answers would be nearly the figure; in this one each is a fifth."""
    today = date(2026, 4, 2)
    others = {f"member-{n}": _tally(8, 6) for n in range(4)}
    keen = _percent(team(), {**others, "member-vic": _tally(240, 96)}, today)
    once = _percent(team(), {**others, "member-vic": _tally(10, 4)}, today)
    assert keen == once == {"2026-03": 68}  # (4 * 75 + 40) / 5


def test_the_figure_does_not_depend_on_the_order_people_are_read_in() -> None:
    today = date(2026, 4, 2)
    tallies = [_tally(8, 1), _tally(7, 3), _tally(9, 5), _tally(11, 10), _tally(6, 1)]
    found = {
        str(_percent(team(), {f"member-{n}": t for n, t in enumerate(order)}, today))
        for order in permutations(tallies)
    }
    assert len(found) == 1
