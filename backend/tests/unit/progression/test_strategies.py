"""Responders with and without discrimination, through the real round and XP rules.

Every simulated learner starts as a new account and plays tier 1 rounds of 8 fresh items
with 3, 4 or 5 legitimate ones (the composer's split), at a plausible speed, for 30 days.
A responder with no discrimination (always one verdict, alternating, random) must earn
nothing or next to nothing, whatever the volume; accurate play must earn steadily, and no
one more than 300 XP a day.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from math import comb
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.rounds import (
    Answer,
    ServedItem,
    close_round,
    compose_round,
    open_round,
)
from phishai.domain.progression.skill import (
    expected_success,
    initial_skill,
    preferred_tiers,
    record_round,
)
from phishai.domain.progression.xp import DayLedger, RecentCalls, round_xp

from .factories import LEGITIMATE, PHISHING, SLOW, item, other

Strategy = Callable[[Verdict, int], Verdict]
START = datetime(2026, 1, 5, 8, tzinfo=UTC)
DAYS = 30


def strategies(rng: Random) -> dict[str, Strategy]:
    return {
        "perfect": lambda answer, _: answer,
        "accurate (85 percent)": lambda a, _: a if rng.random() < 0.85 else other(a),
        "beginner (70 percent)": lambda a, _: a if rng.random() < 0.70 else other(a),
        "random": lambda _, __: rng.choice((PHISHING, LEGITIMATE)),
        "always phishing": lambda _, __: PHISHING,
        "always legitimate": lambda _, __: LEGITIMATE,
        "alternating": lambda _, index: PHISHING if index % 2 == 0 else LEGITIMATE,
    }


def play(name: str, rounds_per_day: int, seed: int) -> list[int]:
    """XP earned on each of 30 days."""
    rng = Random(seed)
    strategy = strategies(rng)[name]
    ledger, calls = DayLedger(), RecentCalls()
    daily = []
    number = 0
    for day in range(DAYS):
        earned = 0
        for n in range(rounds_per_day):
            legitimate = rng.randint(3, 5)
            truths = [PHISHING] * (8 - legitimate) + [LEGITIMATE] * legitimate
            rng.shuffle(truths)
            answers = []
            for index, truth in enumerate(truths):
                number += 1
                answers.append(
                    AnsweredItem(
                        item=item(f"i{number}", answer=truth),
                        fresh=True,
                        content_chars=300,
                        verdict=strategy(truth, index),
                        seconds_taken=SLOW,
                    )
                )
            closed_at = START + timedelta(days=day, minutes=5 * n)
            round_ = close_round(
                open_round(
                    [ServedItem(item=a.item, fresh=True, content_chars=300) for a in answers],
                    round_id=f"r{number}",
                    opened_at=closed_at - timedelta(minutes=4),
                ),
                {
                    a.item.id: Answer(verdict=a.verdict, seconds_taken=SLOW)
                    for a in answers
                    if a.verdict
                },
                closed_at,
            )
            result = round_xp(round_, ledger=ledger, calls=calls, zone=UTC)
            ledger, calls = result.ledger, result.calls
            earned += result.total
        daily.append(earned)
    return daily


NON_DISCRIMINATING = ("random", "always phishing", "always legitimate", "alternating")
# 30 day totals of one seeded run per volume, pinned exactly: the answers depend only on
# the seed, so these move only if the rules do. The means over many seeds are in
# docs/progression.md (for example accurate play at one round a day: 2,562).
PINNED = {
    1: {
        "perfect": 3000,
        "accurate (85 percent)": 2510,
        "beginner (70 percent)": 2180,
        "random": 0,
        "always phishing": 0,
        "always legitimate": 0,
        "alternating": 0,
    },
    10: {
        "perfect": 9000,
        "accurate (85 percent)": 7870,
        "beginner (70 percent)": 6310,
        "random": 0,
        "always phishing": 0,
        "always legitimate": 0,
        "alternating": 180,
    },
    100: {
        "perfect": 9000,
        "accurate (85 percent)": 9000,
        "beginner (70 percent)": 9000,
        "random": 328,
        "always phishing": 0,
        "always legitimate": 0,
        "alternating": 442,
    },
}


@pytest.mark.parametrize("rounds_per_day", [1, 10, 100])
def test_xp_follows_discrimination_at_every_volume(rounds_per_day: int) -> None:
    days = {name: play(name, rounds_per_day, seed=3) for name in strategies(Random())}
    totals = {name: sum(daily) for name, daily in days.items()}
    assert totals == PINNED[rounds_per_day]
    assert max(max(daily) for daily in days.values()) <= 300  # the hard cap
    for name in NON_DISCRIMINATING:
        assert totals[name] <= Fraction(1, 20) * totals["accurate (85 percent)"], name


def test_the_odds_that_a_random_responder_clears_the_bar() -> None:
    """With full windows (50 of each class) the bar is 65 of the last 100 calls right."""

    def clears(p: Fraction) -> Fraction:
        return sum(
            (comb(100, k) * p**k * (1 - p) ** (100 - k) for k in range(65, 101)), Fraction(0)
        )

    assert float(clears(Fraction(1, 2))) == pytest.approx(0.00176, abs=0.00001)
    assert float(clears(Fraction(65, 100))) == pytest.approx(0.546, abs=0.001)
    assert float(clears(Fraction(7, 10))) == pytest.approx(0.884, abs=0.001)
    assert float(clears(Fraction(8, 10))) == pytest.approx(0.99985, abs=0.00001)


def test_a_month_through_the_composer_and_the_skill_estimate() -> None:
    """The whole loop for one round a day: compose from the pool, serve, answer, close,
    settle XP and update the skill estimate. A learner of true rating 1,400 (right 95, 85
    and 64 percent of the time on tiers 1, 2 and 3) moves up to tier 2 and earns more than
    tier 1 play would (2,562 on average); a random responder stays on tier 1 and earns
    little."""
    pool = [
        item(
            f"{verdict.value}-{tier}-{n}",
            answer=verdict,
            channel=list(ScenarioType)[n % 3],
            tier=tier,
        )
        for verdict in Verdict
        for tier in (1, 2, 3)
        for n in range(80)
    ]
    results = {}
    for name in ("skilled", "random"):
        rng = Random(12)
        ledger, calls, skill = DayLedger(), RecentCalls(), initial_skill()
        seen: set[str] = set()
        total = 0
        for day in range(DAYS):
            now = START + timedelta(days=day)
            plan = compose_round(
                pool,
                weak_categories=(),
                tiers=preferred_tiers(skill),
                seen_ids=seen,
                seen_templates=(),
                rng=rng,
            )
            served = [ServedItem(item=i, fresh=True, content_chars=300) for i in plan.items]
            round_ = open_round(served, round_id=f"{name}{day}", opened_at=now)
            answers = {}
            for s in served:
                truth = s.item.answer
                if name == "skilled":
                    right = rng.random() < expected_success(1400, s.item.tier)
                    verdict = truth if right else other(truth)
                else:
                    verdict = rng.choice((PHISHING, LEGITIMATE))
                answers[s.item.id] = Answer(verdict=verdict, seconds_taken=SLOW)
            closed = close_round(round_, answers, now + timedelta(minutes=3))
            seen |= {s.item.id for s in served}
            result = round_xp(closed, ledger=ledger, calls=calls, zone=UTC)
            ledger, calls = result.ledger, result.calls
            skill = record_round(skill, closed)
            total += result.total
        results[name] = (total, preferred_tiers(skill))
    skilled_total, skilled_tiers = results["skilled"]
    random_total, random_tiers = results["random"]
    assert max(skilled_tiers.values()) == 2
    assert set(random_tiers.values()) == {1}
    assert (skilled_total, random_total) == (3180, 220)
    assert random_total <= Fraction(1, 10) * skilled_total
