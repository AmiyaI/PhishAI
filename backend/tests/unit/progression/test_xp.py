from collections.abc import Callable
from fractions import Fraction
from math import comb
from random import Random

import pytest

from phishai.domain.models import Verdict
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.xp import (
    DEFAULT_XP_RULES,
    BalanceOutcome,
    ItemOutcome,
    XpRules,
    analysis_xp,
    item_xp,
    required_answer_seconds,
    review_xp,
    round_balance,
    round_xp,
)

from .factories import LEGITIMATE, PHISHING, answered, item, other, round_of

R = DEFAULT_XP_RULES
SLOW = 30.0  # seconds: always plausible


def _xp(
    *,
    answer: Verdict = PHISHING,
    verdict: Verdict = PHISHING,
    tier: int = 1,
    already_rewarded: bool = False,
    seconds_taken: float = SLOW,
    content_chars: int = 300,
    xp_earned_today: int = 0,
) -> tuple[int, ItemOutcome]:
    result = item_xp(
        answer=answer,
        verdict=verdict,
        tier=tier,
        already_rewarded=already_rewarded,
        seconds_taken=seconds_taken,
        content_chars=content_chars,
        xp_earned_today=xp_earned_today,
    )
    return result.xp, result.outcome


# Items


@pytest.mark.parametrize(("tier", "xp"), [(1, 10), (2, 15), (3, 20)])
@pytest.mark.parametrize("answer", list(Verdict))
def test_a_correct_call_pays_the_same_for_both_classes_times_the_tier(
    answer: Verdict, tier: int, xp: int
) -> None:
    assert _xp(answer=answer, verdict=answer, tier=tier) == (xp, ItemOutcome.AWARDED)


@pytest.mark.parametrize("answer", list(Verdict))
def test_a_wrong_call_pays_nothing_and_never_takes_away(answer: Verdict) -> None:
    assert _xp(answer=answer, verdict=other(answer), tier=3) == (0, ItemOutcome.WRONG)


def test_a_scenario_or_template_already_rewarded_pays_nothing() -> None:
    assert _xp(already_rewarded=True) == (0, ItemOutcome.ALREADY_REWARDED)


def test_an_implausibly_fast_answer_pays_nothing_and_is_marked() -> None:
    result = item_xp(
        answer=PHISHING,
        verdict=PHISHING,
        tier=1,
        already_rewarded=False,
        seconds_taken=1.0,
        content_chars=300,
        xp_earned_today=0,
    )
    assert (result.xp, result.outcome, result.too_fast) == (0, ItemOutcome.TOO_FAST, True)


def test_a_wrong_answer_reports_wrong_before_any_other_reason() -> None:
    result = item_xp(
        answer=PHISHING,
        verdict=LEGITIMATE,
        tier=1,
        already_rewarded=True,
        seconds_taken=0.1,
        content_chars=300,
        xp_earned_today=0,
    )
    assert (result.outcome, result.too_fast) == (ItemOutcome.WRONG, True)


@pytest.mark.parametrize(
    ("chars", "seconds"),
    [(0, 2.0), (150, 2.0), (200, 2.0), (450, 4.5), (800, 8.0), (2800, 8.0)],
)
def test_required_answer_time_follows_length_between_floor_and_ceiling(
    chars: int, seconds: float
) -> None:
    assert required_answer_seconds(chars) == seconds


def test_the_required_time_itself_is_plausible() -> None:
    assert _xp(seconds_taken=4.5, content_chars=450) == (10, ItemOutcome.AWARDED)
    assert _xp(seconds_taken=4.49, content_chars=450) == (0, ItemOutcome.TOO_FAST)


def test_the_reading_speed_is_a_parameter() -> None:
    slow_readers = XpRules(reading_chars_per_second=25)
    assert required_answer_seconds(100, slow_readers) == 4.0


@pytest.mark.parametrize(
    ("earned", "tier", "xp", "outcome"),
    [
        (0, 1, 10, ItemOutcome.AWARDED),
        (140, 1, 10, ItemOutcome.AWARDED),
        (150, 1, 2, ItemOutcome.REDUCED),  # a quarter of 10, rounded down
        (150, 2, 3, ItemOutcome.REDUCED),
        (150, 3, 5, ItemOutcome.REDUCED),
        (145, 3, 8, ItemOutcome.REDUCED),  # 5 at full rate, then a quarter of 15
        (10_000, 3, 5, ItemOutcome.REDUCED),
    ],
)
def test_the_daily_soft_cap_reduces_item_xp_to_a_quarter(
    earned: int, tier: int, xp: int, outcome: ItemOutcome
) -> None:
    assert _xp(tier=tier, xp_earned_today=earned) == (xp, outcome)


def test_item_inputs_are_validated() -> None:
    with pytest.raises(ValueError, match="tier"):
        _xp(tier=4)
    with pytest.raises(ValueError, match="answer time"):
        _xp(seconds_taken=-1)
    with pytest.raises(ValueError, match="XP earned today"):
        _xp(xp_earned_today=-1)
    with pytest.raises(ValueError, match="content length"):
        required_answer_seconds(-1)


def test_item_xp_invariants_over_random_inputs() -> None:
    """Never negative, never above the tier's full value, zero unless correct, slow enough
    and new, and never more for a learner who has already earned more today."""
    rng = Random(11)
    for _ in range(2000):
        answer, verdict = rng.choice(list(Verdict)), rng.choice(list(Verdict))
        tier = rng.randint(1, 3)
        rewarded = rng.random() < 0.2
        seconds = rng.uniform(0, 12)
        chars = rng.randint(0, 3000)
        earned = rng.randint(0, 400)
        xp, outcome = _xp(
            answer=answer,
            verdict=verdict,
            tier=tier,
            already_rewarded=rewarded,
            seconds_taken=seconds,
            content_chars=chars,
            xp_earned_today=earned,
        )
        full = {1: 10, 2: 15, 3: 20}[tier]
        assert 0 <= xp <= full
        plausible = seconds >= required_answer_seconds(chars)
        assert (xp > 0) == (answer is verdict and not rewarded and plausible)
        if xp:
            later, _ = _xp(tier=tier, xp_earned_today=earned + rng.randint(0, 50))
            assert later <= xp
            assert outcome in {ItemOutcome.AWARDED, ItemOutcome.REDUCED}


# Rounds


def test_round_bonus_needs_more_than_half_right_in_both_classes() -> None:
    assert round_balance(round_of((True, True, True, False), (True, True, True, False))) == (
        BalanceOutcome.BALANCED
    )
    assert round_balance(round_of((True, True, False, False), (True, True, True, True))) == (
        BalanceOutcome.UNBALANCED
    )
    assert round_balance(round_of((True,) * 4, (False,) * 4)) == BalanceOutcome.UNBALANCED


def test_too_fast_answers_do_not_count_toward_balance() -> None:
    items = [answered(PHISHING, too_fast=True, item_id=f"p{i}") for i in range(4)]
    items += [answered(LEGITIMATE, item_id=f"l{i}") for i in range(4)]
    assert round_balance(items) == BalanceOutcome.UNBALANCED


@pytest.mark.parametrize(
    ("phishing", "legitimate"),
    [((True,) * 8, ()), ((True,) * 7, (True,)), ((), ())],
)
def test_a_round_with_too_few_of_a_class_cannot_earn_the_completion_bonus(
    phishing: tuple[bool, ...], legitimate: tuple[bool, ...]
) -> None:
    result = round_xp(round_of(phishing, legitimate), first_round_today=False, xp_earned_today=0)
    assert (result.completion, result.balance) == (0, BalanceOutcome.TOO_FEW_OF_A_CLASS)


def test_two_of_a_class_is_enough_to_judge_and_both_must_be_right() -> None:
    assert round_balance(round_of((True,) * 6, (True, True))) == BalanceOutcome.BALANCED
    assert round_balance(round_of((True,) * 6, (True, False))) == BalanceOutcome.UNBALANCED


def test_round_bonuses() -> None:
    balanced = round_of((True,) * 4, (True,) * 4)
    first = round_xp(balanced, first_round_today=True, xp_earned_today=80)
    assert (first.completion, first.first_of_day, first.total) == (10, 10, 20)
    later = round_xp(balanced, first_round_today=False, xp_earned_today=80)
    assert later.total == 10


def test_the_first_round_of_the_day_pays_whatever_the_accuracy() -> None:
    result = round_xp(
        round_of((True,) * 4, (False,) * 4), first_round_today=True, xp_earned_today=0
    )
    assert (result.completion, result.first_of_day) == (0, 10)


def test_the_completion_bonus_counts_toward_the_soft_cap() -> None:
    balanced = round_of((True,) * 4, (True,) * 4)
    result = round_xp(balanced, first_round_today=True, xp_earned_today=200)
    assert (result.completion, result.first_of_day) == (2, 10)


def test_round_inputs_are_validated() -> None:
    with pytest.raises(ValueError, match="XP earned today"):
        round_xp([], first_round_today=False, xp_earned_today=-5)


# Review and analysis


def test_review_pays_for_a_correct_answer_up_to_three_a_day() -> None:
    good = answered(PHISHING)
    assert [review_xp(good, reviews_rewarded_today=n) for n in range(5)] == [5, 5, 5, 0, 0]
    assert review_xp(answered(PHISHING, correct=False), reviews_rewarded_today=0) == 0
    assert review_xp(answered(PHISHING, too_fast=True), reviews_rewarded_today=0) == 0


def test_analysis_pays_ten_up_to_two_a_day() -> None:
    assert [analysis_xp(analyses_rewarded_today=n) for n in range(4)] == [10, 10, 0, 0]
    with pytest.raises(ValueError, match="daily count"):
        analysis_xp(analyses_rewarded_today=-1)


# Rules


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tier_multipliers": {1: Fraction(1), 2: Fraction(2)}}, "every tier"),
        ({"tier_multipliers": {1: Fraction(2), 2: Fraction(1), 3: Fraction(3)}}, "never fall"),
        ({"tier_multipliers": {1: Fraction(1, 2), 2: Fraction(1), 3: Fraction(2)}}, "start at 1"),
        ({"over_cap_rate": Fraction(3, 2)}, "share"),
        ({"answer_time_floor_seconds": 0.0}, "floor"),
        ({"answer_time_floor_seconds": 9.0}, "floor"),
        ({"correct_call": 0}, "at least 1"),
        ({"review_daily_limit": 0}, "at least 1"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        XpRules(**changes)  # type: ignore[arg-type]


def test_default_numbers_match_the_approved_design() -> None:
    assert (R.correct_call, R.daily_soft_cap, R.over_cap_rate) == (10, 150, Fraction(1, 4))
    assert dict(R.tier_multipliers) == {1: 1, 2: Fraction(3, 2), 3: 2}
    assert (R.round_completion_bonus, R.first_round_bonus) == (10, 10)
    assert (R.review_xp, R.review_daily_limit, R.analysis_xp, R.analysis_daily_limit) == (
        5,
        3,
        10,
        2,
    )


# Strategies: guessing earns materially less than accurate play.

# Probability of answering a phishing and a legitimate item correctly.
STRATEGIES: dict[str, tuple[Fraction, Fraction]] = {
    "perfect": (Fraction(1), Fraction(1)),
    "accurate (85 percent)": (Fraction(85, 100), Fraction(85, 100)),
    "always phishing": (Fraction(1), Fraction(0)),
    "always legitimate": (Fraction(0), Fraction(1)),
    "random": (Fraction(1, 2), Fraction(1, 2)),
}


def _more_than_half(n: int, p: Fraction) -> Fraction:
    return sum(
        (comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(n // 2 + 1, n + 1)), Fraction(0)
    )


def _expected_round_xp(p_hit: Fraction, p_reject: Fraction, *, first: bool) -> Fraction:
    """Exact expected XP of one tier 1 round of 4 phishing and 4 legitimate items, under
    the daily cap."""
    items = 4 * 10 * (p_hit + p_reject)
    bonus = 10 * _more_than_half(4, p_hit) * _more_than_half(4, p_reject)
    return items + bonus + (10 if first else 0)


EXPECTED_FIRST_ROUND = {
    "perfect": Fraction(100),
    "accurate (85 percent)": Fraction("85.9295686"),
    "always phishing": Fraction(50),
    "always legitimate": Fraction(50),
    "random": Fraction(50) + Fraction(250, 256),  # 50.98
}


@pytest.mark.parametrize("name", list(STRATEGIES))
def test_expected_xp_of_each_strategy_is_pinned(name: str) -> None:
    expected = _expected_round_xp(*STRATEGIES[name], first=True)
    assert float(expected) == pytest.approx(float(EXPECTED_FIRST_ROUND[name]), abs=1e-6)


def _play(strategy: Callable[[Verdict], Verdict], rng: Random, rounds_per_day: int) -> int:
    """Simulate one day of rounds at the default 50/50 mix and return the day's XP."""
    earned = 0
    for number in range(rounds_per_day):
        answers = [PHISHING] * 4 + [LEGITIMATE] * 4
        rng.shuffle(answers)
        round_items: list[AnsweredItem] = []
        for index, answer in enumerate(answers):
            verdict = strategy(answer)
            earned += item_xp(
                answer=answer,
                verdict=verdict,
                tier=1,
                already_rewarded=False,
                seconds_taken=SLOW,
                content_chars=300,
                xp_earned_today=earned,
            ).xp
            pool_item = item(f"r{number}-{index}", answer=answer)
            round_items.append(AnsweredItem(item=pool_item, verdict=verdict))
        earned += round_xp(round_items, first_round_today=number == 0, xp_earned_today=earned).total
    return earned


def _strategies(rng: Random) -> dict[str, Callable[[Verdict], Verdict]]:
    def accurate(answer: Verdict) -> Verdict:
        return answer if rng.random() < 0.85 else other(answer)

    return {
        "accurate (85 percent)": accurate,
        "always phishing": lambda _: PHISHING,
        "always legitimate": lambda _: LEGITIMATE,
        "random": lambda _: rng.choice([PHISHING, LEGITIMATE]),
    }


def test_simulated_daily_play_matches_the_exact_expectations() -> None:
    rng = Random(2026)
    days = 4000
    for name, strategy in _strategies(rng).items():
        mean = sum(_play(strategy, rng, rounds_per_day=1) for _ in range(days)) / days
        assert mean == pytest.approx(float(EXPECTED_FIRST_ROUND[name]), abs=1.0), name


def test_guessing_strategies_earn_materially_less_than_accurate_play() -> None:
    """At one round a day, every guessing strategy earns at most 60 percent of what an 85
    percent accurate learner earns and about half of what a perfect learner earns; the gap
    is wider on later rounds of a day, which have no first round bonus."""
    accurate = EXPECTED_FIRST_ROUND["accurate (85 percent)"]
    for name in ("always phishing", "always legitimate", "random"):
        assert EXPECTED_FIRST_ROUND[name] <= Fraction(6, 10) * accurate
        assert EXPECTED_FIRST_ROUND[name] <= Fraction(51, 100) * EXPECTED_FIRST_ROUND["perfect"]
        later = _expected_round_xp(*STRATEGIES[name], first=False)
        accurate_later = _expected_round_xp(*STRATEGIES["accurate (85 percent)"], first=False)
        assert later <= Fraction(55, 100) * accurate_later


def test_the_soft_cap_flattens_binge_play() -> None:
    """Ten rounds in one day earn about a third of ten days of one round."""
    rng = Random(5)

    def perfect(answer: Verdict) -> Verdict:
        return answer

    binge = _play(perfect, rng, rounds_per_day=10)
    # Round 1 pays 100; round 2 reaches the cap after five items (50 + 3 * 2 + 2); every
    # later round pays a quarter: 8 items at 2 and a completion bonus of 2.
    assert binge == 100 + 58 + 8 * 18
    assert binge < Fraction(35, 100) * 10 * _play(perfect, rng, rounds_per_day=1)
