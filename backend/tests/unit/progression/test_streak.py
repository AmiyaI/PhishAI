from datetime import UTC, date, datetime, timedelta, tzinfo
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.progression.streak import (
    MILESTONES,
    StreakChange,
    StreakState,
    StreakStatus,
    StreakUpdate,
    local_day,
    record_completion,
    streak_status,
)

NEW_YORK = ZoneInfo("America/New_York")
LOS_ANGELES = ZoneInfo("America/Los_Angeles")
TOKYO = ZoneInfo("Asia/Tokyo")
KIRITIMATI = ZoneInfo("Pacific/Kiritimati")  # UTC+14
PAGO_PAGO = ZoneInfo("Pacific/Pago_Pago")  # UTC-11
ZONES = (NEW_YORK, LOS_ANGELES, TOKYO, KIRITIMATI, PAGO_PAGO, ZoneInfo("Asia/Kolkata"), UTC)


def at(zone: tzinfo, year: int, month: int, day: int, *clock: int) -> datetime:
    """A local time; the clock is hour and minute and defaults to noon."""
    hour, minute = (*clock, 0) if len(clock) == 1 else (clock or (12, 0))
    return datetime(year, month, day, hour, minute, tzinfo=zone)


def play(*completions: tuple[datetime, tzinfo]) -> list[StreakUpdate]:
    state = StreakState()
    updates = []
    for instant, zone in completions:
        update = record_completion(state, instant, zone)
        updates.append(update)
        state = update.state
    return updates


def changes(updates: list[StreakUpdate]) -> list[StreakChange]:
    return [u.change for u in updates]


def daily(zone: tzinfo, start: date, days: int, hour: int = 12) -> list[tuple[datetime, tzinfo]]:
    return [
        (
            datetime.combine(start + timedelta(days=n), datetime.min.time(), zone)
            + timedelta(hours=hour),
            zone,
        )
        for n in range(days)
    ]


# One zone


def test_the_first_completion_starts_a_streak_of_one() -> None:
    (update,) = play((at(NEW_YORK, 2026, 11, 2), NEW_YORK))
    assert (update.change, update.state.current, update.state.longest) == (
        StreakChange.EXTENDED,
        1,
        1,
    )
    assert update.day == date(2026, 11, 2)


def test_consecutive_days_extend_and_the_same_day_counts_once() -> None:
    updates = play(
        (at(NEW_YORK, 2026, 11, 2, 9), NEW_YORK),
        (at(NEW_YORK, 2026, 11, 2, 22), NEW_YORK),
        (at(NEW_YORK, 2026, 11, 3, 7), NEW_YORK),
    )
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.EXTENDED,
    ]
    assert updates[-1].state.current == 2


def test_recording_the_same_completion_again_changes_nothing() -> None:
    first = play((at(NEW_YORK, 2026, 11, 2), NEW_YORK))[0]
    again = record_completion(first.state, at(NEW_YORK, 2026, 11, 2), NEW_YORK)
    assert again.change is StreakChange.ALREADY_COUNTED
    assert again.state == first.state


def test_local_midnight_separates_days_two_minutes_apart() -> None:
    updates = play(
        (at(NEW_YORK, 2026, 11, 2, 23, 59), NEW_YORK), (at(NEW_YORK, 2026, 11, 3, 0, 1), NEW_YORK)
    )
    assert updates[-1].state.current == 2


def test_one_missed_day_uses_the_weekly_freeze() -> None:
    # Monday and Wednesday of ISO week 46 of 2026; Tuesday is missed.
    updates = play((at(NEW_YORK, 2026, 11, 9), NEW_YORK), (at(NEW_YORK, 2026, 11, 11), NEW_YORK))
    last = updates[-1]
    assert last.change is StreakChange.FREEZE_USED
    assert last.frozen_day == date(2026, 11, 10)
    assert last.state.last_freeze_day == date(2026, 11, 10)
    assert last.state.current == 2  # the frozen day keeps the streak but does not add to it


def test_a_second_missed_day_in_the_same_iso_week_resets_but_keeps_the_longest() -> None:
    updates = play(
        (at(NEW_YORK, 2026, 11, 9), NEW_YORK),
        (at(NEW_YORK, 2026, 11, 11), NEW_YORK),  # Tuesday frozen
        (at(NEW_YORK, 2026, 11, 13), NEW_YORK),  # Thursday missed, same week
    )
    last = updates[-1]
    assert last.change is StreakChange.RESET
    assert (last.state.current, last.state.longest) == (1, 2)
    assert last.frozen_day is None
    assert last.state.last_freeze_day == date(2026, 11, 10)


def test_the_freeze_comes_back_the_next_iso_week() -> None:
    updates = play(
        (at(NEW_YORK, 2026, 11, 13), NEW_YORK),  # Friday, week 46
        (at(NEW_YORK, 2026, 11, 15), NEW_YORK),  # Saturday frozen, week 46
        (at(NEW_YORK, 2026, 11, 17), NEW_YORK),  # Monday 16th missed, week 47
    )
    assert changes(updates)[1:] == [StreakChange.FREEZE_USED, StreakChange.FREEZE_USED]
    assert updates[-1].state.current == 3


def test_two_missed_days_reset_even_with_a_freeze_available() -> None:
    updates = play((at(NEW_YORK, 2026, 11, 9), NEW_YORK), (at(NEW_YORK, 2026, 11, 12), NEW_YORK))
    assert updates[-1].change is StreakChange.RESET
    assert updates[-1].state.last_freeze_day is None


def test_milestones_are_reported_when_reached() -> None:
    updates = play(*daily(NEW_YORK, date(2026, 1, 1), 100))
    reached = [u.milestone for u in updates if u.milestone is not None]
    assert reached == list(MILESTONES) == [3, 7, 30, 100]
    assert updates[-1].state.current == 100


def test_a_milestone_reached_through_a_freeze_counts() -> None:
    updates = play(
        (at(NEW_YORK, 2026, 11, 9), NEW_YORK),
        (at(NEW_YORK, 2026, 11, 10), NEW_YORK),
        (at(NEW_YORK, 2026, 11, 12), NEW_YORK),
    )
    assert (updates[-1].change, updates[-1].milestone) == (StreakChange.FREEZE_USED, 3)


@pytest.mark.parametrize(
    "start",
    [date(2026, 3, 6), date(2026, 10, 30)],  # around the 8 March and 1 November changes
)
@pytest.mark.parametrize("hour", [0, 1, 2, 3, 23])
def test_daylight_saving_changes_never_skip_or_double_a_day(start: date, hour: int) -> None:
    completions = [
        (
            datetime.combine(start + timedelta(days=n), datetime.min.time(), NEW_YORK).replace(
                hour=hour
            ),
            NEW_YORK,
        )
        for n in range(5)
    ]
    updates = play(*completions)
    assert changes(updates) == [StreakChange.EXTENDED] * 5
    assert updates[-1].state.current == 5


def test_the_day_length_follows_the_local_clock_across_daylight_saving() -> None:
    # 1 November 2026 is 25 hours long in New York: 00:30 and 23:30 are the same day.
    updates = play(
        (at(NEW_YORK, 2026, 11, 1, 0, 30), NEW_YORK), (at(NEW_YORK, 2026, 11, 1, 23, 30), NEW_YORK)
    )
    assert updates[-1].change is StreakChange.ALREADY_COUNTED


# Zone changes


def test_moving_east_does_not_break_a_streak_the_old_zone_would_keep() -> None:
    # Monday evening in Los Angeles, then Wednesday morning in Tokyo, which is still Tuesday
    # afternoon in Los Angeles: no day was missed.
    updates = play(
        (at(LOS_ANGELES, 2026, 11, 16, 20), LOS_ANGELES), (at(TOKYO, 2026, 11, 18, 8), TOKYO)
    )
    assert updates[-1].change is StreakChange.EXTENDED
    assert updates[-1].state.last_freeze_day is None


def test_moving_east_does_not_count_a_day_early() -> None:
    # An hour after Monday's round in Los Angeles it is Tuesday in Tokyo, but Monday has not
    # ended where it was counted.
    updates = play(
        (at(LOS_ANGELES, 2026, 11, 16, 20), LOS_ANGELES), (at(TOKYO, 2026, 11, 17, 14), TOKYO)
    )
    assert updates[-1].change is StreakChange.ALREADY_COUNTED
    assert updates[-1].state.current == 1


def test_moving_west_never_counts_the_same_day_twice() -> None:
    updates = play(
        (at(TOKYO, 2026, 11, 17, 0, 30), TOKYO),  # Tuesday in Tokyo (Monday 07:30 in LA)
        (at(LOS_ANGELES, 2026, 11, 16, 9), LOS_ANGELES),  # Monday in Los Angeles
        (at(LOS_ANGELES, 2026, 11, 17, 10), LOS_ANGELES),  # Tuesday in Los Angeles
        (at(LOS_ANGELES, 2026, 11, 18, 10), LOS_ANGELES),  # Wednesday
    )
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.KEPT,
        StreakChange.ALREADY_COUNTED,
        StreakChange.EXTENDED,
    ]
    assert updates[-1].state.current == 2


def test_a_round_trip_never_breaks_a_daily_learner() -> None:
    # Tuesday in Tokyo, Tuesday in Los Angeles, back to Tokyo on Thursday morning (Wednesday
    # afternoon in Los Angeles).
    updates = play(
        (at(TOKYO, 2026, 11, 17, 20), TOKYO),
        (at(LOS_ANGELES, 2026, 11, 17, 10), LOS_ANGELES),
        (at(TOKYO, 2026, 11, 19, 8), TOKYO),
    )
    assert StreakChange.RESET not in changes(updates)
    assert updates[-1].frozen_day is None


def test_the_streak_property_holds_whatever_the_zones() -> None:
    """Completions at most 24 hours apart never break or freeze a streak, and a streak never
    grows faster than real time allows (two counted days in under a day at most once)."""
    rng = Random(2026)
    for _ in range(300):
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randint(0, 600_000))
        first = instant
        state = StreakState()
        counted = 0
        for _ in range(rng.randint(2, 40)):
            zone = rng.choice(ZONES)
            update = record_completion(state, instant, zone)
            assert update.change not in {StreakChange.RESET, StreakChange.FREEZE_USED}
            counted += update.change is StreakChange.EXTENDED
            state = update.state
            instant += timedelta(minutes=rng.randint(1, 24 * 60))
        elapsed_days = (instant - first) / timedelta(days=1)
        assert counted <= elapsed_days + 2
        assert state.current == counted


def test_streak_invariants_over_random_play() -> None:
    rng = Random(7)
    for _ in range(300):
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randint(0, 600_000))
        state = StreakState()
        for _ in range(rng.randint(1, 30)):
            zone = rng.choice(ZONES)
            update = record_completion(state, instant, zone)
            new = update.state
            assert new.longest >= max(state.longest, new.current)
            if update.change is StreakChange.RESET:
                assert new.current == 1
                assert update.milestone is None
            if update.change in {StreakChange.ALREADY_COUNTED, StreakChange.KEPT}:
                assert (new.current, new.last_day) == (state.current, state.last_day)
                again = record_completion(new, instant, zone)
                assert again.state == new
            if update.change is StreakChange.FREEZE_USED:
                assert update.frozen_day is not None
                assert new.current == state.current + 1
            state = new
            instant += timedelta(minutes=rng.randint(1, 5 * 24 * 60))


# Status for display


def test_status_through_a_week() -> None:
    state = play((at(NEW_YORK, 2026, 11, 9), NEW_YORK))[0].state
    views = {
        day: streak_status(state, at(NEW_YORK, 2026, 11, day, 18), NEW_YORK)
        for day in (9, 10, 11, 12)
    }
    assert views[9].status is StreakStatus.DONE_TODAY
    assert views[10].status is StreakStatus.DUE_TODAY
    assert views[11].status is StreakStatus.FREEZE_PENDING
    assert views[12].status is StreakStatus.PAUSED
    assert [views[d].days for d in (9, 10, 11, 12)] == [1, 1, 1, 0]
    assert views[12].longest == 1


def test_status_before_any_round_and_after_the_weekly_freeze() -> None:
    empty = streak_status(StreakState(), at(NEW_YORK, 2026, 11, 9), NEW_YORK)
    assert (empty.status, empty.days, empty.freeze_available_this_week) == (
        StreakStatus.NOT_STARTED,
        0,
        True,
    )
    frozen = play((at(NEW_YORK, 2026, 11, 9), NEW_YORK), (at(NEW_YORK, 2026, 11, 11), NEW_YORK))
    state = frozen[-1].state
    later = streak_status(state, at(NEW_YORK, 2026, 11, 13), NEW_YORK)
    assert (later.status, later.days, later.freeze_available_this_week) == (
        StreakStatus.PAUSED,
        0,
        False,
    )


# State and inputs


def test_local_day_needs_an_aware_instant() -> None:
    assert local_day(datetime(2026, 11, 23, 3, tzinfo=UTC), NEW_YORK) == date(2026, 11, 22)
    with pytest.raises(ValueError, match="timezone aware"):
        local_day(datetime(2026, 11, 23), NEW_YORK)  # noqa: DTZ001 - the case under test


@pytest.mark.parametrize(
    "fields",
    [
        {"current": 1, "longest": 1, "last_day": date(2026, 1, 1)},
        {
            "current": 0,
            "longest": 0,
            "last_day": date(2026, 1, 1),
            "day_ends_at": datetime(2026, 1, 2, tzinfo=UTC),
        },
        {
            "current": 2,
            "longest": 1,
            "last_day": date(2026, 1, 1),
            "day_ends_at": datetime(2026, 1, 2, tzinfo=UTC),
        },
    ],
)
def test_inconsistent_state_is_rejected(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StreakState.model_validate(fields)


def test_state_round_trips_through_json() -> None:
    state = play((at(NEW_YORK, 2026, 11, 9), NEW_YORK), (at(NEW_YORK, 2026, 11, 11), NEW_YORK))[
        -1
    ].state
    dumped = state.model_dump(mode="json")
    assert set(dumped) == {"current", "longest", "lastDay", "dayEndsAt", "lastFreezeDay"}
    assert StreakState.model_validate(dumped) == state
