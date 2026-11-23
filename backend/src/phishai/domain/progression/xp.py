"""XP: how many points one answer, one round, one review and one analysis earn.

XP rewards correct calls, never the number of "phishing" verdicts or speed, and is never
taken away. Every number lives in XpRules with the reason for it. The caller supplies what
the rules need to know about the day (XP and capped activities already earned on the
learner's local day, phishai.domain.progression.streak.local_day) and whether the learner
was already rewarded for the scenario or its template, so each function is a pure
calculation that gives the same answer however often it is called.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType
from typing import Annotated

from pydantic import Field

from phishai.domain.models import DomainModel, Verdict
from phishai.domain.progression.items import TIERS, AnsweredItem

NonNegative = Annotated[int, Field(ge=0)]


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
    # Item and round XP past this much in one local day pays a quarter (rounded down). One
    # typical round earns about 80 XP, so the cap only bites after about two rounds a day:
    # it keeps a binge from outpacing steady daily practice, which is what retention
    # evidence favours, without ever stopping someone who wants to keep playing.
    daily_soft_cap: int = 150
    over_cap_rate: Fraction = Fraction(1, 4)
    # Answers faster than reading allows earn nothing. The time required is the content
    # length at 100 characters a second (about 1,000 words a minute, four times the
    # average adult silent reading speed of about 240 and beyond skimming, so no one who
    # read the item is caught), never under 2 seconds (seeing the item and pressing a
    # button) and never over 8 (an expert can spot a lookalike sender without reading a
    # long body). Measured by the server, from serving the item to receiving the answer.
    reading_chars_per_second: int = 100
    answer_time_floor_seconds: float = 2.0
    answer_time_ceiling_seconds: float = 8.0
    # Finishing a round with balanced accuracy, and the first finished round of the day.
    round_completion_bonus: int = 10
    first_round_bonus: int = 10
    # Balanced accuracy is judged per class; with fewer items than this in either class a
    # round cannot show it (one lucky guess would decide it), so no completion bonus.
    min_class_items_for_bonus: int = 2
    # Answering a past miss correctly on review, and analysing a real message, each with a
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
        if not 0 < self.answer_time_floor_seconds <= self.answer_time_ceiling_seconds:
            raise ValueError("the answer time floor is positive and at most the ceiling")
        whole_numbers = (
            self.correct_call,
            self.daily_soft_cap,
            self.reading_chars_per_second,
            self.round_completion_bonus,
            self.first_round_bonus,
            self.min_class_items_for_bonus,
            self.review_xp,
            self.review_daily_limit,
            self.analysis_xp,
            self.analysis_daily_limit,
        )
        if min(whole_numbers) < 1:
            raise ValueError("XP amounts, limits and the reading speed are at least 1")


DEFAULT_XP_RULES = XpRules()


class ItemOutcome(StrEnum):
    AWARDED = "awarded"
    REDUCED = "reduced"  # some or all of it past the daily soft cap
    WRONG = "wrong"
    ALREADY_REWARDED = "already_rewarded"  # this scenario or its template paid out before
    TOO_FAST = "too_fast"


class ItemXp(DomainModel):
    xp: NonNegative
    outcome: ItemOutcome
    too_fast: bool


def required_answer_seconds(content_chars: int, rules: XpRules = DEFAULT_XP_RULES) -> float:
    """The shortest answer time that can earn XP for content of this many characters."""
    if content_chars < 0:
        raise ValueError("content length cannot be negative")
    reading = content_chars / rules.reading_chars_per_second
    return min(rules.answer_time_ceiling_seconds, max(rules.answer_time_floor_seconds, reading))


def _check_day_total(xp_earned_today: int) -> None:
    if xp_earned_today < 0:
        raise ValueError("XP earned today cannot be negative")


def _capped(xp: int, xp_earned_today: int, rules: XpRules) -> int:
    """XP up to the daily soft cap at full rate and the rest at the reduced rate."""
    full = min(xp, max(0, rules.daily_soft_cap - xp_earned_today))
    return full + math.floor((xp - full) * rules.over_cap_rate)


def item_xp(
    *,
    answer: Verdict,
    verdict: Verdict,
    tier: int,
    already_rewarded: bool,
    seconds_taken: float,
    content_chars: int,
    xp_earned_today: int,
    rules: XpRules = DEFAULT_XP_RULES,
) -> ItemXp:
    """XP for one answered item. `xp_earned_today` counts every XP source on that day."""
    if tier not in rules.tier_multipliers:
        raise ValueError("unknown tier")
    if seconds_taken < 0:
        raise ValueError("answer time cannot be negative")
    _check_day_total(xp_earned_today)
    too_fast = seconds_taken < required_answer_seconds(content_chars, rules)
    if verdict is not answer:
        return ItemXp(xp=0, outcome=ItemOutcome.WRONG, too_fast=too_fast)
    if already_rewarded:
        return ItemXp(xp=0, outcome=ItemOutcome.ALREADY_REWARDED, too_fast=too_fast)
    if too_fast:
        return ItemXp(xp=0, outcome=ItemOutcome.TOO_FAST, too_fast=True)
    base = math.floor(rules.correct_call * rules.tier_multipliers[tier])
    xp = _capped(base, xp_earned_today, rules)
    outcome = ItemOutcome.AWARDED if xp == base else ItemOutcome.REDUCED
    return ItemXp(xp=xp, outcome=outcome, too_fast=False)


class BalanceOutcome(StrEnum):
    BALANCED = "balanced"  # more than half right in both classes
    UNBALANCED = "unbalanced"  # half or fewer right in at least one class
    TOO_FEW_OF_A_CLASS = "too_few_of_a_class"  # cannot be judged; see XpRules


class RoundXp(DomainModel):
    completion: NonNegative
    first_of_day: NonNegative
    balance: BalanceOutcome

    @property
    def total(self) -> int:
        return self.completion + self.first_of_day


def round_balance(
    items: Sequence[AnsweredItem], rules: XpRules = DEFAULT_XP_RULES
) -> BalanceOutcome:
    """Whether a round shows balanced accuracy: in each class (phishing, legitimate) more
    than half the items credited (correct and not too fast).

    Always answering one verdict gets one class entirely right and the other entirely
    wrong, and random answers rarely clear both bars, so neither strategy is balanced.
    """
    for verdict in Verdict:
        of_class = [a for a in items if a.item.answer is verdict]
        if len(of_class) < rules.min_class_items_for_bonus:
            return BalanceOutcome.TOO_FEW_OF_A_CLASS
    for verdict in Verdict:
        of_class = [a for a in items if a.item.answer is verdict]
        if 2 * sum(a.credited for a in of_class) <= len(of_class):
            return BalanceOutcome.UNBALANCED
    return BalanceOutcome.BALANCED


def round_xp(
    items: Sequence[AnsweredItem],
    *,
    first_round_today: bool,
    xp_earned_today: int,
    rules: XpRules = DEFAULT_XP_RULES,
) -> RoundXp:
    """Bonuses for a finished round, on top of its items' XP.

    The completion bonus needs balanced accuracy and counts toward the daily soft cap like
    item XP (`xp_earned_today` includes this round's items). The first round of the day
    pays whatever the accuracy, because it rewards showing up, as the streak does; it can
    only happen once a day, so it needs no cap.
    """
    _check_day_total(xp_earned_today)
    balance = round_balance(items, rules)
    completion = 0
    if balance is BalanceOutcome.BALANCED:
        completion = _capped(rules.round_completion_bonus, xp_earned_today, rules)
    first = rules.first_round_bonus if first_round_today else 0
    return RoundXp(completion=completion, first_of_day=first, balance=balance)


def _within_daily_limit(rewarded_today: int, limit: int) -> bool:
    if rewarded_today < 0:
        raise ValueError("a daily count cannot be negative")
    return rewarded_today < limit


def review_xp(
    answered: AnsweredItem, *, reviews_rewarded_today: int, rules: XpRules = DEFAULT_XP_RULES
) -> int:
    """XP for reviewing a past miss: paid only for answering it correctly this time, at a
    plausible speed, so the reward follows a skill and not a click."""
    if not _within_daily_limit(reviews_rewarded_today, rules.review_daily_limit):
        return 0
    return rules.review_xp if answered.credited else 0


def analysis_xp(*, analyses_rewarded_today: int, rules: XpRules = DEFAULT_XP_RULES) -> int:
    """XP for analysing a real message: the reporting habit the evidence supports."""
    if not _within_daily_limit(analyses_rewarded_today, rules.analysis_daily_limit):
        return 0
    return rules.analysis_xp
