from datetime import UTC
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from phishai.domain.progression.levels import (
    MAX_LEVEL,
    TITLES,
    level_for,
    level_progress,
    level_start,
    levels_gained,
    title_for,
    xp_to_advance,
)
from phishai.domain.progression.xp import DayLedger, answer_xp, round_bonus

from .factories import answers_of, closed

# The whole table: the total XP at which each level starts.
THRESHOLDS = {
    1: 0,
    2: 80,
    3: 180,
    4: 300,
    5: 440,
    6: 600,
    7: 780,
    8: 980,
    9: 1200,
    10: 1440,
    11: 1700,
    12: 1980,
    13: 2280,
    14: 2600,
    15: 2940,
    16: 3300,
    17: 3680,
    18: 4080,
    19: 4500,
    20: 4940,
}


def test_the_threshold_table_is_pinned() -> None:
    assert {level: level_start(level) for level in range(1, MAX_LEVEL + 1)} == THRESHOLDS


def test_each_step_is_eighty_plus_twenty_per_level() -> None:
    assert [xp_to_advance(n) for n in (1, 2, 10, 19)] == [80, 100, 260, 440]
    for n in range(1, MAX_LEVEL):
        assert level_start(n + 1) - level_start(n) == 80 + 20 * (n - 1)


@pytest.mark.parametrize(
    ("xp", "level"), [(0, 1), (79, 1), (80, 2), (439, 4), (440, 5), (4939, 19), (4940, 20)]
)
def test_level_for_total_xp(xp: int, level: int) -> None:
    assert level_for(xp) == level


def test_beyond_level_twenty_the_level_stays_and_xp_keeps_counting() -> None:
    progress = level_progress(100_000)
    assert (progress.level, progress.title, progress.total_xp) == (20, "Guardian", 100_000)
    assert progress.xp_into_level == 100_000 - 4940
    assert (progress.xp_for_next_level, progress.xp_to_next_level, progress.fraction) == (
        None,
        None,
        1.0,
    )


def test_progress_within_a_level() -> None:
    progress = level_progress(500)  # level 5 starts at 440, its step is 160
    assert (progress.level, progress.title, progress.xp_into_level) == (5, "Analyst", 60)
    assert (progress.xp_for_next_level, progress.xp_to_next_level) == (160, 100)
    assert progress.fraction == 60 / 160


@pytest.mark.parametrize(
    ("level", "title"),
    [
        (1, "Trainee"),
        (2, "Trainee"),
        (3, "Observer"),
        (4, "Observer"),
        (5, "Analyst"),
        (7, "Analyst"),
        (8, "Investigator"),
        (11, "Specialist"),
        (13, "Specialist"),
        (14, "Hunter"),
        (17, "Sentinel"),
        (19, "Sentinel"),
        (20, "Guardian"),
    ],
)
def test_title_is_the_highest_reached(level: int, title: str) -> None:
    assert title_for(level) == title


def test_title_levels_are_the_approved_ones() -> None:
    assert list(TITLES) == [1, 3, 5, 8, 11, 14, 17, 20]


def test_levels_gained_reports_every_level_crossed() -> None:
    assert levels_gained(70, 79) == ()
    assert levels_gained(70, 80) == (2,)
    assert levels_gained(0, 450) == (2, 3, 4, 5)
    assert levels_gained(4930, 9000) == (20,)
    assert levels_gained(9000, 9100) == ()


def test_inputs_are_validated() -> None:
    with pytest.raises(ValueError, match="negative"):
        level_for(-1)
    with pytest.raises(ValueError, match="never decreases"):
        levels_gained(100, 90)
    for bad in (0, 21):
        with pytest.raises(ValueError, match="levels run"):
            level_start(bad)
        with pytest.raises(ValueError, match="levels run"):
            title_for(bad)
    with pytest.raises(ValueError, match="next level"):
        xp_to_advance(20)


def test_level_invariants_over_random_xp() -> None:
    rng = Random(3)
    for _ in range(2000):
        xp = rng.randint(0, 8000)
        gain = rng.randint(0, 600)
        progress = level_progress(xp)
        assert level_start(progress.level) <= xp
        assert progress.level == MAX_LEVEL or xp < level_start(progress.level + 1)
        assert 0 <= progress.fraction <= 1
        assert level_for(xp + gain) >= progress.level
        gained = levels_gained(xp, xp + gain)
        assert len(gained) == level_for(xp + gain) - progress.level
        assert all(level_start(level) <= xp + gain for level in gained)


def _expected_day_xp(p: Fraction) -> Fraction:
    """One round a day of 8 fresh tier 1 items, 4 phishing and 4 legitimate, each right
    with chance p, through the real XP rules: 80 p for the answers and 20 in bonuses."""
    total = Fraction(0)
    for rights in product((True, False), repeat=8):
        answers = answers_of(rights[:4], rights[4:])
        chance = p ** sum(rights) * (1 - p) ** (8 - sum(rights))
        earned = sum(answer_xp(a) for a in answers)
        earned += round_bonus(closed(answers), ledger=DayLedger(), zone=UTC).total
        total += chance * earned
    return total


@pytest.mark.parametrize(
    ("p", "daily", "days"),
    [
        (Fraction(85, 100), 88, {2: 1, 5: 5, 10: 17, 20: 57}),
        (Fraction(60, 100), 68, {2: 2, 5: 7, 10: 22, 20: 73}),
    ],
)
def test_days_to_reach_a_level_at_one_round_a_day(
    p: Fraction, daily: int, days: dict[int, int]
) -> None:
    """Tier 1 throughout, so a lower bound: a learner who moves up earns 15 or 20 a call."""
    assert _expected_day_xp(p) == daily
    for level, day in days.items():
        assert level_for(daily * day) >= level
        assert level_for(daily * (day - 1)) < level


def test_progress_at_zero_xp() -> None:
    progress = level_progress(0)
    assert (progress.level, progress.title, progress.xp_into_level, progress.fraction) == (
        1,
        "Trainee",
        0,
        0.0,
    )
    assert (progress.xp_for_next_level, progress.xp_to_next_level) == (80, 80)


def test_only_levels_one_to_nineteen_have_a_next_level() -> None:
    with pytest.raises(ValueError, match=r"^levels 1 to 19 have a next level$"):
        xp_to_advance(0)
