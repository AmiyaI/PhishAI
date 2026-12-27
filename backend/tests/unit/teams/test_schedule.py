"""When assigned training is due, and whether a person did it (phishai.domain.teams.schedule)."""

from datetime import date, timedelta

import pytest

from phishai.domain.teams.errors import DueDateError
from phishai.domain.teams.model import TeamAssignment, TeamRepeat
from phishai.domain.teams.schedule import (
    REPORT_DAYS,
    TrainingStatus,
    check_first_due,
    due_date,
    outcome,
    periods,
    running,
)

CREATED = date(2026, 1, 10)


def assignment(
    first_due: date = date(2026, 1, 31),
    repeat: TeamRepeat = TeamRepeat.ONCE,
    *,
    rounds: int = 2,
    ended_on: date | None = None,
) -> TeamAssignment:
    return TeamAssignment(
        id="assignment-1",
        rounds=rounds,
        first_due=first_due,
        repeat=repeat,
        created_on=CREATED,
        ended_on=ended_on,
    )


def test_a_monthly_due_date_keeps_its_day_and_falls_back_to_the_end_of_a_short_month() -> None:
    monthly = assignment(date(2028, 1, 31), TeamRepeat.MONTHLY)
    assert [due_date(monthly, n) for n in range(5)] == [
        date(2028, 1, 31),
        date(2028, 2, 29),
        date(2028, 3, 31),
        date(2028, 4, 30),
        date(2028, 5, 31),
    ]


def test_quarterly_and_yearly_step_by_three_and_twelve_months() -> None:
    assert due_date(assignment(date(2026, 11, 30), TeamRepeat.QUARTERLY), 1) == date(2027, 2, 28)
    assert due_date(assignment(date(2028, 2, 29), TeamRepeat.YEARLY), 1) == date(2029, 2, 28)
    assert due_date(assignment(date(2028, 2, 29), TeamRepeat.YEARLY), 4) == date(2032, 2, 29)


def test_a_period_starts_the_day_after_the_one_before_is_due() -> None:
    monthly = assignment(repeat=TeamRepeat.MONTHLY)
    found = periods(monthly, date(2026, 3, 1))
    assert [(p.starts_on, p.due_on) for p in found] == [
        (CREATED, date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 31)),
    ]
    assert [p.id for p in found] == [f"assignment-1.{n}" for n in range(3)]


def test_a_period_that_has_not_started_is_not_shown() -> None:
    monthly = assignment(repeat=TeamRepeat.MONTHLY)
    assert len(periods(monthly, date(2026, 1, 31))) == 1
    assert len(periods(monthly, date(2026, 2, 1))) == 2


def test_an_assignment_that_does_not_repeat_has_one_period_for_good() -> None:
    assert len(periods(assignment(), date(2027, 12, 1))) == 1


def test_ending_withdraws_the_running_period_and_keeps_the_finished_ones() -> None:
    ended = assignment(repeat=TeamRepeat.MONTHLY, ended_on=date(2026, 2, 28))
    assert [p.due_on for p in periods(ended, date(2026, 6, 1))] == [date(2026, 1, 31)]


def test_periods_older_than_the_report_are_dropped() -> None:
    today = date(2030, 1, 15)
    found = periods(assignment(repeat=TeamRepeat.MONTHLY), today)
    assert found[0].due_on >= today - timedelta(days=REPORT_DAYS)
    assert found[0].due_on - timedelta(days=31) < today - timedelta(days=REPORT_DAYS)
    assert found[0].id == "assignment-1.24"  # numbered from the first, whatever is shown


def test_an_assignment_runs_until_its_last_due_date_or_its_end() -> None:
    assert running(assignment(), date(2026, 1, 31))
    assert not running(assignment(), date(2026, 2, 1))
    assert running(assignment(repeat=TeamRepeat.YEARLY), date(2036, 2, 1))
    assert not running(assignment(ended_on=CREATED), CREATED)


@pytest.mark.parametrize(
    ("days", "today", "status", "completed"),
    [
        ([12, 20], 25, TrainingStatus.DONE, 20),
        ([12, 31], 40, TrainingStatus.DONE, 31),  # on the due date is in time
        ([12], 31, TrainingStatus.TO_DO, None),
        ([12], 32, TrainingStatus.NOT_DONE, None),
        ([12, 35], 40, TrainingStatus.DONE_LATE, 35),
        ([5, 6], 25, TrainingStatus.TO_DO, None),  # before it was assigned
        ([], 25, TrainingStatus.TO_DO, None),
        ([12, 12, 12], 25, TrainingStatus.DONE, 12),
    ],
)
def test_the_outcome_of_one_period(
    days: list[int], today: int, status: TrainingStatus, completed: int | None
) -> None:
    def day(n: int) -> date:
        return date(2026, 1, 1) + timedelta(days=n - 1)

    (period,) = periods(assignment(), day(today))
    found = outcome(period, [day(n) for n in days], CREATED, day(today))
    assert found.status is status
    assert found.completed_on == (day(completed) if completed else None)


def test_a_round_after_the_due_date_of_repeating_training_counts_for_the_next_period() -> None:
    first, second = periods(assignment(repeat=TeamRepeat.MONTHLY), date(2026, 2, 10))
    days = [date(2026, 1, 20), date(2026, 2, 2), date(2026, 2, 3)]
    assert outcome(first, days, CREATED, date(2026, 2, 10)).status is TrainingStatus.NOT_DONE
    assert outcome(second, days, CREATED, date(2026, 2, 10)).status is TrainingStatus.DONE


def test_someone_who_joined_after_the_due_date_was_not_expected_to_do_it() -> None:
    (period,) = periods(assignment(), date(2026, 3, 1))
    late = outcome(period, [date(2026, 2, 2), date(2026, 2, 3)], date(2026, 2, 1), date(2026, 3, 1))
    assert late.status is TrainingStatus.NOT_EXPECTED
    assert late.completed_on is None
    on_the_day = outcome(period, [], date(2026, 1, 31), date(2026, 3, 1))
    assert on_the_day.status is TrainingStatus.NOT_DONE


def test_rounds_done_are_counted_up_to_what_was_asked() -> None:
    (period,) = periods(assignment(), date(2026, 1, 25))
    assert outcome(period, [date(2026, 1, 12)], CREATED, date(2026, 1, 25)).rounds_done == 1
    many = [date(2026, 1, 12)] * 5
    assert outcome(period, many, CREATED, date(2026, 1, 25)).rounds_done == 2


def test_the_first_due_date_is_from_today_to_a_year_ahead() -> None:
    today = date(2026, 1, 10)
    check_first_due(today, today)
    check_first_due(date(2027, 1, 10), today)
    for wrong in (date(2026, 1, 9), date(2027, 1, 12)):
        with pytest.raises(DueDateError):
            check_first_due(wrong, today)
