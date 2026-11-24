"""XP: what a closed round, a review and an analysis earn, and the learner's daily ledger.

XP rewards telling phishing from legitimate messages: never the number of "phishing"
verdicts, never speed, and it is never taken away. Every number lives in XpRules with the
reason for it. Each function is a pure calculation on the state the caller stores (the
day's ledger, the learner's recent calls) and returns the new state with the award.

The day. XP limits run per learner day: `open_day` starts a new ledger only when
phishai.domain.progression.days.day_step says the instant starts a new day, the same rule
the streak uses, so changing the time zone cannot reset the caps or earn a second first
round bonus while the learner's current day is still running anywhere.

A round's XP is settled when it closes, and only a round that counts (finished, with at
least 3 fresh items of each class: phishai.domain.progression.rounds) earns any:
1. Item XP: 10 for each fresh item answered correctly at a plausible speed, times 1, 1.5
   or 2 for tiers 1, 2 and 3, the same for phishing and legitimate items.
2. Discrimination. Nothing is paid unless the learner's recent answers tell the classes
   apart: balanced accuracy (the mean of the share of phishing items caught and the share
   of legitimate items cleared) of at least 65 percent over their last 50 fresh phishing
   and 50 fresh legitimate items, this round included. Until there are 10 of each (about
   three rounds), the round itself must be balanced (more than half right in each class).
   A responder who does not discriminate (always one verdict, alternating, or random) has
   an expected balanced accuracy of exactly 50 percent, so they almost never clear it:
   always one verdict never, a random responder with full windows about 2 rounds in 1,000
   (P(Bin(100, 1/2) >= 65)). A learner right 70 percent of the time clears it 88 rounds in
   100, at 80 percent all but 1 in 10,000. The bar needs many recent calls, not one round:
   a random responder gets a single 8 item round balanced about one time in five, and with
   only the last 20 of each class it would still clear the bar 4 rounds in 100, which a
   bot playing all day turns into a steady income.
3. The soft cap: past 150 XP in a day, item XP and the completion bonus pay a quarter
   (rounded down per item), and only for a balanced round.
4. Completion bonus, 10: a balanced round.
5. First round bonus, 10: the first round of the day that earns.
6. The hard cap: at most 300 XP in a day from every source. About two rounds at full rate
   and eight more at a quarter, so a keen learner is never stopped early, while a bot that
   plays all day is bounded.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType

from phishai.domain.models import DomainModel, Verdict
from phishai.domain.progression.days import DayMark, day_step
from phishai.domain.progression.items import TIERS, AnsweredItem, Count
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    ClosedRound,
    RoundRules,
    RoundStatus,
)


def _default_multipliers() -> Mapping[int, Fraction]:
    return MappingProxyType({1: Fraction(1), 2: Fraction(3, 2), 3: Fraction(2)})


@dataclass(frozen=True, slots=True)
class XpRules:
    # A correct call is worth the same whether the item was phishing or legitimate, so the
    # only way to earn more is to be right more often, not to say "phishing" more often.
    correct_call: int = 10
    # Harder items pay more (10, 15 and 20 XP), as Hack The Box and TryHackMe scale points by
    # difficulty; the adaptive selector keeps each learner near 80 percent success, so the
    # tier a learner sees rises with their skill and so does their XP.
    tier_multipliers: Mapping[int, Fraction] = field(default_factory=_default_multipliers)
    # Item and completion XP past this much in one day pays a quarter (rounded down), and
    # only for a balanced round. One typical round earns about 80 XP, so this bites after
    # about two rounds: a binge does not outpace steady daily practice, which is what the
    # retention evidence favors, without stopping someone who wants to keep playing.
    daily_soft_cap: int = 150
    over_cap_rate: Fraction = Fraction(1, 4)
    # Everything a day can earn, from every source.
    daily_hard_cap: int = 300
    round_completion_bonus: int = 10
    first_round_bonus: int = 10
    # The discrimination bar (see the module doc): the last `recent_calls` fresh items of
    # each class decide once there are `min_recent_calls` of each.
    recent_calls: int = 50
    min_recent_calls: int = 10
    min_balanced_accuracy: Fraction = Fraction(13, 20)
    # Answering a past miss correctly on review, and analyzing a real message, each with a
    # daily limit so neither becomes the cheap way to level up.
    review_xp: int = 5
    review_daily_limit: int = 3
    analysis_xp: int = 10
    analysis_daily_limit: int = 2

    def __post_init__(self) -> None:
        if set(self.tier_multipliers) != set(TIERS):
            raise ValueError("XP rules set a multiplier for every tier")
        ordered = [self.tier_multipliers[tier] for tier in TIERS]
        if ordered[0] < 1 or ordered != sorted(ordered):
            raise ValueError("tier multipliers start at 1 or more and never fall")
        if not 0 <= self.over_cap_rate <= 1:
            raise ValueError("the over cap rate is a share between 0 and 1")
        if self.daily_hard_cap < self.daily_soft_cap:
            raise ValueError("the hard cap is at least the soft cap")
        if not 0 < self.min_recent_calls <= self.recent_calls:
            raise ValueError("the recent calls sample fits in its window")
        if not Fraction(1, 2) < self.min_balanced_accuracy <= 1:
            raise ValueError("the balanced accuracy bar is above chance and at most 1")
        whole_numbers = (
            self.correct_call,
            self.daily_soft_cap,
            self.round_completion_bonus,
            self.first_round_bonus,
            self.review_xp,
            self.review_daily_limit,
            self.analysis_xp,
            self.analysis_daily_limit,
        )
        if min(whole_numbers) < 1:
            raise ValueError("XP amounts and limits are at least 1")


DEFAULT_XP_RULES = XpRules()


def item_value(tier: int, rules: XpRules = DEFAULT_XP_RULES) -> int:
    """Full XP for a correct call on an item of this tier."""
    if tier not in rules.tier_multipliers:
        raise ValueError("unknown tier")
    return math.floor(rules.correct_call * rules.tier_multipliers[tier])


# The day's ledger


class DayLedger(DomainModel):
    """What the learner has earned in their current day."""

    day: DayMark | None = None
    xp: Count = 0
    first_round_paid: bool = False
    reviews: Count = 0
    analyses: Count = 0


def open_day(ledger: DayLedger, instant: datetime, zone: tzinfo) -> DayLedger:
    """The ledger for the learner's day at `instant`: the same one, or a fresh one when the
    instant starts a new day (phishai.domain.progression.days.day_step)."""
    step = day_step(ledger.day, instant, zone)
    return DayLedger(day=step.mark) if step.new else ledger


def _room(earned: int, rules: XpRules) -> int:
    return max(0, rules.daily_hard_cap - earned)


# Recent calls: the discrimination bar


class RecentCalls(DomainModel):
    """The learner's latest fresh answers per class, oldest first: caught, and cleared."""

    phishing: tuple[bool, ...] = ()
    legitimate: tuple[bool, ...] = ()


def record_calls(
    calls: RecentCalls, answers: Iterable[AnsweredItem], rules: XpRules = DEFAULT_XP_RULES
) -> RecentCalls:
    """Calls after these answers: fresh ones only; an unanswered item counts as a miss."""
    phishing, legitimate = list(calls.phishing), list(calls.legitimate)
    for answered in answers:
        if answered.fresh:
            window = phishing if answered.item.answer is Verdict.PHISHING else legitimate
            window.append(answered.credited)
    keep = rules.recent_calls
    return RecentCalls(phishing=tuple(phishing[-keep:]), legitimate=tuple(legitimate[-keep:]))


def recent_balanced_accuracy(
    calls: RecentCalls, rules: XpRules = DEFAULT_XP_RULES
) -> Fraction | None:
    """Balanced accuracy over the recent calls, or None until there are enough of each."""
    if min(len(calls.phishing), len(calls.legitimate)) < rules.min_recent_calls:
        return None
    caught = Fraction(sum(calls.phishing), len(calls.phishing))
    cleared = Fraction(sum(calls.legitimate), len(calls.legitimate))
    return (caught + cleared) / 2


# Rounds


class ItemOutcome(StrEnum):
    AWARDED = "awarded"
    REDUCED = "reduced"  # some or all of it past the daily soft cap
    CAPPED = "capped"  # some or all of it past the daily hard cap
    WITHHELD = "withheld"  # right, but recent calls do not show balanced accuracy
    WRONG = "wrong"
    NOT_FRESH = "not_fresh"  # this scenario or its template was served before
    TOO_FAST = "too_fast"
    NOT_COUNTED = "not_counted"  # the round does not count


class ItemXp(DomainModel):
    xp: Count
    outcome: ItemOutcome


class BalanceOutcome(StrEnum):
    BALANCED = "balanced"  # more than half the fresh items right in both classes
    UNBALANCED = "unbalanced"


def round_balance(answers: Sequence[AnsweredItem]) -> BalanceOutcome:
    """Whether more than half the fresh items of each class were credited. Always one
    verdict gets one class entirely wrong, so it is never balanced."""
    fresh = [a for a in answers if a.fresh]
    for verdict in Verdict:
        of_class = [a for a in fresh if a.item.answer is verdict]
        if 2 * sum(a.credited for a in of_class) <= len(of_class):
            return BalanceOutcome.UNBALANCED
    return BalanceOutcome.BALANCED


class RoundXp(DomainModel):
    status: RoundStatus
    balance: BalanceOutcome | None  # None when the round does not count
    discriminating: bool
    items: tuple[ItemXp, ...]  # one per served item, in the order served
    completion: Count
    first_of_day: Count
    ledger: DayLedger  # the day's ledger after this round
    calls: RecentCalls  # the recent calls after this round

    @property
    def item_total(self) -> int:
        return sum(i.xp for i in self.items)

    @property
    def total(self) -> int:
        return self.item_total + self.completion + self.first_of_day


def _ungraded(answered: AnsweredItem) -> ItemOutcome | None:
    """Why an item of a round that counts (every item answered) earns nothing whatever the
    day, or None when it can earn."""
    if not answered.correct:
        return ItemOutcome.WRONG
    if not answered.fresh:
        return ItemOutcome.NOT_FRESH
    if answered.too_fast:
        return ItemOutcome.TOO_FAST
    return None


def _pay(amount: int, earned: int, *, balanced: bool, rules: XpRules) -> ItemXp:
    """`amount` at full rate up to the soft cap, past it a quarter for a balanced round,
    and never past the hard cap."""
    full = min(amount, max(0, rules.daily_soft_cap - earned))
    over = amount - full
    reduced = math.floor(over * rules.over_cap_rate) if balanced else 0
    paid = min(full + reduced, _room(earned, rules))
    if paid < full + reduced:
        return ItemXp(xp=paid, outcome=ItemOutcome.CAPPED)
    return ItemXp(xp=paid, outcome=ItemOutcome.REDUCED if over else ItemOutcome.AWARDED)


def round_xp(
    closed: ClosedRound,
    *,
    ledger: DayLedger,
    calls: RecentCalls,
    zone: tzinfo,
    rules: XpRules = DEFAULT_XP_RULES,
    round_rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundXp:
    """Everything a closed round earns, with the ledger and recent calls after it. Call it
    once for every closed round, finished or not: an abandoned round earns nothing but its
    fresh items still count, unanswered ones as misses, toward the recent calls."""
    calls = record_calls(calls, closed.answered, rules)
    ledger = open_day(ledger, closed.closed_at, zone)
    status = closed.status(round_rules)
    if status is not RoundStatus.COUNTS:
        nothing = tuple(ItemXp(xp=0, outcome=ItemOutcome.NOT_COUNTED) for _ in closed.answered)
        return RoundXp(
            status=status,
            balance=None,
            discriminating=False,
            items=nothing,
            completion=0,
            first_of_day=0,
            ledger=ledger,
            calls=calls,
        )
    balance = round_balance(closed.answered)
    balanced = balance is BalanceOutcome.BALANCED
    recent = recent_balanced_accuracy(calls, rules)
    discriminating = balanced if recent is None else recent >= rules.min_balanced_accuracy
    earned = ledger.xp
    items = []
    for answered in closed.answered:
        reason = _ungraded(answered)
        if reason is not None:
            items.append(ItemXp(xp=0, outcome=reason))
        elif not discriminating:
            items.append(ItemXp(xp=0, outcome=ItemOutcome.WITHHELD))
        else:
            paid = _pay(
                item_value(answered.item.tier, rules), earned, balanced=balanced, rules=rules
            )
            items.append(paid)
            earned += paid.xp
    completion = 0
    if discriminating and balanced:
        completion = _pay(rules.round_completion_bonus, earned, balanced=True, rules=rules).xp
        earned += completion
    first = 0
    paid_first = ledger.first_round_paid
    if discriminating and not paid_first:
        first = min(rules.first_round_bonus, _room(earned, rules))
        earned += first
        paid_first = True
    return RoundXp(
        status=status,
        balance=balance,
        discriminating=discriminating,
        items=tuple(items),
        completion=completion,
        first_of_day=first,
        ledger=ledger.model_copy(update={"xp": earned, "first_round_paid": paid_first}),
        calls=calls,
    )


# Review and analysis


class Payout(DomainModel):
    xp: Count
    ledger: DayLedger


def review_xp(
    answered: AnsweredItem,
    *,
    ledger: DayLedger,
    calls: RecentCalls,
    at: datetime,
    zone: tzinfo,
    rules: XpRules = DEFAULT_XP_RULES,
) -> Payout:
    """XP for reviewing a past miss: paid only for answering it correctly this time, at a
    plausible speed, to a learner whose recent calls show balanced accuracy, up to the
    daily limit. A review item is never fresh, so it moves nothing else."""
    ledger = open_day(ledger, at, zone)
    recent = recent_balanced_accuracy(calls, rules)
    qualifies = (
        answered.credited
        and ledger.reviews < rules.review_daily_limit
        and recent is not None
        and recent >= rules.min_balanced_accuracy
    )
    if not qualifies:
        return Payout(xp=0, ledger=ledger)
    xp = min(rules.review_xp, _room(ledger.xp, rules))
    return Payout(
        xp=xp,
        ledger=ledger.model_copy(update={"xp": ledger.xp + xp, "reviews": ledger.reviews + 1}),
    )


def analysis_xp(
    *, ledger: DayLedger, at: datetime, zone: tzinfo, rules: XpRules = DEFAULT_XP_RULES
) -> Payout:
    """XP for analyzing a real message: the reporting habit the evidence supports. Each
    analysis is a model call under the analyzer's own quota, so it needs no accuracy bar."""
    ledger = open_day(ledger, at, zone)
    if ledger.analyses >= rules.analysis_daily_limit:
        return Payout(xp=0, ledger=ledger)
    xp = min(rules.analysis_xp, _room(ledger.xp, rules))
    return Payout(
        xp=xp,
        ledger=ledger.model_copy(update={"xp": ledger.xp + xp, "analyses": ledger.analyses + 1}),
    )
