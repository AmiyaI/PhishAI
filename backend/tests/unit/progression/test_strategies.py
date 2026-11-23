"""Guessing strategies against accurate play, through the real round composer and XP rules.

The composer draws 3, 4 or 5 legitimate items of 8 with equal probability, so the exact
expectations average over those three splits.
"""

from collections.abc import Callable
from fractions import Fraction
from math import comb
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.rounds import compose_round
from phishai.domain.progression.skill import initial_skill
from phishai.domain.progression.xp import item_xp, round_xp

from .factories import LEGITIMATE, PHISHING, item, other

Strategy = Callable[[Verdict], Verdict]
POOL = [
    item(f"{verdict.value}-{n}", answer=verdict, channel=list(ScenarioType)[n % 3])
    for verdict in Verdict
    for n in range(40)
]
RATES = {
    "accurate (85 percent)": (Fraction(85, 100), Fraction(85, 100)),
    "always phishing": (Fraction(1), Fraction(0)),
    "always legitimate": (Fraction(0), Fraction(1)),
    "random": (Fraction(1, 2), Fraction(1, 2)),
}


def _more_than_half(n: int, p: Fraction) -> Fraction:
    return sum(
        (comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(n // 2 + 1, n + 1)), Fraction(0)
    )


def expected_first_round(p_hit: Fraction, p_reject: Fraction) -> Fraction:
    total = Fraction(0)
    for legitimate in (3, 4, 5):
        phishing = 8 - legitimate
        items = 10 * (phishing * p_hit + legitimate * p_reject)
        bonus = 10 * _more_than_half(phishing, p_hit) * _more_than_half(legitimate, p_reject)
        total += items + bonus + 10
    return total / 3


EXPECTED = {
    "accurate (85 percent)": 86.74,
    "always phishing": 50.0,
    "always legitimate": 50.0,
    "random": 51.99,
}


@pytest.mark.parametrize("name", list(RATES))
def test_exact_expected_xp_of_a_first_round(name: str) -> None:
    assert float(expected_first_round(*RATES[name])) == pytest.approx(EXPECTED[name], abs=0.01)


def test_every_guessing_strategy_earns_about_sixty_percent_or_less() -> None:
    accurate = expected_first_round(*RATES["accurate (85 percent)"])
    for name in ("always phishing", "always legitimate", "random"):
        assert expected_first_round(*RATES[name]) <= Fraction(6, 10) * accurate


def _strategies(rng: Random) -> dict[str, Strategy]:
    return {
        "accurate (85 percent)": lambda a: a if rng.random() < 0.85 else other(a),
        "always phishing": lambda _: PHISHING,
        "always legitimate": lambda _: LEGITIMATE,
        "random": lambda _: rng.choice([PHISHING, LEGITIMATE]),
    }


def test_simulated_rounds_from_the_composer_match_the_expectations() -> None:
    rng = Random(99)
    rounds = 3000
    for name, strategy in _strategies(rng).items():
        total = 0
        for n in range(rounds):
            plan = compose_round(
                POOL, weak_categories=(), skill=initial_skill(), recent_ids=(), rng=Random(n)
            )
            answers = [AnsweredItem(item=i, verdict=strategy(i.answer)) for i in plan.items]
            earned = sum(
                item_xp(
                    answer=a.item.answer,
                    verdict=a.verdict,
                    tier=a.item.tier,
                    already_rewarded=False,
                    seconds_taken=20,
                    content_chars=400,
                    xp_earned_today=0,
                ).xp
                for a in answers
            )
            total += (
                earned + round_xp(answers, first_round_today=True, xp_earned_today=earned).total
            )
        assert total / rounds == pytest.approx(EXPECTED[name], abs=1.0), name
