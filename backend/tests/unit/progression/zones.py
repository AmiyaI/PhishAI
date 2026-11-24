"""Time zones and their clock changes, for the property tests.

Every IANA zone the machine has, and for each one the instants its UTC offset changed
between 1970 and 2037 (found by sampling the offset weekly and bisecting each change to the
second). The zone database comes from the system (or the tzdata package); with no database
the tests fail rather than pass on nothing.
"""

from datetime import UTC, datetime, timedelta, tzinfo
from functools import cache
from random import Random
from zoneinfo import ZoneInfo, available_timezones

# Zones the property tests always include: offsets of 30 and 45 minutes, both sides of the
# date line, daylight saving in both hemispheres (some changing at midnight, one by two
# hours, one by 30 minutes, one at 00:01 so the local date briefly runs backward), and
# zones that skipped a whole day.
REQUIRED = (
    "America/New_York",
    "Europe/London",
    "Australia/Sydney",
    "America/Santiago",
    "America/Sao_Paulo",
    "America/Havana",
    "America/St_Johns",
    "America/Goose_Bay",
    "Asia/Kolkata",
    "Asia/Kathmandu",
    "Asia/Tehran",
    "Australia/Lord_Howe",
    "Pacific/Chatham",
    "Antarctica/Troll",
    "Pacific/Kiritimati",
    "Pacific/Apia",
    "Pacific/Kwajalein",
    "Etc/GMT+12",
    "Etc/GMT-14",
    "UTC",
)

_FIRST = datetime(1970, 1, 1, tzinfo=UTC)
_LAST = datetime(2038, 1, 1, tzinfo=UTC)
_WEEK = timedelta(days=7)


@cache
def all_zones() -> tuple[str, ...]:
    names = sorted(available_timezones())
    if len(names) < 300 or not set(REQUIRED) <= set(names):
        raise AssertionError("the IANA time zone database is missing or incomplete")
    return tuple(names)


@cache
def zone(name: str) -> tzinfo:
    return ZoneInfo(name)


def _offset(at: datetime, name: str) -> timedelta | None:
    return at.astimezone(zone(name)).utcoffset()


@cache
def transitions(name: str) -> tuple[datetime, ...]:
    """Instants, in UTC and to the second, at which the zone's offset changed."""
    found = []
    week = _FIRST
    before = _offset(week, name)
    while week < _LAST:
        after_week = week + _WEEK
        after = _offset(after_week, name)
        if after != before:
            low, high = week, after_week
            while high - low > timedelta(seconds=1):
                middle = low + (high - low) / 2
                if _offset(middle, name) == before:
                    low = middle
                else:
                    high = middle
            found.append(high)
        week, before = after_week, after
    return tuple(found)


def transition_sites(per_zone: int, seed: int) -> list[tuple[str, datetime]]:
    """For every zone, up to `per_zone` of its offset changes: always the largest ones (a
    skipped day, a two hour change), the rest at random. Zones that never changed give one
    ordinary instant, so every zone is covered."""
    rng = Random(seed)
    sites = []
    for name in all_zones():
        changes = list(transitions(name))
        if not changes:
            sites.append((name, datetime(2026, 6, 1, tzinfo=UTC)))
            continue
        size = {
            change: abs(
                (_offset(change, name) or timedelta(0))
                - (_offset(change - timedelta(seconds=1), name) or timedelta(0))
            )
            for change in changes
        }
        biggest = sorted(changes, key=lambda change: (-size[change], change))[: per_zone // 2]
        rest = [change for change in changes if change not in biggest]
        picked = biggest + rng.sample(rest, min(len(rest), per_zone - len(biggest)))
        sites += [(name, change) for change in picked]
    return sites
