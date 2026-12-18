"""The time rules, checked at every clock change of every IANA zone the machine has."""

from datetime import UTC, date, datetime, timedelta, tzinfo
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.progression.days import (
    DayMark,
    day_end,
    day_exists,
    day_start,
    day_step,
    local_date,
    mark_day,
    utc,
)

from .zones import REQUIRED, all_zones, transition_sites, transitions, zone

NEW_YORK = ZoneInfo("America/New_York")
TICK = timedelta(microseconds=1)
DAY = timedelta(days=1)


def test_every_zone_is_available() -> None:
    assert len(all_zones()) >= 300
    assert set(REQUIRED) <= set(all_zones())


def test_instants_are_normalized_to_utc_and_naive_ones_refused() -> None:
    evening = datetime(2026, 11, 1, 1, 50, tzinfo=NEW_YORK)  # before clocks go back
    assert utc(evening) == datetime(2026, 11, 1, 5, 50, tzinfo=UTC)
    assert utc(evening).tzinfo is UTC
    with pytest.raises(ValueError, match="timezone aware"):
        utc(datetime(2026, 11, 1))  # noqa: DTZ001 - the case under test
    with pytest.raises(ValidationError):
        DayMark(day=date(2026, 11, 1), ends_at=datetime(2026, 11, 2))  # noqa: DTZ001
    mark = DayMark(day=date(2026, 11, 1), ends_at=datetime(2026, 11, 2, tzinfo=NEW_YORK))
    assert mark.ends_at == datetime(2026, 11, 2, 5, tzinfo=UTC)
    assert mark.ends_at.tzinfo is UTC


def test_local_date_follows_the_zone() -> None:
    instant = datetime(2026, 1, 1, 12, tzinfo=UTC)
    assert local_date(instant, ZoneInfo("Etc/GMT+12")) == date(2026, 1, 1)
    assert local_date(instant, ZoneInfo("Pacific/Kiritimati")) == date(2026, 1, 2)
    assert local_date(datetime(2026, 11, 23, 3, tzinfo=UTC), NEW_YORK) == date(2026, 11, 22)


def test_day_lengths_around_new_york_clock_changes() -> None:
    def hours(day: date) -> float:
        return (day_end(day, NEW_YORK) - day_start(day, NEW_YORK)) / timedelta(hours=1)

    assert hours(date(2026, 3, 8)) == 23
    assert hours(date(2026, 11, 1)) == 25
    assert hours(date(2026, 11, 2)) == 24


def test_samoa_skipped_the_30th_of_december_2011() -> None:
    apia = ZoneInfo("Pacific/Apia")
    assert not day_exists(date(2011, 12, 30), apia)
    assert day_exists(date(2011, 12, 29), apia)
    assert day_end(date(2011, 12, 29), apia) == day_start(date(2011, 12, 31), apia)
    assert local_date(day_end(date(2011, 12, 29), apia), apia) == date(2011, 12, 31)


SITES = transition_sites(per_zone=4, seed=2026)


def test_the_sites_cover_every_zone_and_their_largest_changes() -> None:
    assert {name for name, _ in SITES} == set(all_zones())
    assert len(SITES) > 1500
    apia = [at for name, at in SITES if name == "Pacific/Apia"]
    assert any(at.date() == date(2011, 12, 30) for at in apia)  # the skipped day
    assert transitions("UTC") == ()


def test_each_local_date_is_one_interval_from_its_start_to_its_end() -> None:
    """At every sampled clock change: a date that exists starts where the previous date
    ended, its start has that date, and the instant before it has an earlier one."""
    for name, change in SITES:
        tz = zone(name)
        first = local_date(change - 2 * DAY, tz)
        previous_end = None
        for offset in range(5):
            day = first + timedelta(days=offset)
            if not day_exists(day, tz):
                assert previous_end is None or day_start(day, tz) == previous_end, name
                continue
            start, end = day_start(day, tz), day_end(day, tz)
            assert local_date(start, tz) == day, (name, day)
            assert local_date(start - TICK, tz) < day, (name, day)
            assert local_date(end, tz) > day, (name, day)
            assert end > start, (name, day)
            assert previous_end is None or start == previous_end, (name, day)
            previous_end = end


def test_the_shortest_and_longest_local_days_from_2025_on() -> None:
    """The bounds docs/progression.md uses: from 2025 to 2037 every local date in every zone
    is 22 to 26 hours long (Antarctica/Troll changes its clocks by two hours)."""
    shortest, longest = timedelta(days=2), timedelta(0)
    for name in all_zones():
        tz = zone(name)
        for change in transitions(name):
            if change.year < 2025:
                continue
            for offset in range(-1, 2):
                day = local_date(change, tz) + timedelta(days=offset)
                if day_exists(day, tz):
                    length = day_end(day, tz) - day_start(day, tz)
                    shortest, longest = min(shortest, length), max(longest, length)
    assert (shortest, longest) == (timedelta(hours=22), timedelta(hours=26))


# The day step


def test_one_zone_is_plain_calendar_arithmetic() -> None:
    first = day_step(None, datetime(2026, 11, 2, 23, 59, tzinfo=NEW_YORK), NEW_YORK)
    assert (first.new, first.day, first.missed) == (True, date(2026, 11, 2), 0)
    later = day_step(first.mark, datetime(2026, 11, 2, 23, 59, 59, tzinfo=NEW_YORK), NEW_YORK)
    assert (later.new, later.mark) == (False, first.mark)
    midnight = day_step(first.mark, datetime(2026, 11, 3, 0, 1, tzinfo=NEW_YORK), NEW_YORK)
    assert (midnight.new, midnight.missed) == (True, 0)
    skipped = day_step(first.mark, datetime(2026, 11, 4, 12, tzinfo=NEW_YORK), NEW_YORK)
    assert (skipped.new, skipped.missed, skipped.missed_day) == (True, 1, date(2026, 11, 3))
    long_gap = day_step(first.mark, datetime(2027, 11, 4, 12, tzinfo=NEW_YORK), NEW_YORK)
    assert (long_gap.missed, long_gap.missed_day) == (2, None)


def test_a_new_day_never_begins_before_the_last_one_ended() -> None:
    """The client chooses the zone. An hour after Monday's round in Los Angeles it is
    Tuesday in Tokyo, but Monday has not ended where it was counted."""
    los_angeles, tokyo = ZoneInfo("America/Los_Angeles"), ZoneInfo("Asia/Tokyo")
    monday = mark_day(datetime(2026, 11, 16, 20, tzinfo=los_angeles), los_angeles)
    early = day_step(monday, datetime(2026, 11, 17, 14, tzinfo=tokyo), tokyo)
    assert early.new is False
    # Wednesday morning in Tokyo is Tuesday afternoon in Los Angeles: nothing was missed.
    next_day = day_step(monday, datetime(2026, 11, 18, 8, tzinfo=tokyo), tokyo)
    assert (next_day.new, next_day.missed) == (True, 0)
    # Moving west never counts the same day twice.
    tuesday = mark_day(datetime(2026, 11, 17, 0, 30, tzinfo=tokyo), tokyo)
    for instant in (
        datetime(2026, 11, 16, 9, tzinfo=los_angeles),
        datetime(2026, 11, 17, 10, tzinfo=los_angeles),
    ):
        assert not day_step(tuesday, instant, los_angeles).new


def test_hopping_across_the_date_line_never_reuses_a_date() -> None:
    east, west = ZoneInfo("Pacific/Kiritimati"), ZoneInfo("Etc/GMT+12")  # 26 hours apart
    mark = mark_day(datetime(2026, 1, 2, 0, 30, tzinfo=east), east)
    # 25 hours later it is still 1 or 2 January west of the date line: not a new day.
    assert not day_step(mark, mark.ends_at + timedelta(hours=10), west).new
    # 3 January west of the line begins 26 hours after 2 January ended in Kiritimati.
    step = day_step(mark, datetime(2026, 1, 3, 0, 30, tzinfo=west), west)
    assert (step.new, step.missed) == (True, 0)


def test_day_steps_over_random_zone_hopping() -> None:
    """Whatever the zones: a new day begins only after the counted day ended, each new date
    label is later than the last, and the step is idempotent."""
    rng = Random(31)
    names = list(REQUIRED) + rng.sample(all_zones(), 40)
    for _ in range(300):
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randint(0, 600_000))
        mark: DayMark | None = None
        for _ in range(rng.randint(2, 30)):
            tz = zone(rng.choice(names))
            step = day_step(mark, instant, tz)
            if mark is not None and step.new:
                assert utc(instant) >= mark.ends_at
                assert day_start(step.day, tz) >= mark.ends_at
                assert step.day > mark.day
            if mark is not None and not step.new:
                assert step.mark == mark
            assert day_step(step.mark, instant, tz).new is False
            mark = step.mark
            instant += timedelta(minutes=rng.randint(1, 40 * 60))


def test_a_step_that_is_not_a_new_day_misses_nothing() -> None:
    mark = mark_day(datetime(2026, 11, 2, 12, tzinfo=NEW_YORK), NEW_YORK)
    step = day_step(mark, datetime(2026, 11, 2, 18, tzinfo=NEW_YORK), NEW_YORK)
    assert (step.new, step.missed, step.missed_day) == (False, 0, None)


def test_zone_hopping_opens_at_most_three_days_in_24_hours_and_34_in_30_days() -> None:
    """Adversarial play: activity every few minutes to hours, reporting the zone that would
    open a new day soonest (or a random one). A day bonus or a streak day can therefore be
    had at most 3 times in any 24 elapsed hours and 34 times in 30 days, whatever the zones
    (in one zone 30 or 31)."""
    rng = Random(77)
    names = [
        "Etc/GMT+12",
        "Pacific/Kiritimati",
        "Pacific/Chatham",
        "Asia/Kathmandu",
        "America/St_Johns",
        "Antarctica/Troll",
        *rng.sample(all_zones(), 20),
    ]
    zones = [zone(name) for name in names]
    for trial in range(12):
        mark: DayMark | None = None
        instant = datetime(2026, 3, 1, tzinfo=UTC) + timedelta(hours=rng.randint(0, 5000))
        start = instant
        opened: list[datetime] = []
        while instant < start + timedelta(days=30):
            opening = [z for z in zones if day_step(mark, instant, z).new]
            tz = opening[0] if opening and trial % 2 == 0 else rng.choice(zones)
            step = day_step(mark, instant, tz)
            if step.new:
                opened.append(instant)
            mark = step.mark
            instant += timedelta(minutes=rng.choice([1, 7, 30, 90, 240, 600]))
        assert max(sum(d <= o < d + DAY for o in opened) for d in opened) <= 3
        assert len(opened) <= 34


def test_a_zone_that_names_no_offset_is_refused() -> None:
    class Nowhere(tzinfo):
        def utcoffset(self, dt: datetime | None) -> timedelta | None:
            return None

        def dst(self, dt: datetime | None) -> timedelta | None:
            return None

        def tzname(self, dt: datetime | None) -> str | None:
            return None

    with pytest.raises(ValueError, match="aware"):
        utc(datetime(2026, 1, 1, tzinfo=Nowhere()))
