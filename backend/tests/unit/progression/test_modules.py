"""Module scores: the rule, its caps and statuses, and what guessing earns under it."""

import itertools
import math
from datetime import timedelta
from fractions import Fraction
from functools import cache
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import modules as md
from phishai.domain.progression.pool import template_catalog
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item

RULES = md.DEFAULT_MODULE_RULES


def _record(
    phishing: list[bool],
    genuine: list[bool],
    *,
    tier: int = 2,
    history: tuple[int, int, int, int] | None = None,
) -> md.ModuleRecord:
    """A record of these answers in order, at `tier`; its history is the record unless
    given as (phishing answered, caught, genuine answered, cleared)."""
    record = md.ModuleRecord()
    n = 0
    for answer, flags in ((PHISHING, phishing), (LEGITIMATE, genuine)):
        for correct in flags:
            n += 1
            record = md.record_answer(
                record,
                item(f"i{n}", answer=answer, tier=tier),
                correct=correct,
                at=T0 + timedelta(minutes=n),
            )
    if history is not None:
        record = record.model_copy(
            update={
                "phishing_history": md.History(
                    answered=history[0], correct=history[1], harder_correct=history[1]
                ),
                "genuine_history": md.History(
                    answered=history[2], correct=history[3], harder_correct=history[3]
                ),
            }
        )
    return record


def test_the_proposals_worked_example() -> None:
    """Sam: 7 of 8 phishing caught, 5 of 6 genuine cleared, then two more genuine cleared,
    then the miss pushed out, then the false alarm pushed out with harder items."""
    sam = _record([*[True] * 7, False][::-1], [True, True, True, False, True, True])
    assert md.assess(sam, 0).score == 53  # 100 x (7/8 - 1/6) x 6/8 = 53.1
    assert md.assess(sam, 0).status_now is md.ModuleStatus.IN_PROGRESS
    sam = _record([False, *[True] * 7], [True, True, True, False, True, True, True, True])
    assert md.assess(sam, 0).score == 75
    sam = _record([True] * 8, [True, True, True, False, True, True, True, True])
    assert md.assess(sam, 0).score == 87
    assert md.assess(sam, 0).status_now is md.ModuleStatus.PROFICIENT
    assert md.assess(sam, 2).status_now is md.ModuleStatus.PROFICIENT  # fix-its cap only 100
    clean = _record([True] * 8, [True] * 8)
    assert md.assess(clean, 0).score == 100
    assert md.assess(clean, 0).status_now is md.ModuleStatus.MASTERED


def test_a_score_shows_from_four_of_each_and_a_perfect_learner_climbs() -> None:
    assert md.assess(_record([True] * 8, [True] * 3), 0).score is None
    assert md.assess(_record([True] * 3, [True] * 8), 0).answers_to_show == 1
    climb = [md.assess(_record([True] * n, [True] * n), 0).score for n in range(4, 9)]
    assert climb == [50, 62, 75, 87, 100]
    assert md.assess(_record([], []), 0).answers_to_show == 8


@pytest.mark.parametrize(
    ("phishing", "genuine"),
    [([True] * 8, [False] * 8), ([False] * 8, [True] * 8)],
    ids=["always phishing", "always genuine"],
)
def test_one_verdict_for_everything_scores_zero(phishing: list[bool], genuine: list[bool]) -> None:
    for p in range(4, 9):
        for g in range(4, 9):
            assert md.assess(_record(phishing[:p], genuine[:g]), 0).score == 0


def test_100_needs_two_harder_items_of_each_kind_and_no_open_fix_it() -> None:
    easy = _record([True] * 8, [True] * 8, tier=1)
    assessed = md.assess(easy, 0)
    assert (assessed.score, assessed.raw_score, assessed.capped) == (87, 100, True)
    assert assessed.missing.harder_phishing == 2
    assert assessed.missing.harder_genuine == 2
    assert md.CapReason.HARDER_ITEMS_NEEDED in assessed.cap_reasons
    assert assessed.status_now is md.ModuleStatus.PROFICIENT
    hard = _record([True] * 8, [True] * 8, tier=3)
    blocked = md.assess(hard, 1)
    assert (blocked.score, blocked.capped, blocked.cap_reasons) == (
        87,
        True,
        (md.CapReason.OPEN_FIX_ITS,),
    )
    assert md.assess(hard, 0).cap_reasons == ()


def test_proficient_needs_the_whole_history_to_beat_guessing() -> None:
    # A clean recent record over a history of guessing: 20 of 40 caught, 20 of 40 flagged.
    record = _record([True] * 8, [True] * 8, history=(40, 20, 40, 20))
    assessed = md.assess(record, 0)
    # The record alone scores 100, but while the history does not beat guessing the module
    # shows at most 79, so a score of 80 or more always means Proficient.
    assert (assessed.raw_score, assessed.score, assessed.capped) == (100, 79, True)
    assert not assessed.history_bar_met
    assert assessed.status_now is md.ModuleStatus.IN_PROGRESS
    assert assessed.cap_reasons == (md.CapReason.HISTORY_BELOW_BAR,)
    # Exactly at the bar (0.5) passes.
    at_bar = _record([True] * 8, [True] * 8, history=(40, 30, 40, 30))
    assert md.history_bar_met(at_bar)
    assert md.assess(at_bar, 0).status_now is md.ModuleStatus.MASTERED


def test_a_right_easy_answer_never_evicts_the_proof_on_harder_items() -> None:
    """The review's case: a clean record whose only two harder phishing answers are the
    oldest. A right easy answer pushes one out of the record, but the harder answers are
    counted over the cycle, so 100 stays 100."""
    record = md.ModuleRecord()
    n = 0
    for answer, tiers in ((PHISHING, [3, 3, 1, 1, 1, 1, 1, 1]), (LEGITIMATE, [3] * 8)):
        for tier in tiers:
            n += 1
            record = md.record_answer(
                record, item(f"h{n}", answer=answer, tier=tier), correct=True, at=T0
            )
    assert md.assess(record, 0).score == 100
    easy = md.record_answer(record, item("easy", answer=PHISHING, tier=1), correct=True, at=T0)
    assert sum(a.tier >= 2 for a in easy.phishing) == 1  # one harder answer left the record
    assert md.assess(easy, 0).score == 100
    # A record that never had two right harder answers of a kind still stops at 87.
    assert md.assess(_record([True] * 8, [True] * 8, tier=1), 0).score == 87


def test_mastered_stays_for_the_cycle_and_the_score_stays_live() -> None:
    record = _record([True] * 8, [True] * 8, tier=3)
    decided = md.decide(record, 0, T0)
    assert decided.record.status is md.ModuleStatus.MASTERED
    assert decided.record.mastered_at == T0
    assert decided.record.first_proficient_at == T0
    slipped = md.record_answer(
        decided.record, item("x", answer=PHISHING, tier=3), correct=False, at=T0
    )
    again = md.decide(slipped, 1, T0 + timedelta(days=1))
    assert again.assessment.score == 87
    assert again.record.status is md.ModuleStatus.MASTERED
    assert again.record.mastered_at == T0  # fixed when it was reached


def test_proficient_is_not_sticky() -> None:
    record = _record([True] * 8, [*[True] * 7, False], tier=3)
    decided = md.decide(record, 0, T0)
    assert decided.record.status is md.ModuleStatus.PROFICIENT
    for n in range(2):
        record = md.record_answer(
            decided.record, item(f"m{n}", answer=PHISHING), correct=False, at=T0
        )
        decided = md.decide(record, 0, T0)
    assert decided.assessment.score == 62
    assert decided.record.status is md.ModuleStatus.IN_PROGRESS
    assert decided.record.first_proficient_at == T0


def test_nothing_changes_with_time() -> None:
    """The score is a function of the record and open fix-its alone: no clock goes in."""
    record = _record([True] * 6, [True] * 6)
    assert md.assess(record, 0) == md.assess(record.model_copy(), 0)
    later = md.decide(record, 0, T0 + timedelta(days=400))
    assert later.assessment == md.decide(record, 0, T0).assessment


def test_rules_are_validated() -> None:
    with pytest.raises(ValueError, match="RECORD_SIZE"):
        md.ModuleRules(record_size=10)
    with pytest.raises(ValueError, match="pass mark"):
        md.ModuleRules(pass_mark=100)
    with pytest.raises(ValueError, match="shown"):
        md.ModuleRules(show_from=0)
    with pytest.raises(ValueError, match="harder"):
        md.ModuleRules(harder_needed=0)
    with pytest.raises(ValueError, match="history"):
        md.ModuleRules(history_bar=Fraction(0))
    assert RULES.capped_score == 87


# Properties, over every record of up to 8 + 8 answers or drawn from a seeded generator.


def _flags(rng: Random) -> tuple[list[bool], list[bool]]:
    return (
        [rng.random() < 0.5 for _ in range(rng.randint(0, 8))],
        [rng.random() < 0.5 for _ in range(rng.randint(0, 8))],
    )


def test_property_the_score_is_in_range_and_100_needs_every_condition() -> None:
    rng = Random(20261125)
    for _ in range(3000):
        phishing, genuine = _flags(rng)
        tier = rng.choice([1, 2, 3])
        open_fix_its = rng.choice([0, 0, 1, 3])
        assessed = md.assess(_record(phishing, genuine, tier=tier), open_fix_its)
        if assessed.score is None:
            assert min(len(phishing), len(genuine)) < 4
            continue
        assert 0 <= assessed.score <= 100
        if assessed.score == 100:
            assert phishing == [True] * 8
            assert genuine == [True] * 8
            assert tier >= 2
            assert open_fix_its == 0
        if assessed.status_now is md.ModuleStatus.MASTERED:
            assert assessed.score == 100
            assert assessed.history_bar_met


def test_property_a_right_answer_never_lowers_the_score_and_a_wrong_one_never_raises_it() -> None:
    """Once a score is shown. (A wrong answer can make a score show: it is the fourth
    answer of its kind, and showing a score is not raising one.)"""
    rng = Random(7)
    compared = 0
    for _ in range(4000):
        phishing, genuine = _flags(rng)
        before = md.assess(_record(phishing, genuine), 0).score
        kind = rng.choice([PHISHING, LEGITIMATE])
        for correct in (True, False):
            more_p = [*phishing, correct] if kind is PHISHING else phishing
            more_g = [*genuine, correct] if kind is LEGITIMATE else genuine
            after = md.assess(_record(more_p[-8:], more_g[-8:]), 0).score
            if before is None:
                continue
            assert after is not None
            compared += 1
            assert after >= before if correct else after <= before
    assert compared > 1000


def test_property_one_verdict_and_random_guessing_average_zero() -> None:
    """Informedness is 0 in expectation for any learner whose verdict does not depend on
    the answer: exactly, over every full record a coin flipper can produce."""
    total = Fraction(0)
    for caught in range(9):
        for flagged in range(9):
            ways = math.comb(8, caught) * math.comb(8, flagged)
            total += ways * md.informedness(caught, 8, flagged, 8)
    assert total == 0
    rng = Random(3)
    for bias in (0.0, 0.2, 0.5, 0.8, 1.0):  # says phishing with this chance, whatever it is
        mean = (
            sum(
                float(md.informedness(sum(c), 8, sum(f), 8))
                for c, f in (
                    (
                        [rng.random() < bias for _ in range(8)],
                        [rng.random() < bias for _ in range(8)],
                    )
                    for _ in range(4000)
                )
            )
            / 4000
        )
        assert abs(mean) < 0.03, bias


def test_a_coin_flippers_displayed_score_is_not_zero_on_average() -> None:
    """Informedness averages 0 for a coin flipper, but the score is floored and never below
    0, which keeps the positive half: on one full record it averages 158,827 / 16,384,
    about 9.7, exactly (docs/progression.md says so). Always one verdict scores exactly 0."""
    total = Fraction(0)
    for phishing in itertools.product([True, False], repeat=8):
        for genuine in itertools.product([True, False], repeat=8):
            total += md.raw_score(phishing, genuine) or 0
    assert total / 65536 == Fraction(158827, 16384)
    assert round(float(total / 65536), 1) == 9.7
    assert md.raw_score((True,) * 8, (False,) * 8) == 0
    assert md.raw_score((False,) * 8, (True,) * 8) == 0


def test_a_coin_flippers_chance_on_one_full_record_is_exact() -> None:
    """The research note's figures: 80 or more 1 in 3,855 (17 / 65,536), 100 1 in 65,536."""
    at_least_80 = hundred = 0
    for phishing in itertools.product([True, False], repeat=8):
        for genuine in itertools.product([True, False], repeat=8):
            score = md.raw_score(phishing, genuine)
            assert score is not None
            at_least_80 += score >= 80
            hundred += score == 100
    assert (at_least_80, hundred) == (17, 1)
    assert round(65536 / at_least_80) == 3855


# A guesser's whole life in practice, against the proposal's simulated figures.

LIBRARY = {
    module: (
        len(template_catalog(Verdict.PHISHING, module)),
        len(template_catalog(Verdict.LEGITIMATE, module)),
    )
    for module in ScenarioType
}


@cache
def _score(phishing: tuple[bool, ...], genuine: tuple[bool, ...]) -> int | None:
    return md.raw_score(phishing, genuine)


@cache
def _bar(answered: int, caught: int, genuine: int, cleared: int) -> bool:
    if not answered or not genuine:
        return False
    return md.informedness(caught, answered, genuine - cleared, genuine) >= RULES.history_bar


def _guesser_reaches(rng: Random, phishing: int, genuine: int) -> tuple[bool, bool]:
    """Whether a coin flipper meeting every item of a module once, in a random order, ever
    shows 80 with the history condition (Proficient), and ever 100 with it (an upper bound
    on Mastered, which also needs harder items and no open fix-it)."""
    order = [True] * phishing + [False] * genuine
    rng.shuffle(order)
    p: tuple[bool, ...] = ()
    g: tuple[bool, ...] = ()
    hp = hc = hg = hk = 0
    proficient = mastered = False
    for is_phishing in order:
        right = rng.random() < 0.5
        if is_phishing:
            p, hp, hc = (*p, right)[-8:], hp + 1, hc + right
        else:
            g, hg, hk = (*g, right)[-8:], hg + 1, hk + right
        score = _score(p, g)
        if score is not None and score >= RULES.pass_mark and _bar(hp, hc, hg, hk):
            proficient = True
            mastered = mastered or score == 100
    return proficient, mastered


def test_simulation_a_guessers_chance_of_80_and_100_in_any_module() -> None:
    """Proposal, section 4 and 10: the history condition cuts a guesser's chance of ever
    showing 80 in a module from about 1 percent to 0.34 percent, and 100 comes 0.02 percent
    of the time. Fixed seed; the bounds are four standard errors."""
    runs = 20000
    rng = Random(20261125)
    proficient = mastered = 0
    for _ in range(runs):
        reached = [_guesser_reaches(rng, *LIBRARY[m]) for m in ScenarioType]
        proficient += any(r[0] for r in reached)
        mastered += any(r[1] for r in reached)
    expected = 0.0034
    error = 4 * math.sqrt(expected * (1 - expected) / runs)
    assert abs(proficient / runs - expected) < error, proficient / runs
    assert mastered / runs < 0.0002 + 4 * math.sqrt(0.0002 / runs), mastered / runs
