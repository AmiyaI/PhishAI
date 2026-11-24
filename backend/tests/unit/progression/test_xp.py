from collections.abc import Sequence
from datetime import UTC, datetime, timedelta, tzinfo
from fractions import Fraction
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.models import Verdict
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.rounds import ClosedRound, RoundStatus
from phishai.domain.progression.xp import (
    DEFAULT_XP_RULES,
    BalanceOutcome,
    DayLedger,
    ItemOutcome,
    RecentCalls,
    RoundXp,
    XpRules,
    analysis_xp,
    item_value,
    open_day,
    recent_balanced_accuracy,
    record_calls,
    review_xp,
    round_balance,
    round_xp,
)

from .factories import LEGITIMATE, PHISHING, T0, answered, answers_of, closed, round_of
from .zones import all_zones, zone

R = DEFAULT_XP_RULES
NEW_YORK = ZoneInfo("America/New_York")
PROVEN = RecentCalls(phishing=(True,) * 20, legitimate=(True,) * 20)  # clearly discriminating
GUESSER = RecentCalls(phishing=(True,) * 20, legitimate=(False,) * 20)  # always "phishing"
PERFECT = (True,) * 4


def settle(
    round_: ClosedRound,
    *,
    ledger: DayLedger | None = None,
    calls: RecentCalls = PROVEN,
    zone_: tzinfo = UTC,
) -> RoundXp:
    return round_xp(round_, ledger=ledger or DayLedger(), calls=calls, zone=zone_)


def at_xp(xp: int, *, first_paid: bool = True, at: datetime = T0) -> DayLedger:
    """A ledger for the day of `at` with this much XP already earned."""
    day = open_day(DayLedger(), at, UTC).day
    return DayLedger(day=day, xp=xp, first_round_paid=first_paid)


def tiered(tier: int, answers: Sequence[bool] = PERFECT) -> ClosedRound:
    return closed(
        [answered(PHISHING, correct=c, tier=tier, item_id=f"p{i}") for i, c in enumerate(answers)]
        + [
            answered(LEGITIMATE, correct=c, tier=tier, item_id=f"l{i}")
            for i, c in enumerate(answers)
        ]
    )


# Item values and a typical round


@pytest.mark.parametrize(
    ("tier", "xp", "paid"),
    [
        (1, 10, [10] * 8),
        (2, 15, [15] * 8),
        (3, 20, [20] * 7 + [12]),  # 140, then 10 to reach 150 and a quarter of the other 10
    ],
)
def test_a_correct_call_is_ten_xp_times_the_tier(tier: int, xp: int, paid: list[int]) -> None:
    assert item_value(tier) == xp
    result = settle(tiered(tier), ledger=at_xp(0))
    assert [i.xp for i in result.items] == paid  # phishing and legitimate alike


def test_unknown_tiers_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown tier"):
        item_value(4)


def test_a_perfect_first_round_of_the_day_earns_one_hundred() -> None:
    result = settle(round_of(PERFECT, PERFECT))
    assert (result.item_total, result.completion, result.first_of_day, result.total) == (
        80,
        10,
        10,
        100,
    )
    assert (result.status, result.balance, result.discriminating) == (
        RoundStatus.COUNTS,
        BalanceOutcome.BALANCED,
        True,
    )
    assert (result.ledger.xp, result.ledger.first_round_paid) == (100, True)


def test_a_typical_first_round_earns_eighty() -> None:
    """6 of 8 right at tier 1, balanced: the round the level pacing assumes."""
    result = settle(round_of((True, True, True, False), (True, True, True, False)))
    assert (result.item_total, result.completion, result.first_of_day) == (60, 10, 10)


def test_wrong_too_fast_and_already_seen_items_earn_nothing() -> None:
    answers = [
        answered(PHISHING, item_id="right"),
        answered(PHISHING, correct=False, item_id="wrong"),
        answered(PHISHING, too_fast=True, item_id="fast"),
        answered(PHISHING, item_id="r2"),
        answered(PHISHING, fresh=False, item_id="seen"),
        *answers_of([], PERFECT),
    ]
    result = settle(closed(answers), ledger=at_xp(0))
    assert [(i.xp, i.outcome) for i in result.items[:5]] == [
        (10, ItemOutcome.AWARDED),
        (0, ItemOutcome.WRONG),
        (0, ItemOutcome.TOO_FAST),
        (10, ItemOutcome.AWARDED),
        (0, ItemOutcome.NOT_FRESH),
    ]


# Rounds that do not count (reviews: Claude 1, Codex 3)


def test_a_tiny_round_earns_nothing() -> None:
    result = settle(round_of((True, True), (True, True)))
    assert (result.status, result.total, result.ledger.first_round_paid) == (
        RoundStatus.TOO_SMALL,
        0,
        False,
    )
    assert {i.outcome for i in result.items} == {ItemOutcome.NOT_COUNTED}
    with pytest.raises(ValidationError):
        closed([])


def test_an_abandoned_round_earns_nothing_but_its_misses_count() -> None:
    answers = [*answers_of(PERFECT, (True, True, True)), answered(LEGITIMATE, unanswered=True)]
    result = settle(closed(answers), calls=RecentCalls())
    assert (result.status, result.total) == (RoundStatus.ABANDONED, 0)
    assert result.calls == RecentCalls(phishing=PERFECT, legitimate=(True, True, True, False))


def test_a_round_of_items_already_rewarded_earns_nothing_at_all() -> None:
    stale = round_of(PERFECT, PERFECT, fresh=False)
    result = settle(stale, ledger=at_xp(150, first_paid=False))
    assert (result.status, result.total, result.completion, result.first_of_day) == (
        RoundStatus.TOO_FEW_FRESH,
        0,
        0,
        0,
    )
    assert result.calls == PROVEN  # and it teaches the recent calls nothing


# The discrimination bar


def test_recent_balanced_accuracy_needs_ten_of_each_class() -> None:
    assert (
        recent_balanced_accuracy(RecentCalls(phishing=(True,) * 9, legitimate=(True,) * 20)) is None
    )
    ten = RecentCalls(phishing=(True,) * 10, legitimate=(True,) * 5 + (False,) * 5)
    assert recent_balanced_accuracy(ten) == Fraction(3, 4)
    assert recent_balanced_accuracy(GUESSER) == Fraction(1, 2)


def test_recent_calls_keep_the_last_fifty_fresh_answers_per_class() -> None:
    full = RecentCalls(phishing=(True,) * 50, legitimate=(False,) * 50)
    calls = record_calls(full, answers_of(PERFECT, PERFECT))
    assert calls.phishing == (True,) * 50
    assert calls.legitimate == (False,) * 46 + (True,) * 4
    unchanged = record_calls(GUESSER, answers_of(PERFECT, PERFECT, fresh=False))
    assert unchanged == GUESSER


def test_until_there_are_enough_calls_the_round_must_be_balanced() -> None:
    new = RecentCalls()
    balanced = settle(round_of((True, True, True, False), (True, True, True, False)), calls=new)
    assert (balanced.discriminating, balanced.total) == (True, 80)
    one_sided = settle(round_of(PERFECT, (False,) * 4), calls=new)
    assert (one_sided.discriminating, one_sided.total) == (False, 0)
    assert {i.outcome for i in one_sided.items[:4]} == {ItemOutcome.WITHHELD}


def test_a_learner_whose_recent_calls_are_balanced_earns_from_an_off_round() -> None:
    off = settle(round_of(PERFECT, (True, False, False, False)), ledger=at_xp(0, first_paid=False))
    assert (off.balance, off.discriminating) == (BalanceOutcome.UNBALANCED, True)
    assert (off.item_total, off.completion, off.first_of_day) == (50, 0, 10)


def test_a_guesser_earns_nothing_even_from_a_lucky_perfect_round() -> None:
    lucky = settle(round_of(PERFECT, PERFECT), calls=GUESSER)
    assert (lucky.balance, lucky.discriminating, lucky.total) == (
        BalanceOutcome.BALANCED,
        False,
        0,
    )
    assert lucky.ledger.first_round_paid is False


@pytest.mark.parametrize(("cleared", "pays"), [(2, True), (1, False)])
def test_the_bar_is_sixty_five_percent_balanced_accuracy(cleared: int, pays: bool) -> None:
    """The perfect round below makes the window 20 of 20 caught and 4 + `cleared` of 20
    cleared: 6 of 20 is (1 + 0.30) / 2 = 0.65 exactly, 5 of 20 is 0.625."""
    prior = RecentCalls(
        phishing=(True,) * 16, legitimate=(True,) * cleared + (False,) * (16 - cleared)
    )
    result = settle(round_of(PERFECT, PERFECT), calls=prior)
    assert recent_balanced_accuracy(result.calls) == (Fraction(13, 20) if pays else Fraction(5, 8))
    assert (result.discriminating, result.total > 0) == (pays, pays)


def test_round_balance_is_more_than_half_of_each_fresh_class() -> None:
    def balance(phishing: Sequence[bool], legitimate: Sequence[bool]) -> BalanceOutcome:
        return round_balance(answers_of(phishing, legitimate))

    assert balance((True, True, True, False), (True, True, True, False)) is BalanceOutcome.BALANCED
    assert balance((True, True, False, False), PERFECT) is BalanceOutcome.UNBALANCED
    assert balance((True, True, False), (True, True, True)) is BalanceOutcome.BALANCED
    assert balance((True, False, False), (True, True, True)) is BalanceOutcome.UNBALANCED
    fast = [answered(PHISHING, too_fast=True, item_id=f"p{i}") for i in range(4)]
    assert round_balance(fast + answers_of([], PERFECT)) is BalanceOutcome.UNBALANCED


# The daily caps


@pytest.mark.parametrize(
    ("earned", "tier", "first_item", "outcome"),
    [
        (0, 1, 10, ItemOutcome.AWARDED),
        (140, 1, 10, ItemOutcome.AWARDED),
        (150, 1, 2, ItemOutcome.REDUCED),  # a quarter of 10, rounded down
        (150, 2, 3, ItemOutcome.REDUCED),
        (150, 3, 5, ItemOutcome.REDUCED),
        (145, 3, 8, ItemOutcome.REDUCED),  # 5 at full rate, then a quarter of 15
        (296, 3, 4, ItemOutcome.CAPPED),  # a quarter of 20 is 5, but only 4 are left
        (300, 1, 0, ItemOutcome.CAPPED),
    ],
)
def test_the_soft_cap_pays_a_quarter_and_the_hard_cap_stops_at_three_hundred(
    earned: int, tier: int, first_item: int, outcome: ItemOutcome
) -> None:
    result = settle(tiered(tier), ledger=at_xp(earned))
    assert (result.items[0].xp, result.items[0].outcome) == (first_item, outcome)
    assert result.ledger.xp <= 300


def test_a_round_that_crosses_the_soft_cap() -> None:
    result = settle(round_of(PERFECT, PERFECT), ledger=at_xp(140))
    assert [i.xp for i in result.items] == [10, 2, 2, 2, 2, 2, 2, 2]
    assert (result.completion, result.first_of_day, result.ledger.xp) == (2, 0, 166)


def test_past_the_soft_cap_only_a_balanced_round_pays() -> None:
    result = settle(round_of(PERFECT, (True, False, False, False)), ledger=at_xp(150))
    assert (result.discriminating, result.balance) == (True, BalanceOutcome.UNBALANCED)
    assert (result.total, result.ledger.xp) == (0, 150)
    assert {
        i.outcome for i in result.items if i.xp == 0 and i.outcome is not ItemOutcome.WRONG
    } == {ItemOutcome.REDUCED}


def test_the_hard_cap_holds_whatever_is_played() -> None:
    ledger = DayLedger()
    for n in range(40):
        ledger = settle(tiered(3), ledger=ledger, calls=PROVEN).ledger
        ledger = analysis_xp(ledger=ledger, at=T0 + timedelta(minutes=n), zone=UTC).ledger
    assert ledger.xp == 300


def test_the_first_round_bonus_is_paid_once_a_day() -> None:
    first = settle(round_of(PERFECT, PERFECT))
    second = settle(round_of(PERFECT, PERFECT, prefix="b"), ledger=first.ledger)
    tomorrow = settle(round_of(PERFECT, PERFECT, at=T0 + timedelta(days=1)), ledger=second.ledger)
    assert [first.first_of_day, second.first_of_day, tomorrow.first_of_day] == [10, 0, 10]
    assert tomorrow.ledger.xp == 100


# The zone is client supplied (review: Claude 3)


def test_changing_zone_does_not_open_a_second_day() -> None:
    west, east = ZoneInfo("Etc/GMT+12"), ZoneInfo("Pacific/Kiritimati")
    noon = datetime(2026, 1, 1, 12, tzinfo=UTC)  # 1 January in the west, 2 January in the east
    first = settle(round_of(PERFECT, PERFECT, at=noon), zone_=west)
    hop = settle(
        round_of(PERFECT, PERFECT, at=noon + timedelta(hours=1), prefix="b"),
        ledger=first.ledger,
        zone_=east,
    )
    assert hop.ledger.day == first.ledger.day
    assert hop.first_of_day == 0
    assert hop.ledger.xp == first.ledger.xp + hop.total
    review = review_xp(
        answered(PHISHING), ledger=hop.ledger, calls=PROVEN, at=noon + timedelta(hours=2), zone=east
    )
    assert review.ledger.day == first.ledger.day


def _windows_xp(events: list[tuple[datetime, int]], hours: int) -> int:
    """The most XP earned in any `hours` elapsed hours."""
    best = 0
    for start, _ in events:
        best = max(
            best,
            sum(xp for when, xp in events if start <= when < start + timedelta(hours=hours)),
        )
    return best


def test_zone_hopping_cannot_beat_the_stated_bounds() -> None:
    """Adversarial play: a perfect learner who rounds every few minutes to hours and reports
    a zone chosen to open a new day as early as possible (or at random). Whatever the
    zones, a day never holds more than 300 XP, at most 3 days open in any 24 elapsed hours
    (so at most 1,200 XP: four days touch the window) and at most 34 in 30 days."""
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
        ledger = DayLedger()
        calls = PROVEN
        instant = datetime(2026, 3, 1, tzinfo=UTC) + timedelta(hours=rng.randint(0, 5000))
        events: list[tuple[datetime, int]] = []
        days: list[datetime] = []
        start = instant
        while instant < start + timedelta(days=30):
            # The zone that would open a new day now, if any does; else a random one.
            opening = [z for z in zones if open_day(ledger, instant, z) is not ledger]
            tz = opening[0] if opening and trial % 2 == 0 else rng.choice(zones)
            result = settle(
                round_of(PERFECT, PERFECT, at=instant, prefix=f"{instant.timestamp()}"),
                ledger=ledger,
                calls=calls,
                zone_=tz,
            )
            if result.ledger.day != ledger.day:
                days.append(instant)
            assert result.ledger.xp <= 300
            events.append((instant, result.total))
            ledger, calls = result.ledger, result.calls
            instant += timedelta(minutes=rng.choice([1, 7, 30, 90, 240, 600]))
        assert _windows_xp(events, 24) <= 4 * 300
        assert max(sum(d <= o < d + timedelta(hours=24) for o in days) for d in days) <= 3
        assert len(days) <= 34


def test_one_zone_opens_a_day_per_local_date() -> None:
    """Thirty elapsed days from midnight on 1 March in New York end at 01:00 on 31 March,
    after the clocks go forward: activity every 45 minutes opens 31 days, one per date."""
    ledger = DayLedger()
    opened = 0
    instant = datetime(2026, 3, 1, 5, tzinfo=UTC)
    end = instant + timedelta(days=30)
    while instant < end:
        after = open_day(ledger, instant, NEW_YORK)
        opened += after is not ledger
        ledger = after
        instant += timedelta(minutes=45)
    assert opened == 31


# Review and analysis


def test_review_pays_five_for_a_correct_answer_up_to_three_a_day() -> None:
    ledger = DayLedger()
    paid = []
    for _ in range(5):
        payout = review_xp(
            answered(PHISHING, fresh=False), ledger=ledger, calls=PROVEN, at=T0, zone=UTC
        )
        paid.append(payout.xp)
        ledger = payout.ledger
    assert paid == [5, 5, 5, 0, 0]
    assert (ledger.xp, ledger.reviews) == (15, 3)
    next_day = review_xp(
        answered(PHISHING), ledger=ledger, calls=PROVEN, at=T0 + timedelta(days=1), zone=UTC
    )
    assert next_day.xp == 5


@pytest.mark.parametrize(
    ("answer", "calls"),
    [
        (answered(PHISHING, correct=False), PROVEN),
        (answered(PHISHING, too_fast=True), PROVEN),
        (answered(PHISHING), GUESSER),
        (answered(PHISHING), RecentCalls()),
    ],
)
def test_review_needs_a_credited_answer_and_balanced_recent_calls(
    answer: AnsweredItem, calls: RecentCalls
) -> None:
    payout = review_xp(answer, ledger=DayLedger(), calls=calls, at=T0, zone=UTC)
    assert (payout.xp, payout.ledger.reviews) == (0, 0)


def test_analysis_pays_ten_up_to_two_a_day_and_respects_the_hard_cap() -> None:
    ledger = DayLedger()
    paid = []
    for _ in range(4):
        payout = analysis_xp(ledger=ledger, at=T0, zone=UTC)
        paid.append(payout.xp)
        ledger = payout.ledger
    assert paid == [10, 10, 0, 0]
    assert analysis_xp(ledger=at_xp(295), at=T0, zone=UTC).xp == 5
    assert review_xp(answered(PHISHING), ledger=at_xp(298), calls=PROVEN, at=T0, zone=UTC).xp == 2


# Rules


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tier_multipliers": {1: Fraction(1), 2: Fraction(2)}}, "every tier"),
        ({"tier_multipliers": {1: Fraction(2), 2: Fraction(1), 3: Fraction(3)}}, "never fall"),
        ({"tier_multipliers": {1: Fraction(1, 2), 2: Fraction(1), 3: Fraction(2)}}, "start at 1"),
        ({"over_cap_rate": Fraction(3, 2)}, "share"),
        ({"over_cap_rate": Fraction(-1, 2)}, "share"),
        ({"daily_hard_cap": 149}, "hard cap"),
        ({"min_recent_calls": 0}, "window"),
        ({"min_recent_calls": 51}, "window"),
        ({"min_balanced_accuracy": Fraction(1, 2)}, "above chance"),
        ({"min_balanced_accuracy": Fraction(11, 10)}, "above chance"),
        ({"correct_call": 0}, "at least 1"),
        ({"review_daily_limit": 0}, "at least 1"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        XpRules(**changes)  # type: ignore[arg-type]


def test_default_numbers() -> None:
    assert (R.correct_call, R.daily_soft_cap, R.over_cap_rate, R.daily_hard_cap) == (
        10,
        150,
        Fraction(1, 4),
        300,
    )
    assert dict(R.tier_multipliers) == {1: 1, 2: Fraction(3, 2), 3: 2}
    assert (R.round_completion_bonus, R.first_round_bonus) == (10, 10)
    assert (R.recent_calls, R.min_recent_calls, R.min_balanced_accuracy) == (
        50,
        10,
        Fraction(13, 20),
    )
    assert (R.review_xp, R.review_daily_limit, R.analysis_xp, R.analysis_daily_limit) == (
        5,
        3,
        10,
        2,
    )


def test_ledgers_round_trip_through_json() -> None:
    ledger = settle(
        round_of(PERFECT, PERFECT, at=datetime(2026, 3, 8, 12, tzinfo=NEW_YORK)), zone_=NEW_YORK
    ).ledger
    assert set(ledger.model_dump(mode="json")) == {
        "day",
        "xp",
        "firstRoundPaid",
        "reviews",
        "analyses",
    }
    assert DayLedger.model_validate(ledger.model_dump(mode="json")) == ledger
    assert RecentCalls.model_validate(PROVEN.model_dump(mode="json")) == PROVEN


def test_round_xp_invariants_over_random_rounds() -> None:
    """Never negative, never past an item's value, never past the hard cap, nothing for an
    item that is not fresh, right and plausible, and the ledger never goes down."""
    rng = Random(11)
    verdicts = list(Verdict)
    ledger, calls = DayLedger(), RecentCalls()
    instant = T0
    for n in range(1500):
        answers = [
            answered(
                rng.choice(verdicts),
                correct=rng.random() < 0.7,
                tier=rng.randint(1, 3),
                too_fast=rng.random() < 0.1,
                fresh=rng.random() < 0.9,
                unanswered=rng.random() < 0.02,
                item_id=f"{n}-{i}",
            )
            for i in range(rng.randint(5, 9))
        ]
        result = round_xp(closed(answers, at=instant), ledger=ledger, calls=calls, zone=NEW_YORK)
        same_day = result.ledger.day == ledger.day
        assert result.ledger.xp == (ledger.xp if same_day else 0) + result.total
        assert result.ledger.xp <= 300
        for answer, paid in zip(answers, result.items, strict=True):
            assert 0 <= paid.xp <= item_value(answer.item.tier)
            if paid.xp:
                assert answer.fresh
                assert answer.credited
                assert result.discriminating
        if result.status is not RoundStatus.COUNTS:
            assert result.total == 0
        ledger, calls = result.ledger, result.calls
        instant += timedelta(minutes=rng.randint(1, 600))


@pytest.mark.parametrize(
    "changes",
    [
        {"daily_hard_cap": 150},  # equal to the soft cap
        {"over_cap_rate": Fraction(0)},
        {"over_cap_rate": Fraction(1)},
        {"min_recent_calls": 1},
        {"min_recent_calls": 50},
        {"min_balanced_accuracy": Fraction(1)},
        {"correct_call": 1, "review_daily_limit": 1, "analysis_xp": 1},
    ],
)
def test_rules_accept_their_edge_values(changes: dict[str, object]) -> None:
    assert XpRules(**changes).daily_soft_cap == 150  # type: ignore[arg-type]


def test_review_pays_at_exactly_the_bar() -> None:
    at_bar = RecentCalls(phishing=(True,) * 20, legitimate=(True,) * 6 + (False,) * 14)
    assert recent_balanced_accuracy(at_bar) == Fraction(13, 20)
    assert review_xp(answered(PHISHING), ledger=DayLedger(), calls=at_bar, at=T0, zone=UTC).xp == 5


def test_blind_grinding_earns_nothing() -> None:
    """Review (Codex 2): 100 fresh tier 1 rounds of 4 phishing and 4 legitimate items in a
    day, always answering phishing, exactly 2 seconds on 200 characters, used to earn 922
    XP and 8 more for every further round."""
    ledger, calls = DayLedger(), RecentCalls()
    for n in range(100):
        answers = [
            AnsweredItem(
                item=answered(truth, item_id=f"{n}-{i}").item,
                fresh=True,
                content_chars=200,
                verdict=PHISHING,
                seconds_taken=2.0,
            )
            for i, truth in enumerate([PHISHING] * 4 + [LEGITIMATE] * 4)
        ]
        result = settle(closed(answers, at=T0 + timedelta(minutes=n)), ledger=ledger, calls=calls)
        ledger, calls = result.ledger, result.calls
    assert ledger.xp == 0
