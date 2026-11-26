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
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from random import Random
from typing import Annotated, Any, Self

from pydantic import Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import (
    AnsweredItem,
    Count,
    PoolItem,
    Revisit,
    Seconds,
    omit_unset,
)
from phishai.domain.progression.standing import NewItems, RevisitItems, balanced_capacity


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


def compose_by_class(
    fresh: NewItems,
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """The composition before 1.9.0, by class alone: the split, then each class's items by
    weak category and tier from whatever channels hold them. Never served: an item's
    channel could then give its kind away (a channel whose genuine items the learner had
    used up served phishing only). Kept so the reach simulation can replay the rules as
    they were (scripts/simulate_module_reach.py, the "before" rows) and its tests pin
    what was compared."""
    # Drawn first, so the split never depends on the pool.
    legitimate = rng.randint(rules.min_per_class, rules.size - rules.min_per_class)
    wanted = {Verdict.LEGITIMATE: legitimate, Verdict.PHISHING: rules.size - legitimate}
    shuffled = list(fresh)
    rng.shuffle(shuffled)
    eligible = {verdict: [i for i in shuffled if i.answer is verdict] for verdict in Verdict}
    templates = {verdict: {i.template_id for i in eligible[verdict]} for verdict in Verdict}
    shared = templates[Verdict.PHISHING] & templates[Verdict.LEGITIMATE]
    own = {verdict: len(templates[verdict] - shared) for verdict in Verdict}
    take = _split(wanted, own, len(shared), rules)

    # The first class leaves the second the shared templates it needs.
    first, second = Verdict
    needs = max(0, take[second] - own[second])
    taken: set[str] = set()
    items: list[PoolItem] = []
    for verdict, spare in ((first, len(shared) - needs), (second, len(shared))):
        items += _choose(
            eligible[verdict],
            take[verdict],
            weak=weak_categories,
            tiers=tiers,
            focus=math.ceil(take[verdict] * rules.weak_focus_share),
            taken=taken,
            shared=shared,
            spare=spare,
        )
    rng.shuffle(items)
    shortfalls = tuple(
        Shortfall(verdict=verdict, wanted=wanted[verdict], available=len(templates[verdict]))
        for verdict in Verdict
        if len(templates[verdict]) < wanted[verdict]
    )
    return RoundPlan(items=tuple(items), shortfalls=shortfalls)


def places_offered(low: int, rules: RoundRules = DEFAULT_ROUND_RULES) -> int:
    """How many of a round's places a module may hold when the scarcer of its two kinds has
    `low` templates (standing.balanced_capacity), so that whatever kinds the drawn split
    gives those places, each can be filled: `low`, or the whole round once `low` reaches
    the most a round holds of one kind (5 of 8)."""
    return rules.size if low >= rules.size - rules.min_per_class else low


def round_places(
    capacity: Mapping[ScenarioType, int], rules: RoundRules = DEFAULT_ROUND_RULES
) -> int:
    """The places of a round the modules together offer (places_offered)."""
    return sum(places_offered(c, rules) for c in capacity.values())


def _module_places(
    capacity: Mapping[ScenarioType, int], rng: Random, rules: RoundRules
) -> list[ScenarioType]:
    """The module of each of a round's places, drawn before any kind: in proportion to what
    each module offers (places_offered), never more places in a module than that."""
    places = [m for m in ScenarioType for _ in range(places_offered(capacity[m], rules))]
    rng.shuffle(places)
    return places[: rules.size]


def _compose_balanced(
    candidates: Sequence[PoolItem],
    capacity: Mapping[ScenarioType, int],
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules,
) -> tuple[dict[Verdict, int], list[PoolItem] | None]:
    """The one composition every round is made by (docs/progression.md, Rounds): the split
    of 3 to 5 genuine items drawn first; each place given a module before any kind
    (_module_places); the drawn kinds shuffled over the places; then, within each module
    and kind, items chosen as always (weak categories, the preferred tier), at most one of
    a template, a template that both kinds of a module hold left to the kind that needs
    it. So an item's channel never shifts the odds of its kind from the split's, whatever
    the learner has left, and a channel that offers one kind only holds no place. Returns
    the split wanted and the items, or None when the modules together offer fewer than
    `size` places."""
    legitimate = rng.randint(rules.min_per_class, rules.size - rules.min_per_class)
    wanted = {Verdict.LEGITIMATE: legitimate, Verdict.PHISHING: rules.size - legitimate}
    if round_places(capacity, rules) < rules.size:
        return wanted, None
    shuffled = list(candidates)
    rng.shuffle(shuffled)
    places = _module_places(capacity, rng, rules)
    kinds = [v for v in Verdict for _ in range(wanted[v])]
    rng.shuffle(kinds)
    cells = Counter(zip(places, kinds, strict=True))
    taken: set[str] = set()
    items: list[PoolItem] = []
    for module in ScenarioType:
        of = {v: [i for i in shuffled if i.channel is module and i.answer is v] for v in Verdict}
        templates = {v: {i.template_id for i in of[v]} for v in Verdict}
        shared = templates[Verdict.PHISHING] & templates[Verdict.LEGITIMATE]
        first, second = Verdict
        needs = max(0, cells[module, second] - len(templates[second] - shared))
        for verdict, spare in ((first, len(shared) - needs), (second, len(shared))):
            count = cells[module, verdict]
            items += _choose(
                of[verdict],
                count,
                weak=weak_categories,
                tiers=tiers,
                focus=math.ceil(count * rules.weak_focus_share),
                taken=taken,
                shared=shared,
                spare=spare,
            )
    rng.shuffle(items)
    return wanted, items


def compose_round(
    fresh: NewItems,
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """A round from `fresh`, the items this learner may be served as new
    (phishai.domain.progression.standing.new_to_learner, read with the items held for
    fix-it checks counted as seen, phishai.domain.progression.fixits.holds, since a round
    never serves those), made by the one balanced composition (_compose_balanced):
    `size` items, 3 to 5 genuine, each item's channel drawn before its kind, so no channel
    the learner has used up one kind of can give the other away. `weak_categories` is
    weakest first; `tiers` is the preferred tier per channel
    (phishai.domain.progression.skill.preferred_tiers). An empty plan, with its
    shortfalls, when the channels together offer fewer than `size` places of both kinds
    (can_compose): the caller generates what is short (pool.fill_target), never serves
    a smaller or one-sided round."""
    capacity = balanced_capacity(fresh)
    wanted, items = _compose_balanced(
        fresh,
        capacity,
        weak_categories=weak_categories,
        tiers=tiers,
        rng=rng,
        rules=rules,
    )
    if items is None:
        return RoundPlan(items=(), shortfalls=_shortfalls(wanted, capacity, rules))
    return RoundPlan(items=tuple(items))


def _shortfalls(
    wanted: Mapping[Verdict, int], capacity: Mapping[ScenarioType, int], rules: RoundRules
) -> tuple[Shortfall, ...]:
    offered = round_places(capacity, rules)
    return tuple(Shortfall(verdict=v, wanted=wanted[v], available=offered) for v in Verdict)


def compose_revisits(
    revisits: RevisitItems,
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """A round of spaced revisits only, from `revisits`
    (phishai.domain.progression.standing.revisits_for_learner, less the premises held for
    fix-it checks), for a learner for whom no round of new items can be made, now or by a
    fill (pool.practice_supply), made by the same balanced composition as any round
    (_compose_balanced). Every item of it is a revisit, so recognising a story tells
    nothing about it that it does not tell about the round's other seven, and as for new
    items an item's module never shifts the odds of its kind from the drawn split's,
    whatever is due there (docs/progression.md, Can a revisit give the answer away?). An
    empty plan, with its shortfalls, when the revisits cannot fill a round
    (can_compose_revisits)."""
    capacity = balanced_capacity(c.item for c in revisits)
    wanted, items = _compose_balanced(
        [c.item for c in revisits],
        capacity,
        weak_categories=weak_categories,
        tiers=tiers,
        rng=rng,
        rules=rules,
    )
    if items is None:
        return RoundPlan(items=(), shortfalls=_shortfalls(wanted, capacity, rules))
    marks = {c.item.id: c.revisit for c in revisits}
    return RoundPlan(items=tuple(items), revisits={i.id: marks[i.id] for i in items})


def can_compose(fresh: Iterable[PoolItem], rules: RoundRules = DEFAULT_ROUND_RULES) -> bool:
    """Whether compose_round makes a round from these new items: the channels together
    offer `size` places that either kind can fill (round_places)."""
    return round_places(balanced_capacity(fresh), rules) >= rules.size


def can_compose_revisits(revisits: RevisitItems, rules: RoundRules = DEFAULT_ROUND_RULES) -> bool:
    """Whether compose_revisits makes a round from these revisits (as can_compose)."""
    return can_compose((c.item for c in revisits), rules)


# Playing


class ServedItem(DomainModel):
    item: PoolItem
    fresh: bool  # never served to this learner before, by scenario or by template
    # Set for a spaced revisit (standing.revisits_for_learner): its premise was met before,
    # so it is not fresh, but its first answer counts as a new item's does. Stored only when
    # set (omit_unset), as before 1.9.0.
    revisit: Revisit | None = None

    @model_serializer(mode="wrap")
    def _stored_as_before_when_unset(self, handler: SerializerFunctionWrapHandler) -> Any:
        return omit_unset(handler(self), self, "revisit")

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
