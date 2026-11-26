"""XP: what an answer, a real round, a review and an analysis earn.

XP rewards practice and is plain and predictable. It is not a measure of integrity:
training is behind sign in and API rate limits, XP has no cash value and there are no
leaderboards, so someone inflating their own XP harms no one, and no rule here withholds
XP from an honest learner to stop them. What a certificate says is protected by its own
scoring (phishai.domain.progression.certificates). Calibration is taught by feedback
(phishai.domain.progression.rounds.calibration) and by achievements that reward not over
flagging, never by taking XP away.

- An answer: 10 XP times the tier multiplier (1, 1.5, 2: 10, 15 and 20 XP) when it is
  right, the same for phishing and legitimate items, the first time the learner meets the
  item (`fresh`). A wrong answer or a repeat earns 0. It is paid as the answer is
  recorded, so the site can show "+10" at once.
- A real round (RoundStatus.COUNTS: finished, with at least 6 fresh items, whatever kinds):
  10 for finishing it, whatever the accuracy, and 10 more for the first one of the
  learner's day.
- Reviewing a past miss: 5 when answered correctly, for the first 3 a day.
- Analyzing a real message: 10, for the first 2 a day.
XP is never negative and never taken away. The day is the learner's day
(phishai.domain.progression.days.day_step), the rule the streak uses, so changing the
time zone cannot open a second day while the current one is still running anywhere.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from fractions import Fraction
from types import MappingProxyType

from phishai.domain.models import DomainModel
from phishai.domain.progression.days import DayMark, day_step
from phishai.domain.progression.items import TIERS, AnsweredItem, Count
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    ClosedRound,
    RoundRules,
    RoundStatus,
)
from phishai.domain.stored import StoredModel


def _default_multipliers() -> Mapping[int, Fraction]:
    return MappingProxyType({1: Fraction(1), 2: Fraction(3, 2), 3: Fraction(2)})


@dataclass(frozen=True, slots=True)
class XpRules:
    # Harder items pay more (10, 15 and 20 XP), as Hack The Box and TryHackMe scale points by
    # difficulty; the adaptive selector keeps each learner near 80 percent success, so the
    # tier a learner sees rises with their skill and so does their XP.
    correct_call: int = 10
    tier_multipliers: Mapping[int, Fraction] = field(default_factory=_default_multipliers)
    round_completion_bonus: int = 10
    first_round_bonus: int = 10
    # Pacing, not penalties: a few reviews and analyses a day are worth XP, so neither
    # becomes the quickest way to level up instead of practice.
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
        amounts = (
            self.correct_call,
            self.round_completion_bonus,
            self.first_round_bonus,
            self.review_xp,
            self.review_daily_limit,
            self.analysis_xp,
            self.analysis_daily_limit,
        )
        if min(amounts) < 1:
            raise ValueError("XP amounts and limits are at least 1")


DEFAULT_XP_RULES = XpRules()


def item_value(tier: int, rules: XpRules = DEFAULT_XP_RULES) -> int:
    """XP for a right answer on a fresh item of this tier."""
    if tier not in rules.tier_multipliers:
        raise ValueError("unknown tier")
    return math.floor(rules.correct_call * rules.tier_multipliers[tier])


def answer_xp(answered: AnsweredItem, rules: XpRules = DEFAULT_XP_RULES) -> int:
    """XP for one answer, paid when it is recorded: right on a fresh item, else 0."""
    return item_value(answered.item.tier, rules) if answered.fresh and answered.correct else 0


class DayLedger(StoredModel):
    """What the learner has used of their current day's bonuses and limits."""

    day: DayMark | None = None
    first_round_paid: bool = False
    reviews: Count = 0
    analyses: Count = 0


def open_day(ledger: DayLedger, instant: datetime, zone: tzinfo) -> DayLedger:
    """The ledger for the learner's day at `instant`: the same one, or a fresh one when the
    instant starts a new day (phishai.domain.progression.days.day_step)."""
    step = day_step(ledger.day, instant, zone)
    return DayLedger(day=step.mark) if step.new else ledger


class Payout(DomainModel):
    xp: Count
    ledger: DayLedger


class RoundBonus(DomainModel):
    status: RoundStatus
    completion: Count
    first_of_day: Count
    ledger: DayLedger

    @property
    def total(self) -> int:
        return self.completion + self.first_of_day


def round_bonus(
    closed: ClosedRound,
    *,
    ledger: DayLedger,
    zone: tzinfo,
    rules: XpRules = DEFAULT_XP_RULES,
    round_rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundBonus:
    """The bonuses a closed round earns, with the day's ledger after it: only a real round
    (RoundStatus.COUNTS) earns them. Its answers were paid as they were recorded."""
    ledger = open_day(ledger, closed.closed_at, zone)
    status = closed.status(round_rules)
    if status is not RoundStatus.COUNTS:
        return RoundBonus(status=status, completion=0, first_of_day=0, ledger=ledger)
    first = 0 if ledger.first_round_paid else rules.first_round_bonus
    return RoundBonus(
        status=status,
        completion=rules.round_completion_bonus,
        first_of_day=first,
        ledger=ledger.model_copy(update={"first_round_paid": True}),
    )


def review_xp(
    answered: AnsweredItem,
    *,
    ledger: DayLedger,
    at: datetime,
    zone: tzinfo,
    rules: XpRules = DEFAULT_XP_RULES,
) -> Payout:
    """XP for reviewing a past miss: paid for answering it correctly, up to the daily limit.
    A review item is never fresh, so it moves nothing else."""
    ledger = open_day(ledger, at, zone)
    if not answered.correct or ledger.reviews >= rules.review_daily_limit:
        return Payout(xp=0, ledger=ledger)
    return Payout(
        xp=rules.review_xp, ledger=ledger.model_copy(update={"reviews": ledger.reviews + 1})
    )


def analysis_xp(
    *, ledger: DayLedger, at: datetime, zone: tzinfo, rules: XpRules = DEFAULT_XP_RULES
) -> Payout:
    """XP for analyzing a real message, up to the daily limit."""
    ledger = open_day(ledger, at, zone)
    if ledger.analyses >= rules.analysis_daily_limit:
        return Payout(xp=0, ledger=ledger)
    return Payout(
        xp=rules.analysis_xp, ledger=ledger.model_copy(update={"analyses": ledger.analyses + 1})
    )
