"""Rounds: composing one from the shared pool, and the round as played and closed.

Composition. No metadata a learner can see before answering tells an item's answer
(docs/progression.md, Rounds; a revisit's story, if recognised, does: Can a revisit give
the answer away?): not its channel, its company, its place in the round, how
many items the round holds, nor the grades of the items already answered. An item's
difficulty is not seen before its answer (the API tells it with the answer, contract
1.9.0), so it can follow the learner without telling anything. A round is made in this
order:
1. The places. A round has `size` places (8), or fewer when the learner's new items offer
   fewer (standing.Supply.capacity), and none when they offer fewer than `min_size` (6),
   which is not a round that counts (below), so the caller should generate items rather
   than serve it.
2. Each place's channel, from the channels that hold both kinds for this learner, never
   more places in a channel than it holds items of either kind (standing.Supply.both), so
   every place can be filled whatever its kind turns out to be; each place goes to a
   channel in proportion to the places it can still take. A channel that holds one kind
   gets no place.
3. Each place's kind: one bit of a single uniform draw (kinds_drawn), a fair coin of its
   own, drawn after the channels and independent of them and of every other place. So the
   number of genuine items is anything from 0 to 8 (binomial, half on average), and no
   bound a learner could count on lets the grades so far tell the rest.
4. Each place's item: a new item of its channel and kind, at most one item of a template,
   at the tier the skill estimate prefers for the channel or as near as the pool has.
   Before any kind is drawn, each channel's places get a slot each (the order they were
   given the channel) and each slot an item of each kind (_slots): the nearest the
   preferred tier, the first half of the channel's slots (weak_focus_share, rounded up)
   the nearest carrying the learner's weakest red flag categories, in turn from the
   weakest, when there is one. A place takes its slot's item of the kind its coin drew.
   So the item a place holds, and all its answer then tells (its difficulty, its red
   flags), depends on its channel, its slot and its own kind alone, never on the kinds of
   the other places: picking each kind's nearest items for however many places drew it
   would let an answered item's tier or red flags tell how many of its kind the round
   holds. The company is never looked at: it was drawn when the item was generated, from
   the same weights for both kinds.
5. The items are shuffled.
Only practice items the learner has never been served, by scenario or by template, are
used (standing.new_to_learner), except in a round of revisits. Everything random comes
from the injected generator, so the same pool, inputs and seed give the same plan.

Playing. A Round is the declared list of served items, each marked fresh or not, with the
time it opened and the time it expires. Closing it (`close_round`) records every declared
item as answered or not. A closed round is finished when every item was answered before it
expired. Starting a new round while one is open closes the open one first
(`start_round`), so a learner cannot keep several rounds open and answer only the easy
items: unanswered items in a closed round count as misses for the skill estimate.

What a closed round is (RoundStatus). Its answers earn as they are recorded whatever the
status; the rest needs a real round:
- COUNTS, a real round: finished, with at least min_size fresh items. Earns the round
  bonuses, a streak day and the round achievements. How many of each kind it held never
  matters: the kinds are coins, and a real round is about showing up.
- TOO_FEW_FRESH: finished, but fewer than min_size of its items are fresh. Nothing more:
  replaying items already seen is not showing up for a round.
- TOO_SMALL: fewer than min_size items (a fix-it check has two). Nothing more.
- ABANDONED: not finished (nothing answered is the extreme case). Nothing more.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from random import Random
from typing import Annotated, Self

from pydantic import Field, model_validator

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import (
    AnsweredItem,
    Count,
    PoolItem,
    Revisit,
    Seconds,
    when_unset,
)
from phishai.domain.progression.standing import (
    NewItems,
    RevisitItems,
    Supply,
    one_per_template,
    supply_of,
)
from phishai.domain.stored import StoredModel


@dataclass(frozen=True, slots=True)
class RoundRules:
    size: int = 8  # about three minutes, a short session with a clean end
    # The fewest new items a round that counts serves, and the fewest places a plan has.
    # A learner short of a full round still gets one this size, as before kinds were
    # drawn per place (3 of each class, 6 in all).
    min_size: int = 6
    weak_focus_share: Fraction = Fraction(1, 2)
    # Long enough for anyone who steps away mid round; past it the round is abandoned.
    time_limit: timedelta = timedelta(minutes=30)

    def __post_init__(self) -> None:
        if not 1 <= self.min_size <= self.size:
            raise ValueError("a round's min_size is from 1 to its size")
        if not 0 <= self.weak_focus_share <= 1:
            raise ValueError("the weak category share is between 0 and 1")
        if self.time_limit <= timedelta(0):
            raise ValueError("a round's time limit is positive")

    @property
    def first_round_items(self) -> int:
        """The new items an empty pool needs before a first round: min_size places, each
        in a channel holding one item of each kind behind it (standing.Supply), whatever
        the channels: a place's kind is drawn after it, so either kind must be there."""
        return 2 * self.min_size


DEFAULT_ROUND_RULES = RoundRules()


# Composition


class RoundPlan(DomainModel):
    items: tuple[PoolItem, ...]
    # The items of `items` that are spaced revisits, by item id, with what makes each one
    # (a round of revisits: every item of it).
    revisits: Mapping[str, Revisit] = Field(default_factory=dict)


def kinds_drawn(rng: Random, places: int) -> list[Verdict]:
    """Each place's kind: one bit of a single draw uniform over the 2^places vectors, so
    the kinds are independent fair coins, whatever came before."""
    bits = rng.getrandbits(places) if places else 0
    return [Verdict.PHISHING if bits >> k & 1 else Verdict.LEGITIMATE for k in range(places)]


def _channels(supply: Supply, places: int, rng: Random) -> list[ScenarioType]:
    """Each place's channel, chosen before any kind: each place in proportion to the
    places a channel can still take (the smaller of its two counts less the places it
    has)."""
    room = {c: supply.both(c) for c in ScenarioType if supply.both(c)}
    chosen: list[ScenarioType] = []
    while len(chosen) < places:
        live = [c for c in room if room[c]]
        (channel,) = rng.choices(live, weights=[room[c] for c in live])
        room[channel] -= 1
        chosen.append(channel)
    return chosen


def _slots(
    order: Sequence[PoolItem],
    places: Mapping[ScenarioType, int],
    tiers: Mapping[ScenarioType, int],
    weak: Sequence[IndicatorCategory],
    share: Fraction,
) -> dict[tuple[ScenarioType, Verdict], list[PoolItem]]:
    """For each channel and kind, the item each of the channel's places takes if its coin
    draws that kind, slot by slot: the nearest the preferred tier (the shuffled order among
    equals); the first slots of each channel, `share` of them rounded up, the nearest
    carrying the weakest categories in turn, when there is one. Made before any kind is
    drawn, from the places each channel has, so a place's item depends on its own kind
    alone (the composer never gives a channel more places than it holds items of either
    kind, so every slot has one of each)."""
    left: dict[tuple[ScenarioType, Verdict], list[PoolItem]] = defaultdict(list)
    for item in sorted(order, key=lambda i: abs(i.tier - tiers[i.channel])):  # stable
        left[item.channel, item.answer].append(item)
    categories = list(dict.fromkeys(weak))
    turn = dict.fromkeys(Verdict, 0)
    slots: dict[tuple[ScenarioType, Verdict], list[PoolItem]] = {}
    for channel in ScenarioType:
        count = places.get(channel, 0)
        focused = math.ceil(count * share)
        for kind in Verdict:
            candidates = left[channel, kind]
            chosen = slots[channel, kind] = []
            for slot in range(count):
                pick = candidates[0]
                if slot < focused and categories:
                    for step in range(len(categories)):
                        category = categories[(turn[kind] + step) % len(categories)]
                        carrying = next((i for i in candidates if category in i.categories), None)
                        if carrying is not None:
                            pick = carrying
                            turn[kind] = (turn[kind] + step + 1) % len(categories)
                            break
                candidates.remove(pick)
                chosen.append(pick)
    return slots


def compose_round(
    fresh: NewItems,
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """Choose a round from `fresh`, the items this learner may be served as new
    (phishai.domain.progression.standing.new_to_learner, read with the items held for
    fix-it checks counted as seen, phishai.domain.progression.fixits.holds, since a round
    never serves those). `weak_categories` is weakest first; `tiers` is the preferred tier
    per channel (phishai.domain.progression.skill.preferred_tiers). An empty plan when the
    new items offer fewer than min_size places."""
    return RoundPlan(
        items=_compose(
            one_per_template(fresh),
            weak_categories=weak_categories,
            tiers=tiers,
            rng=rng,
            rules=rules,
        )
    )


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
    fill (pool.next_round). Composed exactly as any round is (_compose: each place's channel
    first, then its kind by a coin of its own, then the item), so no metadata of a returning
    item (its channel, how many of its kind are due there, where it stands in the round)
    says its kind any more than for a new one's, and every item of the round is a revisit, so
    familiarity separates no item of the round from another (docs/progression.md, Can a
    revisit give the answer away?: the metadata guarantee; a learner who remembers a story's
    verdict still knows its answer). An empty plan when the revisits offer fewer than
    min_size places."""
    marks = {c.item.id: c.revisit for c in revisits}
    items = _compose(
        one_per_template([c.item for c in revisits]),
        weak_categories=weak_categories,
        tiers=tiers,
        rng=rng,
        rules=rules,
    )
    return RoundPlan(items=items, revisits={i.id: marks[i.id] for i in items})


def _compose(
    items: NewItems,
    *,
    weak_categories: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules,
) -> tuple[PoolItem, ...]:
    """The round's items from one item of each template (compose_round, compose_revisits):
    the one composition, so a rule about what a round shows changes in one place."""
    supply = supply_of(items)
    places = min(rules.size, supply.capacity)
    if places < rules.min_size:
        return ()
    order = list(items)
    rng.shuffle(order)  # among equals, the shuffled order decides
    channels = _channels(supply, places, rng)
    slots = _slots(order, Counter(channels), tiers, weak_categories, rules.weak_focus_share)
    kinds = kinds_drawn(rng, places)  # after the channels, and independent of them
    taken: Counter[ScenarioType] = Counter()
    chosen = []
    for channel, kind in zip(channels, kinds, strict=True):
        chosen.append(slots[channel, kind][taken[channel]])  # its slot, of its own kind
        taken[channel] += 1
    rng.shuffle(chosen)
    return tuple(chosen)


# Playing


class ServedItem(StoredModel):
    item: PoolItem
    fresh: bool  # never served to this learner before, by scenario or by template
    # Set for a spaced revisit: its premise was met before, when and how long ago. Stored
    # only when set. Never on a fresh item (its premise was not met), and no round marks
    # one before the release that serves revisits.
    revisit: Revisit | None = Field(default=None, exclude_if=when_unset)

    @model_validator(mode="after")
    def _revisit_not_fresh(self) -> Self:
        if self.revisit is not None and self.fresh:
            raise ValueError("a revisit's premise was met before, so it is never fresh")
        return self

    @property
    def counts_as_new(self) -> bool:
        """Its first answer is scored as a new item's: fresh, or a spaced revisit."""
        return self.fresh or self.revisit is not None


class Round(StoredModel):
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
        if len(self.answered) < rules.min_size:
            return RoundStatus.TOO_SMALL
        if len(self.fresh) < rules.min_size:
            return RoundStatus.TOO_FEW_FRESH
        return RoundStatus.COUNTS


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
# And for a round, only on at least 3 answers of each kind: a round's kinds are coins, so
# it can hold one genuine item, and one slip on it is not a lean.
ROUND_BIAS_MIN_PER_KIND = 3


class Calibration(StoredModel):
    """The answered items in signal detection terms, for the round summary. A rate is None
    when no item of its class was answered, and so is the bias, which also needs the
    caller's minimum of answers of each class."""

    hits: Count  # phishing answered phishing
    misses: Count  # phishing answered legitimate
    false_alarms: Count  # legitimate answered phishing
    correct_rejections: Count  # legitimate answered legitimate
    hit_rate: Annotated[float, Field(ge=0, le=1)] | None
    false_alarm_rate: Annotated[float, Field(ge=0, le=1)] | None
    bias: Bias | None


def calibration(answers: Sequence[AnsweredItem]) -> Calibration:
    """How a round's answers lean (a lean needs ROUND_BIAS_MIN_PER_KIND of each class)."""
    return calibration_of_calls(
        [(a.item.answer, a.verdict) for a in answers if a.verdict],
        min_per_kind=ROUND_BIAS_MIN_PER_KIND,
    )


def calibration_of_calls(
    calls: Sequence[tuple[Verdict, Verdict]], *, min_per_kind: int = 1
) -> Calibration:
    """The same summary from (true answer, verdict given) pairs, for callers that keep only
    those (a learner's recent answers, phishai.domain.progression.learner). A lean is named
    only on at least `min_per_kind` answers of each class."""
    phishing = [verdict for answer, verdict in calls if answer is Verdict.PHISHING]
    legitimate = [verdict for answer, verdict in calls if answer is Verdict.LEGITIMATE]
    hits = sum(verdict is Verdict.PHISHING for verdict in phishing)
    false_alarms = sum(verdict is Verdict.PHISHING for verdict in legitimate)
    bias = None
    if min(len(phishing), len(legitimate)) >= max(1, min_per_kind):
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
