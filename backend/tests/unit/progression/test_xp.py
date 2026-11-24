from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from itertools import combinations, product
from random import Random
from zoneinfo import ZoneInfo

import pytest

from phishai.domain.models import Verdict
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.rounds import ClosedRound, RoundStatus
from phishai.domain.progression.xp import (
    DEFAULT_XP_RULES,
    DayLedger,
    RoundBonus,
    XpRules,
    analysis_xp,
    answer_xp,
    item_value,
    open_day,
    review_xp,
    round_bonus,
)

from .factories import LEGITIMATE, PHISHING, SLOW, T0, answered, answers_of, closed, item, round_of

R = DEFAULT_XP_RULES
NEW_YORK = ZoneInfo("America/New_York")
PERFECT = (True,) * 4


def settle(round_: ClosedRound, *, ledger: DayLedger | None = None) -> RoundBonus:
    return round_bonus(round_, ledger=ledger or DayLedger(), zone=UTC)


def round_total(round_: ClosedRound, ledger: DayLedger | None = None) -> int:
    """Everything a round earns: its answers as they were recorded, then its bonuses."""
    return sum(answer_xp(a) for a in round_.answered) + settle(round_, ledger=ledger).total


# Answers


@pytest.mark.parametrize(("tier", "xp"), [(1, 10), (2, 15), (3, 20)])
def test_a_right_answer_is_ten_xp_times_the_tier(tier: int, xp: int) -> None:
    assert item_value(tier) == xp
    for verdict in Verdict:  # phishing and legitimate alike
        assert answer_xp(answered(verdict, tier=tier)) == xp


def test_wrong_repeated_and_unanswered_items_earn_nothing() -> None:
    assert answer_xp(answered(PHISHING, correct=False)) == 0
    assert answer_xp(answered(LEGITIMATE, fresh=False)) == 0
    assert answer_xp(answered(PHISHING, unanswered=True)) == 0


def test_a_quick_answer_earns_like_any_other() -> None:
    instant = AnsweredItem(item=item(), fresh=True, verdict=PHISHING, seconds_taken=0.0)
    assert answer_xp(instant) == 10


def test_unknown_tiers_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown tier"):
        item_value(4)


# Round bonuses


def test_a_perfect_first_round_of_the_day_earns_one_hundred() -> None:
    bonus = settle(round_of(PERFECT, PERFECT))
    assert (bonus.status, bonus.completion, bonus.first_of_day) == (RoundStatus.COUNTS, 10, 10)
    assert round_total(round_of(PERFECT, PERFECT)) == 100
    assert bonus.ledger.first_round_paid


def test_finishing_a_real_round_pays_whatever_the_accuracy() -> None:
    all_wrong = round_of((False,) * 4, (False,) * 4)
    assert (settle(all_wrong).total, round_total(all_wrong)) == (20, 20)


def test_the_first_round_bonus_is_paid_once_a_day() -> None:
    first = settle(round_of(PERFECT, PERFECT))
    second = settle(round_of(PERFECT, PERFECT, prefix="b"), ledger=first.ledger)
    tomorrow = settle(round_of(PERFECT, PERFECT, at=T0 + timedelta(days=1)), ledger=second.ledger)
    assert [first.first_of_day, second.first_of_day, tomorrow.first_of_day] == [10, 0, 10]
    assert [first.completion, second.completion, tomorrow.completion] == [10, 10, 10]


@pytest.mark.parametrize(
    ("round_", "status"),
    [
        (round_of((True, True), (True, True)), RoundStatus.TOO_SMALL),
        (round_of(PERFECT, PERFECT, fresh=False), RoundStatus.TOO_FEW_FRESH),
        (closed([*answers_of(PERFECT, (True,) * 3), answered(LEGITIMATE, unanswered=True)]), None),
        # Review (Codex 4): a round in which nothing was answered is not a real round.
        (
            closed(
                [answered(v, unanswered=True, item_id=f"{v}{n}") for v in Verdict for n in range(4)]
            ),
            None,
        ),
    ],
)
def test_only_a_real_round_earns_bonuses(round_: ClosedRound, status: RoundStatus | None) -> None:
    bonus = settle(round_, ledger=DayLedger())
    assert bonus.status is (status or RoundStatus.ABANDONED)
    assert (bonus.completion, bonus.first_of_day, bonus.ledger.first_round_paid) == (0, 0, False)


def test_changing_zone_does_not_open_a_second_day() -> None:
    west, east = ZoneInfo("Etc/GMT+12"), ZoneInfo("Pacific/Kiritimati")
    noon = datetime(2026, 1, 1, 12, tzinfo=UTC)  # 1 January in the west, 2 January in the east
    first = round_bonus(round_of(PERFECT, PERFECT, at=noon), ledger=DayLedger(), zone=west)
    hop = round_bonus(
        round_of(PERFECT, PERFECT, at=noon + timedelta(hours=1), prefix="b"),
        ledger=first.ledger,
        zone=east,
    )
    assert hop.ledger.day == first.ledger.day
    assert (first.first_of_day, hop.first_of_day) == (10, 0)
    review = review_xp(
        answered(PHISHING), ledger=hop.ledger, at=noon + timedelta(hours=2), zone=east
    )
    assert review.ledger.day == first.ledger.day


# Review and analysis


def test_review_pays_five_for_a_correct_answer_up_to_three_a_day() -> None:
    ledger = DayLedger()
    paid = []
    for right in (False, True, True, True, True):
        payout = review_xp(
            answered(PHISHING, correct=right, fresh=False), ledger=ledger, at=T0, zone=UTC
        )
        paid.append(payout.xp)
        ledger = payout.ledger
    assert paid == [0, 5, 5, 5, 0]
    assert ledger.reviews == 3
    next_day = review_xp(answered(PHISHING), ledger=ledger, at=T0 + timedelta(days=1), zone=UTC)
    assert next_day.xp == 5


def test_analysis_pays_ten_up_to_two_a_day() -> None:
    ledger = DayLedger()
    paid = []
    for _ in range(4):
        payout = analysis_xp(ledger=ledger, at=T0, zone=UTC)
        paid.append(payout.xp)
        ledger = payout.ledger
    assert paid == [10, 10, 0, 0]
    assert analysis_xp(ledger=ledger, at=T0 + timedelta(days=1), zone=UTC).xp == 10


# Rules


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tier_multipliers": {1: Fraction(1), 2: Fraction(2)}}, "every tier"),
        ({"tier_multipliers": {1: Fraction(2), 2: Fraction(1), 3: Fraction(3)}}, "never fall"),
        ({"tier_multipliers": {1: Fraction(1, 2), 2: Fraction(1), 3: Fraction(2)}}, "start at 1"),
        ({"correct_call": 0}, "at least 1"),
        ({"review_daily_limit": 0}, "at least 1"),
        ({"analysis_daily_limit": 0}, "at least 1"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        XpRules(**changes)  # type: ignore[arg-type]


def test_rules_accept_their_edge_values() -> None:
    rules = XpRules(correct_call=1, review_daily_limit=1, analysis_xp=1)
    assert item_value(3, rules) == 2
    flat = XpRules(tier_multipliers={1: Fraction(1), 2: Fraction(1), 3: Fraction(1)})
    assert item_value(3, flat) == 10


def test_default_numbers() -> None:
    assert (R.correct_call, dict(R.tier_multipliers)) == (10, {1: 1, 2: Fraction(3, 2), 3: 2})
    assert (R.round_completion_bonus, R.first_round_bonus) == (10, 10)
    assert (R.review_xp, R.review_daily_limit, R.analysis_xp, R.analysis_daily_limit) == (
        5,
        3,
        10,
        2,
    )


def test_ledgers_round_trip_through_json() -> None:
    at = datetime(2026, 3, 8, 12, tzinfo=NEW_YORK)
    ledger = round_bonus(
        round_of(PERFECT, PERFECT, at=at), ledger=DayLedger(), zone=NEW_YORK
    ).ledger
    assert set(ledger.model_dump(mode="json")) == {"day", "firstRoundPaid", "reviews", "analyses"}
    assert DayLedger.model_validate(ledger.model_dump(mode="json")) == ledger


# Properties


def test_xp_invariants_over_random_play() -> None:
    """Never negative; an answer pays its tier's value exactly when it is fresh and right;
    bonuses only for a real round, the first round bonus once per learner day; and a round
    with one more right answer never earns less."""
    rng = Random(11)
    ledger = DayLedger()
    instant = T0
    for n in range(1500):
        answers = [
            answered(
                rng.choice(list(Verdict)),
                correct=rng.random() < 0.7,
                tier=rng.randint(1, 3),
                fresh=rng.random() < 0.9,
                unanswered=rng.random() < 0.02,
                item_id=f"{n}-{i}",
            )
            for i in range(rng.randint(5, 9))
        ]
        for a in answers:
            assert answer_xp(a) == (item_value(a.item.tier) if a.fresh and a.correct else 0)
        round_ = closed(answers, at=instant)
        bonus = round_bonus(round_, ledger=ledger, zone=NEW_YORK)
        new_day = bonus.ledger.day != ledger.day
        counts = bonus.status is RoundStatus.COUNTS
        assert bonus.completion == (10 if counts else 0)
        paid_before = ledger.first_round_paid and not new_day
        assert bonus.first_of_day == (10 if counts and not paid_before else 0)
        wrong = [i for i, a in enumerate(answers) if a.answered and not a.correct]
        if wrong:
            fixed = list(answers)
            a = fixed[wrong[0]]
            fixed[wrong[0]] = a.model_copy(update={"verdict": a.item.answer})
            better = closed(fixed, at=instant)
            assert round_total(better, ledger) >= round_total(round_, ledger)
        ledger = bonus.ledger
        instant += timedelta(minutes=rng.randint(1, 600))


# What play earns: informational, not a target

Chances = list[tuple[Fraction, list[Verdict]]]  # each way to answer, with its chance


def _flip(verdict: Verdict) -> Verdict:
    return LEGITIMATE if verdict is PHISHING else PHISHING


def _right_with(p: Fraction) -> Callable[[Sequence[Verdict]], Chances]:
    def chances(truths: Sequence[Verdict]) -> Chances:
        return [
            (
                p ** sum(rights) * (1 - p) ** (len(rights) - sum(rights)),
                [t if r else _flip(t) for t, r in zip(truths, rights, strict=True)],
            )
            for rights in product((True, False), repeat=len(truths))
        ]

    return chances


def _fixed(answer: Callable[[int], Verdict]) -> Callable[[Sequence[Verdict]], Chances]:
    return lambda truths: [(Fraction(1), [answer(n) for n in range(len(truths))])]


def _expected(chances: Callable[[Sequence[Verdict]], Chances]) -> Fraction:
    """Exact expected XP of a first round of the day: 8 fresh tier 1 items with 3, 4 or 5
    legitimate ones (the composer's split, equally likely) in every order, each way the
    responder can answer weighted by its chance, through answer_xp and round_bonus."""
    total = Fraction(0)
    for legitimate in (3, 4, 5):
        orders = list(combinations(range(8), legitimate))
        for places in orders:
            truths = [LEGITIMATE if n in places else PHISHING for n in range(8)]
            for chance, verdicts in chances(truths):
                answers = [
                    AnsweredItem(
                        item=item(f"i{n}", answer=truth), fresh=True, verdict=v, seconds_taken=SLOW
                    )
                    for n, (truth, v) in enumerate(zip(truths, verdicts, strict=True))
                ]
                total += chance * round_total(closed(answers)) / (3 * len(orders))
    return total


ALWAYS_PHISHING = _fixed(lambda _: PHISHING)
ALWAYS_LEGITIMATE = _fixed(lambda _: LEGITIMATE)
ALTERNATING = _fixed(lambda n: PHISHING if n % 2 == 0 else LEGITIMATE)


@pytest.mark.parametrize(
    ("responder", "xp"),
    [
        (ALWAYS_PHISHING, 60),
        (ALWAYS_LEGITIMATE, 60),
        (ALTERNATING, 60),
    ],
)
def test_expected_xp_of_responders_that_ignore_the_content(
    responder: Callable[[Sequence[Verdict]], Chances], xp: int
) -> None:
    """Pinned for docs/progression.md: 40 for the items (half are right, on average over
    the split and the order) and 20 in bonuses. Always one verdict sees, in the round
    summary, that it flagged every genuine message or missed every phish."""
    assert _expected(responder) == xp


@pytest.mark.parametrize(
    ("p", "xp"),
    [
        (Fraction(1), 100),
        (Fraction(85, 100), 88),
        (Fraction(70, 100), 76),
        (Fraction(60, 100), 68),
        (Fraction(1, 2), 60),
    ],
)
def test_expected_xp_of_a_learner_right_with_chance_p(p: Fraction, xp: int) -> None:
    """80 p + 20 at tier 1 (random answering is p = 1/2). The order of the items does not
    matter to such a learner, so one order per split is enough here."""
    total = Fraction(0)
    for legitimate in (3, 4, 5):
        truths = [PHISHING] * (8 - legitimate) + [LEGITIMATE] * legitimate
        for chance, verdicts in _right_with(p)(truths):
            answers = [
                AnsweredItem(
                    item=item(f"i{n}", answer=t), fresh=True, verdict=v, seconds_taken=SLOW
                )
                for n, (t, v) in enumerate(zip(truths, verdicts, strict=True))
            ]
            total += chance * round_total(closed(answers)) / 3
    assert total == xp


def test_the_day_opens_once_in_one_zone() -> None:
    ledger = DayLedger()
    assert open_day(ledger, T0, UTC) is not ledger
    opened = open_day(ledger, T0, UTC)
    assert open_day(opened, T0 + timedelta(hours=11), UTC) is opened
