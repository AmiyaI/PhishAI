"""Levels: 20 of them, derived from total XP alone, so they never need storing.

Going from level n to n + 1 takes 80 + 20(n - 1) XP: a linear progression, where each level
asks a constant 20 XP more than the one before, the shape game design writing recommends for
a daily habit (early levels arrive within the first few rounds, later ones about every two
weeks), not an exponential one that turns into a grind. Level 2 comes in the first round,
level 20 after 4,940 XP, about two months of one round a day. Past level 20 the level stays
20 and total XP keeps counting. A title belongs to a band of levels and is the highest one
reached.
"""

from collections.abc import Mapping
from itertools import accumulate
from types import MappingProxyType
from typing import Annotated

from pydantic import Field

from phishai.domain.models import DomainModel
from phishai.domain.progression.items import Count

MAX_LEVEL = 20
FIRST_LEVEL_XP = 80
LEVEL_XP_INCREASE = 20

TITLES: Mapping[int, str] = MappingProxyType(
    {
        1: "Trainee",
        3: "Observer",
        5: "Analyst",
        8: "Investigator",
        11: "Specialist",
        14: "Hunter",
        17: "Sentinel",
        20: "Guardian",
    }
)


def xp_to_advance(level: int) -> int:
    """XP needed to go from `level` to the next one."""
    if not 1 <= level < MAX_LEVEL:
        raise ValueError(f"levels 1 to {MAX_LEVEL - 1} have a next level")
    return FIRST_LEVEL_XP + LEVEL_XP_INCREASE * (level - 1)


# Total XP at which each level starts: index 0 is level 1.
_STARTS: tuple[int, ...] = (0, *accumulate(xp_to_advance(n) for n in range(1, MAX_LEVEL)))


def level_start(level: int) -> int:
    """Total XP at which `level` is reached."""
    if not 1 <= level <= MAX_LEVEL:
        raise ValueError(f"levels run from 1 to {MAX_LEVEL}")
    return _STARTS[level - 1]


def _check_xp(total_xp: int) -> None:
    if total_xp < 0:
        raise ValueError("total XP cannot be negative")


def level_for(total_xp: int) -> int:
    _check_xp(total_xp)
    return sum(1 for start in _STARTS if start <= total_xp)


def title_for(level: int) -> str:
    if not 1 <= level <= MAX_LEVEL:
        raise ValueError(f"levels run from 1 to {MAX_LEVEL}")
    return TITLES[max(at for at in TITLES if at <= level)]


class LevelProgress(DomainModel):
    level: Annotated[int, Field(ge=1, le=MAX_LEVEL)]
    title: str
    total_xp: Count
    xp_into_level: Count
    xp_for_next_level: int | None  # the size of this level's step; None at the top level
    xp_to_next_level: int | None  # still to earn; None at the top level
    fraction: Annotated[float, Field(ge=0, le=1)]  # of the way to the next level; 1 at the top


def level_progress(total_xp: int) -> LevelProgress:
    level = level_for(total_xp)
    into = total_xp - level_start(level)
    if level == MAX_LEVEL:
        step = remaining = None
        fraction = 1.0
    else:
        step = xp_to_advance(level)
        remaining = step - into
        fraction = into / step
    return LevelProgress(
        level=level,
        title=title_for(level),
        total_xp=total_xp,
        xp_into_level=into,
        xp_for_next_level=step,
        xp_to_next_level=remaining,
        fraction=fraction,
    )


def levels_gained(before_xp: int, after_xp: int) -> tuple[int, ...]:
    """Every level reached by going from `before_xp` to `after_xp`, lowest first; empty when
    no level was crossed. One gain can cross several levels."""
    if after_xp < before_xp:
        raise ValueError("XP never decreases")
    return tuple(range(level_for(before_xp) + 1, level_for(after_xp) + 1))
