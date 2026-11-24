from datetime import UTC, date, datetime, time, timedelta, tzinfo
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.progression.achievements import AchievementStats, award, record_streak
from phishai.domain.progression.days import day_exists, day_start, local_date, mark_day
from phishai.domain.progression.rounds import ClosedRound
from phishai.domain.progression.streak import (
    MILESTONES,
    StreakChange,
    StreakState,
    StreakStatus,
    StreakUpdate,
    record_completion,
    streak_status,
)

from .factories import answers_of, closed
from .zones import all_zones, transition_sites, zone

NEW_YORK = ZoneInfo("America/New_York")
LOS_ANGELES = ZoneInfo("America/Los_Angeles")
TOKYO = ZoneInfo("Asia/Tokyo")
DAY = timedelta(days=1)
FULL = tuple(answers_of([True] * 4, [True] * 4))


def at(zone_: tzinfo, year: int, month: int, day: int, *clock: int) -> datetime:
    """A local time; the clock is hour and minute and defaults to noon."""
    hour, minute = (*clock, 0) if len(clock) == 1 else (clock or (12, 0))
    return datetime(year, month, day, hour, minute, tzinfo=zone_)


def finished(instant: datetime) -> ClosedRound:
    return closed(FULL, at=instant)


def play(*completions: tuple[datetime, tzinfo]) -> list[StreakUpdate]:
    state = StreakState()
    updates = []
    for instant, zone_ in completions:
        update = record_completion(state, finished(instant), zone_)
        updates.append(update)
        state = update.state
    return updates


def changes(updates: list[StreakUpdate]) -> list[StreakChange]:
    return [u.change for u in updates]


def in_new_york(*days: tuple[int, ...]) -> list[StreakUpdate]:
    """Completions in New York on (year, month, day) or (year, month, day, hour, minute)."""
    return play(*((at(NEW_YORK, *day), NEW_YORK) for day in days))


# One zone


def test_the_first_completion_starts_a_streak_of_one() -> None:
    (update,) = in_new_york((2026, 11, 2))
    assert (update.change, update.state.current, update.state.longest) == (
        StreakChange.EXTENDED,
        1,
        1,
    )
    assert update.day == date(2026, 11, 2)


def test_consecutive_days_extend_and_the_same_day_counts_once() -> None:
    updates = in_new_york((2026, 11, 2, 9, 0), (2026, 11, 2, 22, 0), (2026, 11, 3, 7, 0))
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.EXTENDED,
    ]
    assert updates[-1].state.current == 2


def test_recording_the_same_round_again_changes_nothing() -> None:
    first = in_new_york((2026, 11, 2))[0]
    again = record_completion(first.state, finished(at(NEW_YORK, 2026, 11, 2)), NEW_YORK)
    assert again.change is StreakChange.ALREADY_COUNTED
    assert again.state == first.state


def test_local_midnight_separates_days_two_minutes_apart() -> None:
    updates = in_new_york((2026, 11, 2, 23, 59), (2026, 11, 3, 0, 1))
    assert updates[-1].state.current == 2


def test_an_abandoned_or_tiny_round_never_extends_a_streak() -> None:
    start = in_new_york((2026, 11, 2))[0].state
    tomorrow = at(NEW_YORK, 2026, 11, 3)
    one_unanswered = (
        *FULL[:7],
        answers_of([], [True], prefix="u")[0].model_copy(
            update={"verdict": None, "seconds_taken": None}
        ),
    )
    rounds = {
        "one item unanswered": closed(one_unanswered, at=tomorrow),
        "finished after it expired": closed(FULL, at=tomorrow, minutes=31),
        "two of a class": closed(answers_of([True] * 6, [True] * 2), at=tomorrow),
    }
    for name, round_ in rounds.items():
        update = record_completion(start, round_, NEW_YORK)
        assert (update.change, update.state) == (StreakChange.NOT_COUNTED, start), name
        assert update.day == date(2026, 11, 3)


def test_a_round_of_items_already_seen_never_extends_a_streak() -> None:
    """Review (Codex 3): a finished round of 4 + 4 items all seen before extended the streak,
    so repeating one on successive dates built streak achievements. The streak rewards
    showing up for a real round: the same rounds that earn the round bonus."""
    state = StreakState()
    stats = AchievementStats()
    for day in range(1, 8):
        stale = closed(
            answers_of([True] * 4, [True] * 4, fresh=False), at=at(NEW_YORK, 2026, 11, day)
        )
        update = record_completion(state, stale, NEW_YORK)
        assert (update.change, update.state) == (StreakChange.NOT_COUNTED, state)
        stats = award(record_streak(stats, update.state.current)).stats
    assert stats.earned == ()
    two_fresh = closed(
        answers_of([True] * 4, [True] * 2) + answers_of([], [True] * 2, prefix="s", fresh=False),
        at=at(NEW_YORK, 2026, 11, 9),
    )
    assert record_completion(state, two_fresh, NEW_YORK).change is StreakChange.NOT_COUNTED


def test_one_missed_day_uses_the_weekly_freeze() -> None:
    # Monday and Wednesday of ISO week 46 of 2026; Tuesday is missed.
    last = in_new_york((2026, 11, 9), (2026, 11, 11))[-1]
    assert last.change is StreakChange.FREEZE_USED
    assert last.frozen_day == date(2026, 11, 10)
    assert last.state.last_freeze_day == date(2026, 11, 10)
    assert last.state.current == 2  # the frozen day keeps the streak but does not add to it


def test_a_second_missed_day_in_the_same_iso_week_resets_but_keeps_the_longest() -> None:
    last = in_new_york((2026, 11, 9), (2026, 11, 11), (2026, 11, 13))[-1]
    assert last.change is StreakChange.RESET
    assert (last.state.current, last.state.longest) == (1, 2)
    assert last.frozen_day is None
    assert last.state.last_freeze_day == date(2026, 11, 10)


def test_the_freeze_comes_back_the_next_iso_week() -> None:
    # Friday of week 46, Saturday frozen; Monday the 16th (week 47) missed.
    updates = in_new_york((2026, 11, 13), (2026, 11, 15), (2026, 11, 17))
    assert changes(updates)[1:] == [StreakChange.FREEZE_USED, StreakChange.FREEZE_USED]
    assert updates[-1].state.current == 3


def test_the_freeze_week_is_the_iso_year_and_week_not_the_week_number() -> None:
    # 30 December 2024 is in ISO week 1 of 2025; 29 December 2025 is in week 1 of 2026.
    assert date(2024, 12, 30).isocalendar()[:2] == (2025, 1)
    assert date(2025, 12, 29).isocalendar()[:2] == (2026, 1)
    state = StreakState(
        current=3,
        longest=3,
        day=mark_day(at(NEW_YORK, 2025, 12, 28), NEW_YORK),
        last_freeze_day=date(2024, 12, 30),
    )
    update = record_completion(state, finished(at(NEW_YORK, 2025, 12, 30)), NEW_YORK)
    assert (update.change, update.frozen_day) == (StreakChange.FREEZE_USED, date(2025, 12, 29))
    # And a freeze used on 29 December 2025 covers ISO week 1 of 2026, which runs into January.
    used = update.state.model_copy(update={"day": mark_day(at(NEW_YORK, 2026, 1, 1), NEW_YORK)})
    again = record_completion(used, finished(at(NEW_YORK, 2026, 1, 3)), NEW_YORK)
    assert again.change is StreakChange.RESET


def test_two_missed_days_reset_even_with_a_freeze_available() -> None:
    updates = in_new_york((2026, 11, 9), (2026, 11, 12))
    assert updates[-1].change is StreakChange.RESET
    assert updates[-1].state.last_freeze_day is None


def test_milestones_are_reported_when_reached() -> None:
    start = date(2026, 1, 1)
    updates = play(
        *((datetime.combine(start + n * DAY, time(12), NEW_YORK), NEW_YORK) for n in range(100))
    )
    reached = [u.milestone for u in updates if u.milestone is not None]
    assert reached == list(MILESTONES) == [3, 7, 30, 100]
    assert updates[-1].state.current == 100


def test_a_milestone_reached_through_a_freeze_counts() -> None:
    last = in_new_york((2026, 11, 9), (2026, 11, 10), (2026, 11, 12))[-1]
    assert (last.change, last.milestone) == (StreakChange.FREEZE_USED, 3)


# Daylight saving: dates, never elapsed hours (both reviews' reproductions)


def test_a_missed_day_before_clocks_go_forward_uses_the_freeze() -> None:
    # 8 March 2026 was missed; 00:30 on the 9th is only 23.5 hours after the 7th ended.
    last = in_new_york((2026, 3, 7, 12, 0), (2026, 3, 9, 0, 30))[-1]
    assert (last.change, last.frozen_day, last.state.current) == (
        StreakChange.FREEZE_USED,
        date(2026, 3, 8),
        2,
    )


def test_two_missed_days_across_clocks_going_forward_reset() -> None:
    last = in_new_york((2026, 3, 6, 12, 0), (2026, 3, 9, 0, 0))[-1]
    assert (last.change, last.state.current, last.frozen_day) == (StreakChange.RESET, 1, None)


def test_the_day_length_follows_the_local_clock_across_daylight_saving() -> None:
    # 1 November 2026 is 25 hours long in New York: 00:30 and 23:30 are the same day.
    last = in_new_york((2026, 11, 1, 0, 30), (2026, 11, 1, 23, 30))[-1]
    assert last.change is StreakChange.ALREADY_COUNTED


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
    updates = play(
        (at(LOS_ANGELES, 2026, 11, 16, 20), LOS_ANGELES), (at(TOKYO, 2026, 11, 17, 14), TOKYO)
    )
    assert (updates[-1].change, updates[-1].state.current) == (StreakChange.ALREADY_COUNTED, 1)


def test_moving_west_never_counts_the_same_day_twice() -> None:
    updates = play(
        (at(TOKYO, 2026, 11, 17, 0, 30), TOKYO),  # Tuesday in Tokyo (Monday 07:30 in LA)
        (at(LOS_ANGELES, 2026, 11, 16, 9), LOS_ANGELES),  # Monday in Los Angeles
        (at(LOS_ANGELES, 2026, 11, 17, 10), LOS_ANGELES),  # Tuesday in Los Angeles
        (at(LOS_ANGELES, 2026, 11, 18, 10), LOS_ANGELES),  # Wednesday
    )
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.EXTENDED,
    ]
    assert updates[-1].state.current == 2


def test_a_round_trip_across_the_world_costs_at_most_the_weekly_freeze() -> None:
    """Tuesday evening in Tokyo, Tuesday morning in Los Angeles (already counted: Tokyo's
    Tuesday was counted), back in Tokyo on Thursday. Wednesday in Tokyo had no counted
    round, so it takes the freeze: a round in a zone to the west never stretches the
    counted day, or two rounds every other day could keep a daily streak."""
    updates = play(
        (at(TOKYO, 2026, 11, 17, 20), TOKYO),
        (at(LOS_ANGELES, 2026, 11, 17, 10), LOS_ANGELES),
        (at(TOKYO, 2026, 11, 19, 8), TOKYO),
    )
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.FREEZE_USED,
    ]
    assert (updates[-1].frozen_day, updates[-1].state.current) == (date(2026, 11, 18), 2)


def test_flying_east_can_delay_a_day_but_never_breaks_the_streak() -> None:
    london = ZoneInfo("Europe/London")
    updates = play(
        (at(NEW_YORK, 2026, 11, 16, 20), NEW_YORK),  # Monday in New York
        (at(london, 2026, 11, 17, 18), london),  # Tuesday in London: Monday had not ended
        (at(london, 2026, 11, 18, 18), london),  # Wednesday
    )
    assert changes(updates) == [
        StreakChange.EXTENDED,
        StreakChange.ALREADY_COUNTED,
        StreakChange.EXTENDED,
    ]


# Properties at clock changes, in every zone


def _instant_on(day: date, tz: tzinfo, rng: Random) -> datetime | None:
    """A random instant whose local date is `day`, or None if the zone skipped that date."""
    if not day_exists(day, tz):
        return None
    for _ in range(20):
        wall = datetime.combine(day, time(rng.randrange(24), rng.randrange(60)), tz)
        if local_date(wall, tz) == day:
            return wall
    return day_start(day, tz)


def _dates_around(change: datetime, tz: tzinfo) -> list[date]:
    first = local_date(change - 3 * DAY, tz)
    return [first + n * DAY for n in range(7) if day_exists(first + n * DAY, tz)]


SITES = transition_sites(per_zone=4, seed=7)


def test_consecutive_local_dates_extend_by_exactly_one_in_every_zone() -> None:
    rng = Random(1)
    for name, change in SITES:
        tz = zone(name)
        state = StreakState()
        for count, day in enumerate(_dates_around(change, tz), start=1):
            instant = _instant_on(day, tz, rng)
            assert instant is not None
            update = record_completion(state, finished(instant), tz)
            assert (update.change, update.day) == (StreakChange.EXTENDED, day), (name, day)
            assert update.state.current == count, (name, day)
            state = update.state
            again = _instant_on(day, tz, rng)
            assert again is not None
            repeat = record_completion(state, finished(again), tz)
            assert repeat.change is StreakChange.ALREADY_COUNTED, (name, day)


def test_skipping_one_local_date_uses_the_freeze_and_two_reset_in_every_zone() -> None:
    rng = Random(2)
    for name, change in SITES:
        tz = zone(name)
        days = _dates_around(change, tz)
        for gap, expected in ((2, StreakChange.FREEZE_USED), (3, StreakChange.RESET)):
            for start in range(len(days) - gap):
                first, second = days[start], days[start + gap]
                first_at, second_at = _instant_on(first, tz, rng), _instant_on(second, tz, rng)
                assert first_at is not None
                assert second_at is not None
                update = play((first_at, tz), (second_at, tz))[-1]
                assert update.change is expected, (name, first, second)
                if expected is StreakChange.FREEZE_USED:
                    assert update.frozen_day == days[start + 1], (name, first)
                    assert update.state.current == 2


def test_no_sequence_counts_a_local_date_twice_in_any_zone() -> None:
    rng = Random(3)
    for name in all_zones():
        tz = zone(name)
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=rng.randint(0, 9000))
        state = StreakState()
        counted: list[date] = []
        for _ in range(12):
            update = record_completion(state, finished(instant), tz)
            if update.change in {StreakChange.EXTENDED, StreakChange.FREEZE_USED}:
                counted.append(update.day)
            state = update.state
            instant += timedelta(minutes=rng.randint(1, 50 * 60))
        assert counted == sorted(set(counted)), name
        assert state.current <= len(counted)


def test_streak_invariants_over_random_zone_hopping() -> None:
    rng = Random(7)
    names = rng.sample(all_zones(), 60)
    for _ in range(300):
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randint(0, 600_000))
        state = StreakState()
        labels: list[date] = []
        for _ in range(rng.randint(1, 30)):
            tz = zone(rng.choice(names))
            update = record_completion(state, finished(instant), tz)
            new = update.state
            assert new.longest >= max(state.longest, new.current)
            if update.change is StreakChange.RESET:
                assert (new.current, update.milestone) == (1, None)
            if update.change is StreakChange.ALREADY_COUNTED:
                assert new == state
            else:
                labels.append(update.day)
                assert record_completion(new, finished(instant), tz).state == new
            if update.change is StreakChange.FREEZE_USED:
                assert update.frozen_day is not None
                assert new.current == state.current + 1
            state = new
            instant += timedelta(minutes=rng.randint(1, 5 * 24 * 60))
        assert labels == sorted(set(labels))


# Status for display


def test_status_through_a_week() -> None:
    state = in_new_york((2026, 11, 9))[0].state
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
    state = in_new_york((2026, 11, 9), (2026, 11, 11))[-1].state
    later = streak_status(state, at(NEW_YORK, 2026, 11, 13), NEW_YORK)
    assert (later.status, later.days, later.freeze_available_this_week) == (
        StreakStatus.PAUSED,
        0,
        False,
    )


# State


@pytest.mark.parametrize(
    "fields",
    [
        {"current": 0, "longest": 0, "day": {"day": "2026-01-01", "endsAt": "2026-01-02T00:00Z"}},
        {"current": 1, "longest": 1},
        {
            "current": 2,
            "longest": 1,
            "day": {"day": "2026-01-01", "endsAt": "2026-01-02T00:00Z"},
        },
    ],
)
def test_inconsistent_state_is_rejected(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StreakState.model_validate(fields)


def test_state_round_trips_through_json() -> None:
    state = in_new_york((2026, 11, 9), (2026, 11, 11))[-1].state
    dumped = state.model_dump(mode="json")
    assert set(dumped) == {"current", "longest", "day", "lastFreezeDay"}
    assert set(dumped["day"]) == {"day", "endsAt"}
    assert StreakState.model_validate(dumped) == state


def test_a_new_streak_is_all_zero() -> None:
    state = StreakState()
    assert (state.current, state.longest, state.day, state.last_freeze_day) == (0, 0, None, None)
