"""Rounds: composing one from the shared pool, and the round as played and closed.

Composition. A round has `size` items (8). The number of legitimate ones is drawn uniformly
from min_per_class to size - min_per_class (3 to 5 of 8): half on average, but never a
fixed split a learner could count on to work out the last answers. Only practice items the
learner has never been served, by scenario or by template, are used, and at most one item
of a template. The class counts come first, from the templates each class has (one with
items in both classes serves either, never both), and a template's item is picked only
while filling a class, so adding an item to the pool never shrinks a round. Within each
class:
- about half the slots (weak_focus_share, rounded up) go to items carrying the learner's
  weakest red flag categories, taking the categories in turn from the weakest, so a round
  practices what the learner misses without becoming a round about one thing;
- every item is at the tier the skill estimate chooses for its channel, or as near to it
  as the pool allows (for the weak category slots: as near as the pool has items with
  that category, so targeting a weakness can take an item a tier away).
The items are then shuffled. When the pool is short the plan has fewer items, never a crash
and never a repeat, and reports each class that fell short; a round that ends up with
fewer than min_per_class of a class does not count (below), so the caller should generate
more items rather than serve it. Everything random comes from the injected generator, so
the same pool (in the same order), inputs and seed give the same plan.

Playing. A Round is the declared list of served items, each marked fresh or not, with the
time it opened and the time it expires. Closing it (`close_round`) records every declared
item as answered or not. A closed round is finished when every item was answered before it
expired. Starting a new round while one is open closes the open one first
(`start_round`), so a learner cannot keep several rounds open and answer only the easy
items: unanswered items in a closed round count as misses for the skill estimate.

What a closed round is (RoundStatus). Its answers earn as they are recorded whatever the
status; the rest needs a real round:
- COUNTS, a real round: finished, with at least min_per_class fresh items of each class.
  Earns the round bonuses, a streak day and the round achievements.
- TOO_FEW_FRESH: finished, but its fresh items alone have fewer than min_per_class of a
  class. Nothing more: replaying items already seen is not showing up for a round.
- TOO_SMALL: fewer than min_per_class items of a class. Nothing more.
- ABANDONED: not finished (nothing answered is the extreme case). Nothing more.
"""

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from random import Random
from typing import Annotated, Self

from pydantic import Field, model_validator

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import AnsweredItem, Count, PoolItem, Revisit, Seconds
from phishai.domain.progression.standing import NO_REVISITS, NewItems, RevisitItems


@dataclass(frozen=True, slots=True)
class RoundRules:
    size: int = 8  # about three minutes, a short session with a clean end
    min_per_class: int = 3  # in a plan, and among the items of a round that counts
    weak_focus_share: Fraction = Fraction(1, 2)
    # Long enough for anyone who steps away mid round; past it the round is abandoned.
    time_limit: timedelta = timedelta(minutes=30)

    def __post_init__(self) -> None:
        if self.min_per_class < 1 or self.size < 2 * self.min_per_class:
            raise ValueError("a round holds at least min_per_class of each class")
        if not 0 <= self.weak_focus_share <= 1:
            raise ValueError("the weak category share is between 0 and 1")
        if self.time_limit <= timedelta(0):
            raise ValueError("a round's time limit is positive")


DEFAULT_ROUND_RULES = RoundRules()


# Composition


class Shortfall(DomainModel):
    verdict: Verdict
    wanted: int
    available: int  # templates with fresh practice items of this class in the pool


class RoundPlan(DomainModel):
    items: tuple[PoolItem, ...]
    shortfalls: tuple[Shortfall, ...] = ()
    # The items of `items` that are spaced revisits, by item id, with what makes each one.
    revisits: Mapping[str, Revisit] = Field(default_factory=dict)


def _split(
    wanted: Mapping[Verdict, int], own: Mapping[Verdict, int], shared: int, rules: RoundRules
) -> dict[Verdict, int]:
    """How many items of each class to take: as many as the pool's templates allow (a
    template with items in both classes serves one of them), at most size - min_per_class
    of a class, and as near the wanted split as that leaves."""
    most = rules.size - rules.min_per_class
    phishing, legitimate = Verdict.PHISHING, Verdict.LEGITIMATE
    options = [
        {phishing: p, legitimate: q}
        for p in range(min(most, own[phishing] + shared) + 1)
        for q in range(min(most, own[legitimate] + shared) + 1)
        if p + q <= min(rules.size, own[phishing] + own[legitimate] + shared)
    ]
    return max(
        options,
        key=lambda take: (sum(take.values()), -sum(abs(take[v] - wanted[v]) for v in Verdict)),
    )


def _choose(
    candidates: Sequence[PoolItem],
    count: int,
    *,
    weak: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    focus: int,
    taken: set[str],
    shared: Collection[str],
    spare: int,
) -> list[PoolItem]:
    """`count` items of one class, one per template and none of a template in `taken`
    (which it extends), at most `spare` of them of a template in `shared`."""
    # Stable: among items equally near the preferred tier the shuffled order decides.
    order = sorted(candidates, key=lambda item: abs(item.tier - tiers[item.channel]))
    chosen: list[PoolItem] = []

    def fits(item: PoolItem) -> bool:
        if item.template_id in taken:
            return False
        return (
            item.template_id not in shared or sum(i.template_id in shared for i in chosen) < spare
        )

    def take(item: PoolItem) -> None:
        chosen.append(item)
        taken.add(item.template_id)

    targeted = min(focus, count)
    active = list(dict.fromkeys(weak))
    while active and len(chosen) < targeted:
        for category in list(active):
            if len(chosen) >= targeted:
                break
            pick = next((i for i in order if fits(i) and category in i.categories), None)
            if pick is None:
                active.remove(category)
            else:
                take(pick)
    for item in order:
        if len(chosen) >= count:
            break
        if fits(item):
            take(item)
    return chosen


def compose_round(
    fresh: NewItems,
    *,
    revisits: RevisitItems = NO_REVISITS,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """Choose a round from `fresh`, the items this learner may be served as new
    (phishai.domain.progression.standing.new_to_learner, read with the items held for
    fix-it checks counted as seen, phishai.domain.progression.fixits.holds, since a round
    never serves those), and `revisits`, the spaced revisits they may be served
    (standing.revisits_for_learner). `weak_categories` is weakest first; `tiers` is the
    preferred tier per channel (phishai.domain.progression.skill.preferred_tiers).

    Revisits only fill what new items cannot: the split is drawn first and taken as near
    as the new items and the revisits together allow (so a learner who has used up one
    class still meets 3 to 5 of each, never a split they could count on), and within each
    class every new item is taken before any revisit. At most one item of a template, so
    never two of one premise. Without revisits this is the composition it always was."""
    # Drawn first, so the split never depends on the pool.
    legitimate = rng.randint(rules.min_per_class, rules.size - rules.min_per_class)
    wanted = {Verdict.LEGITIMATE: legitimate, Verdict.PHISHING: rules.size - legitimate}
    shuffled = list(fresh)
    rng.shuffle(shuffled)
    eligible = {verdict: [i for i in shuffled if i.answer is verdict] for verdict in Verdict}
    templates = {verdict: {i.template_id for i in eligible[verdict]} for verdict in Verdict}
    shared = templates[Verdict.PHISHING] & templates[Verdict.LEGITIMATE]
    own = {verdict: len(templates[verdict] - shared) for verdict in Verdict}
    again: dict[Verdict, list[PoolItem]] = {verdict: [] for verdict in Verdict}
    marks: dict[str, Revisit] = {}
    if revisits:
        back = list(revisits)
        rng.shuffle(back)
        marks = {c.item.id: c.revisit for c in back}
        for verdict in Verdict:
            # A premise met is never new (new_to_learner), so no revisit shares a template
            # with a new item; one item per premise is kept (the first in shuffled order).
            seen: set[str] = set()
            for candidate in back:
                i = candidate.item
                if i.answer is verdict and i.template_id not in seen | templates[verdict]:
                    seen.add(i.template_id)
                    again[verdict].append(i)
    take = _split(wanted, {v: own[v] + len(again[v]) for v in Verdict}, len(shared), rules)

    # The first class leaves the second the shared templates it needs.
    first, second = Verdict
    needs = max(0, take[second] - own[second])
    taken: set[str] = set()
    items: list[PoolItem] = []
    for verdict, spare in ((first, len(shared) - needs), (second, len(shared))):
        chosen = _choose(
            eligible[verdict],
            take[verdict],
            weak=weak_categories,
            tiers=tiers,
            focus=math.ceil(take[verdict] * rules.weak_focus_share),
            taken=taken,
            shared=shared,
            spare=spare,
        )
        left = take[verdict] - len(chosen)
        if left > 0 and again[verdict]:
            chosen += _choose(
                again[verdict],
                left,
                weak=weak_categories,
                tiers=tiers,
                focus=math.ceil(left * rules.weak_focus_share),
                taken=taken,
                shared=(),
                spare=0,
            )
        items += chosen
    rng.shuffle(items)
    available = {v: len(templates[v]) + len(again[v]) for v in Verdict}
    shortfalls = tuple(
        Shortfall(verdict=verdict, wanted=wanted[verdict], available=available[verdict])
        for verdict in Verdict
        if available[verdict] < wanted[verdict]
    )
    return RoundPlan(
        items=tuple(items),
        shortfalls=shortfalls,
        revisits={i.id: marks[i.id] for i in items if i.id in marks},
    )


def can_compose(
    fresh: NewItems, revisits: RevisitItems = NO_REVISITS, rules: RoundRules = DEFAULT_ROUND_RULES
) -> bool:
    """Whether compose_round makes a round that counts from these: at least min_per_class
    templates of each class among the new items and the revisits together."""
    return all(
        len(
            {i.template_id for i in fresh if i.answer is verdict}
            | {c.item.template_id for c in revisits if c.item.answer is verdict}
        )
        >= rules.min_per_class
        for verdict in Verdict
    )


# Playing


class ServedItem(DomainModel):
    item: PoolItem
    fresh: bool  # never served to this learner before, by scenario or by template
    # Set for a spaced revisit (standing.revisits_for_learner): its premise was met before,
    # so it is not fresh, but its first answer counts as a new item's does. Absent from
    # every stored round before 1.8.0.
    revisit: Revisit | None = None

    @model_validator(mode="after")
    def _revisit_not_fresh(self) -> Self:
        if self.revisit is not None and self.fresh:
            raise ValueError("a revisit's premise was met before, so it is never fresh")
        return self

    @property
    def counts_as_new(self) -> bool:
        """Its first answer is scored as a new item's: fresh, or a spaced revisit."""
        return self.fresh or self.revisit is not None


class Round(DomainModel):
    """An open round: its declared items, in the order served."""

    id: Text
    items: Annotated[tuple[ServedItem, ...], Field(min_length=1)]
    opened_at: Instant
    expires_at: Instant

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len({served.item.id for served in self.items}) != len(self.items):
            raise ValueError("a round serves each item once")
        if len({served.item.template_id for served in self.items}) != len(self.items):
            raise ValueError("a round serves at most one item of a template")
        if self.expires_at <= self.opened_at:
            raise ValueError("a round expires after it opens")
        return self


class Answer(DomainModel):
    verdict: Verdict
    seconds_taken: Seconds  # measured by the server, from serving the item to the answer


class RoundStatus(StrEnum):
    COUNTS = "counts"
    TOO_FEW_FRESH = "too_few_fresh"
    TOO_SMALL = "too_small"
    ABANDONED = "abandoned"


class ClosedRound(DomainModel):
    id: Text
    answered: Annotated[tuple[AnsweredItem, ...], Field(min_length=1)]
    opened_at: Instant
    expires_at: Instant
    closed_at: Instant
    # A round with a correction phase closed with items still to answer right again
    # (phishai.domain.progression.learner): it is not finished.
    corrections_pending: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len({a.item.id for a in self.answered}) != len(self.answered):
            raise ValueError("a round serves each item once")
        if not self.opened_at < self.expires_at or self.closed_at < self.opened_at:
            raise ValueError("a round closes after it opens and expires after it opens")
        return self

    @property
    def finished(self) -> bool:
        """Every declared item answered (and every correction made) before it expired."""
        return (
            self.closed_at <= self.expires_at
            and all(a.answered for a in self.answered)
            and not self.corrections_pending
        )

    @property
    def fresh(self) -> tuple[AnsweredItem, ...]:
        return tuple(a for a in self.answered if a.fresh)

    def status(self, rules: RoundRules = DEFAULT_ROUND_RULES) -> RoundStatus:
        if not self.finished:
            return RoundStatus.ABANDONED
        if not _holds_both_classes(self.answered, rules):
            return RoundStatus.TOO_SMALL
        if not _holds_both_classes(self.fresh, rules):
            return RoundStatus.TOO_FEW_FRESH
        return RoundStatus.COUNTS


def _holds_both_classes(answers: Sequence[AnsweredItem], rules: RoundRules) -> bool:
    return all(
        sum(a.item.answer is verdict for a in answers) >= rules.min_per_class for verdict in Verdict
    )


def open_round(
    items: Sequence[ServedItem],
    *,
    round_id: str,
    opened_at: datetime,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> Round:
    opened = utc(opened_at)
    return Round(
        id=round_id, items=tuple(items), opened_at=opened, expires_at=opened + rules.time_limit
    )


def close_round(round_: Round, answers: Mapping[str, Answer], closed_at: datetime) -> ClosedRound:
    """The round with every declared item recorded; items without an answer stay unanswered."""
    ids = {served.item.id for served in round_.items}
    if not set(answers) <= ids:
        raise ValueError("answers name items that are not in the round")
    answered = []
    for served in round_.items:
        answer = answers.get(served.item.id)
        answered.append(
            AnsweredItem(
                item=served.item,
                fresh=served.fresh,
                verdict=answer.verdict if answer else None,
                seconds_taken=answer.seconds_taken if answer else None,
            )
        )
    return ClosedRound(
        id=round_.id,
        answered=tuple(answered),
        opened_at=round_.opened_at,
        expires_at=round_.expires_at,
        closed_at=closed_at,
    )


def is_expired(round_: Round, now: datetime) -> bool:
    return utc(now) > round_.expires_at


class RoundStart(DomainModel):
    closed: ClosedRound | None  # the round that was open, closed by this start
    round: Round


def start_round(
    open_round_: Round | None,
    open_answers: Mapping[str, Answer],
    items: Sequence[ServedItem],
    *,
    round_id: str,
    now: datetime,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundStart:
    """Open a new round, closing the learner's open one (if any) at `now` first. The caller
    records the closed round (skill, achievements, XP) before serving the new one."""
    closed = close_round(open_round_, open_answers, now) if open_round_ is not None else None
    return RoundStart(
        closed=closed, round=open_round(items, round_id=round_id, opened_at=now, rules=rules)
    )


# Feedback: how the learner's verdicts lean


class Bias(StrEnum):
    CAUTIOUS = "cautious"  # flags genuine messages more often than it misses phishing
    BALANCED = "balanced"
    TRUSTING = "trusting"  # misses phishing more often than it flags genuine messages


# A lean is named only when the false alarm rate and the miss rate differ by more than a
# third: one slip among 3 items of a class is not a habit, two among 4 or 5 are.
BIAS_MARGIN = Fraction(1, 3)


class Calibration(DomainModel):
    """The answered items in signal detection terms, for the round summary. A rate is None
    when no item of its class was answered, and then so is the bias."""

    hits: Count  # phishing answered phishing
    misses: Count  # phishing answered legitimate
    false_alarms: Count  # legitimate answered phishing
    correct_rejections: Count  # legitimate answered legitimate
    hit_rate: Annotated[float, Field(ge=0, le=1)] | None
    false_alarm_rate: Annotated[float, Field(ge=0, le=1)] | None
    bias: Bias | None


def calibration(answers: Sequence[AnsweredItem]) -> Calibration:
    """How these answers lean: a round's, or any recent answers the caller chooses."""
    return calibration_of_calls([(a.item.answer, a.verdict) for a in answers if a.verdict])


def calibration_of_calls(calls: Sequence[tuple[Verdict, Verdict]]) -> Calibration:
    """The same summary from (true answer, verdict given) pairs, for callers that keep only
    those (a learner's recent answers, phishai.domain.progression.learner)."""
    phishing = [verdict for answer, verdict in calls if answer is Verdict.PHISHING]
    legitimate = [verdict for answer, verdict in calls if answer is Verdict.LEGITIMATE]
    hits = sum(verdict is Verdict.PHISHING for verdict in phishing)
    false_alarms = sum(verdict is Verdict.PHISHING for verdict in legitimate)
    bias = None
    if phishing and legitimate:
        lean = Fraction(false_alarms, len(legitimate)) - Fraction(
            len(phishing) - hits, len(phishing)
        )
        bias = (
            Bias.CAUTIOUS
            if lean > BIAS_MARGIN
            else Bias.TRUSTING
            if lean < -BIAS_MARGIN
            else Bias.BALANCED
        )
    return Calibration(
        hits=hits,
        misses=len(phishing) - hits,
        false_alarms=false_alarms,
        correct_rejections=len(legitimate) - false_alarms,
        hit_rate=hits / len(phishing) if phishing else None,
        false_alarm_rate=false_alarms / len(legitimate) if legitimate else None,
        bias=bias,
    )
