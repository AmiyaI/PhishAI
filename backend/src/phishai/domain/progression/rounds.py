"""Composing a practice round from the shared pool.

A round has `size` items (8). The number of legitimate ones is drawn uniformly from
min_per_class to size - min_per_class (3 to 5 of 8): half on average, as the XP rules
assume, but never a fixed split a learner could count on to work out the last answers.
Within each class:
- about half the slots (weak_focus_share, rounded up) go to items carrying the learner's
  weakest red flag categories, taking the categories in turn from the weakest, so a round
  practices what the learner misses without becoming a round about one thing;
- every item is at the tier the skill estimate chooses for its channel, or as near to it
  as the pool allows (for the weak category slots: as near as the pool has items with
  that category, so targeting a weakness can take an item a tier away);
- recently seen items are never used and no item appears twice.
The items are then shuffled.

When the pool is short the round has fewer items, never a crash and never a repeat: a class
with too few items is filled with what there is, the other class may take up the slack up
to size - min_per_class, and each class that fell short is reported. Everything random
comes from the injected generator, so the same pool (in the same order), inputs and seed
give the same round.
"""

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from random import Random

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.skill import (
    DEFAULT_SKILL_RULES,
    SkillEstimate,
    SkillRules,
    choose_tier,
)


@dataclass(frozen=True, slots=True)
class RoundRules:
    size: int = 8  # about three minutes, a short session with a clean end
    min_per_class: int = 3
    weak_focus_share: Fraction = Fraction(1, 2)

    def __post_init__(self) -> None:
        if self.min_per_class < 1 or self.size < 2 * self.min_per_class:
            raise ValueError("a round holds at least min_per_class of each class")
        if not 0 <= self.weak_focus_share <= 1:
            raise ValueError("the weak category share is between 0 and 1")


DEFAULT_ROUND_RULES = RoundRules()


class Shortfall(DomainModel):
    verdict: Verdict
    wanted: int
    available: int  # unseen items of this class in the pool


class RoundPlan(DomainModel):
    items: tuple[PoolItem, ...]
    shortfalls: tuple[Shortfall, ...] = ()


def _other(verdict: Verdict) -> Verdict:
    return Verdict.LEGITIMATE if verdict is Verdict.PHISHING else Verdict.PHISHING


def _choose(
    candidates: Sequence[PoolItem],
    count: int,
    *,
    weak: Sequence[IndicatorCategory],
    preferred: Mapping[ScenarioType, int],
    focus: int,
    rng: Random,
) -> list[PoolItem]:
    order = list(candidates)
    rng.shuffle(order)
    # Stable: among items equally near the preferred tier the shuffled order decides.
    order.sort(key=lambda item: abs(item.tier - preferred[item.channel]))
    chosen: list[PoolItem] = []
    used: set[str] = set()
    targeted = min(focus, count)
    active = list(dict.fromkeys(weak))
    while active and len(chosen) < targeted:
        for category in list(active):
            if len(chosen) >= targeted:
                break
            pick = next((i for i in order if i.id not in used and category in i.categories), None)
            if pick is None:
                active.remove(category)
                continue
            chosen.append(pick)
            used.add(pick.id)
    for item in order:
        if len(chosen) >= count:
            break
        if item.id not in used:
            chosen.append(item)
            used.add(item.id)
    return chosen


def compose_round(
    pool: Sequence[PoolItem],
    *,
    weak_categories: Sequence[IndicatorCategory],
    skill: SkillEstimate,
    recent_ids: Collection[str],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
    skill_rules: SkillRules = DEFAULT_SKILL_RULES,
) -> RoundPlan:
    """Choose a round. `weak_categories` is weakest first; `recent_ids` are never used."""
    eligible: dict[Verdict, list[PoolItem]] = {verdict: [] for verdict in Verdict}
    seen: set[str] = set()
    for item in pool:
        if item.id not in recent_ids and item.id not in seen:
            seen.add(item.id)
            eligible[item.answer].append(item)

    legitimate = rng.randint(rules.min_per_class, rules.size - rules.min_per_class)
    wanted = {Verdict.LEGITIMATE: legitimate, Verdict.PHISHING: rules.size - legitimate}
    available = {verdict: len(items) for verdict, items in eligible.items()}
    filled = {verdict: min(wanted[verdict], available[verdict]) for verdict in Verdict}
    take = dict(filled)
    most = rules.size - rules.min_per_class
    for verdict in Verdict:
        other = _other(verdict)
        missing = wanted[verdict] - filled[verdict]
        if missing > 0:
            take[other] = min(available[other], most, filled[other] + missing)

    preferred = {channel: choose_tier(skill, channel, skill_rules) for channel in ScenarioType}
    items: list[PoolItem] = []
    for verdict in Verdict:
        items += _choose(
            eligible[verdict],
            take[verdict],
            weak=weak_categories,
            preferred=preferred,
            focus=math.ceil(take[verdict] * rules.weak_focus_share),
            rng=rng,
        )
    rng.shuffle(items)
    shortfalls = tuple(
        Shortfall(verdict=verdict, wanted=wanted[verdict], available=available[verdict])
        for verdict in Verdict
        if available[verdict] < wanted[verdict]
    )
    return RoundPlan(items=tuple(items), shortfalls=shortfalls)
