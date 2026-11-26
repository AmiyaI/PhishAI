"""The shared scenario pool: what a pool item is made of, and what to generate next.

Scenarios are generated once and served to many learners (approved by the owner on
2026-11-23), so a round of 8 items costs no model call when the pool already holds 8 the
learner has never been served. The pool's target is the catalog: every template
published once (a learner meets a template once, so items are never used up). The
one-time seed publishes all of it; a scheduled filler, under its own daily cap within the
`pool` quota, then publishes templates added to the library later and otherwise idles
(stock_target). A learner who is ahead of the pool can still ask for one item at a time
(addPracticePoolItem, fill_target), counted against the same `pool` quota, never the
analyzer's `model` quota.

What is generated is decided here, in code, never by the client. For a learner:
- a class short of the 3 fresh templates a round needs to start comes first, then a class
  short of a full round's largest share (size - min_per_class, 5 of 8) at the tier the
  skill estimate prefers in each channel, so difficulty keeps adapting as the learner
  improves;
- of that class, a channel whose cell at the tier the skill estimate prefers still has a
  template nobody has generated and the learner has not met (falling back across
  channels, and for a class short of starting, which any tier helps, to the nearest tier
  with one left), the one with the fewest fresh templates at the learner's tier;
- for phishing, the learner's weakest red flag categories the channel can teach as the
  plan's targets, which the library's weighting favours.
The template is picked from the computed set of templates still available, so a refusal
always means none is left (no random draw decides exhaustion). When no new practice can
be made for a class the learner is short of, that is its own honest state
(OutOfPracticeError), not a retry.

A fill in progress is a Reservation: written before the model is paid, it counts toward
readiness and stock and makes its template unavailable, so concurrent fills neither pick
the same template nor overfill a nearly ready pool. It expires on its own if the fill
dies.

The response to a fill and the pool_exhausted problem carry only how many items are still
needed before a round can start, never per class, so a learner cannot learn the split of
their next round.

Templates. A template is one entry of the pretext library (phishai.domain.pretext_library):
its premise, sender and ask, in its channel. The entry fixes the answer, so two scenarios
of one entry are the same story whatever the company, names and numbers, and the answer to
one gives away the other; the company does not (it is drawn alike for both answers), and
neither does the family (every family the library shares between the answers is there so
the kind of story does not tell the answer). Two entries of one family with the same ask
are different stories: reading the ask out of a new premise is the skill being trained.
template_id and template_catalog are the only places that say what a template is and which
exist; entries belong to one answer, so a template never spans both classes.

Cells. A cell is a class, a channel and a tier. A template belongs to a cell when
make_plan can plan its entry, for some company, at a difficulty of that tier
(cell_templates, from phishai.domain.generation.plannable: the companies
organization_weights draws and the entries pretext_weights gives each, so what an entry
requires or forbids, the channel-plays rule and the never-calls lane hold), so a fill never
writes a premise at a difficulty its entry does not reach or about a company it does not
fit. Fills plan through make_plan restricted to the templates still left, so the library's
family and target weighting and the plan's validation (the planned ask flagged, one
corrective regeneration, the never-calls teaching point quoted, no calendar dates in a
pooled item) apply to pool items as to any other.

Withdrawn items. Template ids are stored (pool claims, learners' served sets), so an entry
retired, made an alias or narrowed after its item was published leaves that item in the
pool; item_state says which items the library no longer stands behind, and readiness, the
bound, the filler and rounds (servable) ignore them. A template whose every item is
withdrawn is filled again, for a company the facts admit, under the next claim generation
(claim_generation); a retired or alias entry never is. Content is judged too: a descriptor
records the content rules its stored scenario passed (phishai.domain.content_rules), and one
judged under other rules, or never, is unverified (not served, not replaced) until the
owner's free revalidation judges its stored scenario as a new one would be judged
(revalidated), which withdraws it when it fails.

Legitimate items carry no categories: the library says what makes a genuine message
genuine, not which warning signs it resembles, and inventing them would make the composer's
weak category focus and per category accuracy claim more than they do.
"""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from copy import copy
from datetime import date, datetime
from enum import StrEnum
from functools import cache
from itertools import product
from random import Random
from types import MappingProxyType
from typing import TYPE_CHECKING, NamedTuple, Self

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.errors import PhishAIError, ServiceBusyError
from phishai.domain.generation import (
    TARGET_COUNT,
    TYPE_INDICATORS,
    GenerationPlan,
    make_plan,
    organization_weights,
    plan_for,
    plannable,
)
from phishai.domain.models import (
    DomainModel,
    IndicatorCategory,
    Scenario,
    ScenarioType,
    Text,
    Verdict,
)
from phishai.domain.pretexts import PRETEXTS, Pretext, pretext_weights
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import ItemUse, PoolItem, Tier, tier_for_difficulty
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    RoundRules,
    can_compose,
    can_compose_revisits,
    round_places,
)
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NO_REVISITS,
    ItemState,
    RevisitItems,
    current_premise,
    item_state,
    new_to_learner,
    template_companies,
    template_id,
    withdrawn,
)

if TYPE_CHECKING:
    from phishai.domain.progression.views import PracticeView

# Difficulties (1 to 5) that fold into each tier (phishai.domain.progression.items).
TIER_DIFFICULTIES: Mapping[int, tuple[int, ...]] = {1: (1, 2), 2: (3,), 3: (4, 5)}
TIERS = tuple(TIER_DIFFICULTIES)


class _PracticeError(PhishAIError):
    """A refusal that the learner's practice state explains. The service attaches that
    state (getProgression's `practice`) before it reaches the API."""

    def __init__(self, message: str, practice: PracticeView | None = None) -> None:
        super().__init__(message)
        self.practice = practice

    def explained(self, practice: PracticeView) -> Self:
        """The same refusal, with the practice state that explains it."""
        explained = copy(self)
        explained.practice = practice
        return explained


class OutOfPracticeError(_PracticeError):
    """The learner has met every template that exists for a class they are short of, so no
    round that counts can be made for them until entries are added to the library.
    Nothing was counted."""

    def __init__(self, practice: PracticeView | None = None) -> None:
        super().__init__("no new practice can be made", practice)


class PoolExhaustedError(_PracticeError):
    """The pool cannot give this learner a round that counts yet; new items would let one
    start (how many: `practice.items_needed`)."""

    def __init__(self, practice: PracticeView | None = None) -> None:
        super().__init__("the pool holds too few fresh items for a round", practice)


class PoolAlreadySufficientError(PhishAIError):
    """The pool already holds a full round for this learner (or everything that could
    still be generated for them would add nothing); generating would waste quota."""


# A fill takes a model call of up to the function's 29 second timeout.
FILL_RETRY_AFTER_SECONDS = 15


class FillInProgressError(ServiceBusyError):
    """What this learner needs is being generated by another request right now; retry
    shortly (503 with Retry-After). Nothing was counted."""

    def __init__(self) -> None:
        super().__init__(FILL_RETRY_AFTER_SECONDS)


# Templates


def plan_template(plan: GenerationPlan) -> str:
    return template_id(plan.pretext)


@cache
def _window_ids(verdict: Verdict, channel: ScenarioType, difficulty: int) -> frozenset[str]:
    """Templates make_plan can plan at this difficulty, for some company (plannable)."""
    return frozenset(template_id(p) for p in plannable(channel, verdict, difficulty))


@cache
def cell_templates(verdict: Verdict, channel: ScenarioType, tier: Tier) -> frozenset[str]:
    """Every template a fill into this cell can write: those make_plan can plan, for some
    company, at a difficulty of the tier."""
    return frozenset().union(*(_window_ids(verdict, channel, d) for d in TIER_DIFFICULTIES[tier]))


@cache
def template_catalog(verdict: Verdict, channel: ScenarioType) -> Mapping[str, Pretext]:
    """Every template the generator can write for a class and channel, by id, in library
    order: the entries some cell reaches. Derived from the library and the companies, so
    adding entries extends practice with no count to update, and an entry that is retired,
    an alias, or about no company that plays the channel is not in it."""
    reached = frozenset().union(*(cell_templates(verdict, channel, t) for t in TIERS))
    return MappingProxyType(
        {
            template_id(p): p
            for p in PRETEXTS
            if p.scenario_type is channel and p.verdict is verdict and template_id(p) in reached
        }
    )


def pool_item(scenario: Scenario, template: str, use: ItemUse, generation: int = 0) -> PoolItem:
    """The descriptor of a scenario just generated, which build_scenario accepted under the
    content rules in force, as rounds and forms choose by it. `generation` is
    claim_generation of its template in the pool it was planned from."""
    categories = (
        tuple(c for c in IndicatorCategory if c in {f.category for f in scenario.red_flags})
        if scenario.answer is Verdict.PHISHING
        else ()
    )
    return PoolItem(
        id=scenario.id,
        template_id=template,
        channel=scenario.type,
        answer=scenario.answer,
        tier=tier_for_difficulty(scenario.difficulty),
        categories=categories,
        use=use,
        organization=scenario.organization.id if scenario.organization else None,
        generation=generation,
        checked=CONTENT_RULES,  # it passed build_scenario under these rules
        premise=current_premise(template),  # the entry it was planned from, as it is now
    )


def claim_generation(pool: Sequence[PoolItem], template: str) -> int:
    """The generation a new item of this template claims: how many items of it the pool
    already holds. Items are never removed, so the count only grows, and a template is
    filled again only when every item it has is withdrawn (unavailable_templates) or for a
    revisit variant (variants_left): two fills that plan the same template from one pool
    claim the same generation, so the store admits one of them (and reservations keep the
    other from paying)."""
    return sum(i.template_id == template for i in pool)


# Fills in progress


class FillTarget(DomainModel):
    """A cell of the pool: what one fill generates. `template_id` is set for a revisit
    variant (stock_target): another item of a template the pool holds, about a company
    none of its items is about (plan_variant)."""

    verdict: Verdict
    channel: ScenarioType
    tier: Tier
    template_id: Text | None = None


class Reservation(DomainModel):
    """A fill in progress: its template and cell, the token of the request that holds it,
    and when it lapses if that request dies before publishing."""

    template_id: Text
    verdict: Verdict
    channel: ScenarioType
    tier: Tier
    token: Text
    expires_at: Instant


def live_reservations(reserved: Sequence[Reservation], now: datetime) -> list[Reservation]:
    return [r for r in reserved if r.expires_at > utc(now)]


def unavailable_templates(pool: Sequence[PoolItem], reserved: Sequence[Reservation]) -> set[str]:
    """Templates a fill may not write: those the pool holds an item of that is live or
    unverified, and those a fill in progress is generating. A template whose every item
    is withdrawn is available again, so the replacement is planned for a company the
    current facts admit (make_plan restricted to it) and claims the next generation
    (claim_generation); a retired or alias entry is never in the catalog, so it is never
    replaced."""
    held = {i.template_id for i in pool if item_state(i) is not ItemState.WITHDRAWN}
    return held | {r.template_id for r in reserved}


def generatable(
    verdict: Verdict,
    channel: ScenarioType,
    unavailable: Collection[str],
    seen_templates: Collection[str] = (),
    tier: Tier | None = None,
) -> list[str]:
    """Templates of a class and channel (and of a tier's cell, when given) nobody has
    generated or is generating and the learner has never met, in library order."""
    cell = None if tier is None else cell_templates(verdict, channel, tier)
    return [
        t
        for t in template_catalog(verdict, channel)
        if t not in unavailable and t not in seen_templates and (cell is None or t in cell)
    ]


def _fill_tier(
    verdict: Verdict,
    channel: ScenarioType,
    preferred: Tier,
    unavailable: Collection[str],
    seen_templates: Collection[str],
    *,
    starting: bool,
) -> Tier | None:
    """The tier a fill for this learner writes in a channel: the preferred one when a
    template is left in its cell; when the class is short of starting a round, which any
    tier helps, the nearest tier with one left (the easier on a tie); otherwise None."""
    order = sorted(TIERS, key=lambda t: (abs(t - preferred), t)) if starting else [preferred]
    return next(
        (t for t in order if generatable(verdict, channel, unavailable, seen_templates, t)), None
    )


# Readiness for one learner


class _Fresh(NamedTuple):
    template: str
    verdict: Verdict
    channel: ScenarioType
    tier: int


def _fresh(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
) -> list[_Fresh]:
    """Templates the learner has never been served: practice items in the pool, and fills
    in progress (which become such items)."""
    items = [
        _Fresh(i.template_id, i.answer, i.channel, i.tier)
        for i in new_to_learner(pool, seen_ids, seen_templates)
    ]
    pending = [
        _Fresh(r.template_id, r.verdict, r.channel, r.tier)
        for r in reserved
        if r.template_id not in seen_templates
    ]
    return items + pending


class _Deficits(NamedTuple):
    start: dict[Verdict, int]  # short of the fewest a round of that class needs
    full: dict[Verdict, int]  # short of a full round's largest share at the preferred tier


def _deficits(
    fresh: Sequence[_Fresh], tiers: Mapping[ScenarioType, int], rules: RoundRules
) -> _Deficits:
    full_share = rules.size - rules.min_per_class
    at_tier = {
        v: {f.template for f in fresh if f.verdict is v and f.tier == tiers[f.channel]}
        for v in Verdict
    }
    return _Deficits(
        start=_start_deficits(fresh, rules),
        full={v: max(0, full_share - len(at_tier[v])) for v in Verdict},
    )


def _start_deficits(fresh: Sequence[_Fresh], rules: RoundRules) -> dict[Verdict, int]:
    any_tier = {v: {f.template for f in fresh if f.verdict is v} for v in Verdict}
    return {v: max(0, rules.min_per_class - len(any_tier[v])) for v in Verdict}


type _Cells = Counter[tuple[ScenarioType, Verdict]]


def _cells(fresh: Sequence[_Fresh]) -> _Cells:
    """Templates new to the learner per channel and kind."""
    return Counter((c, v) for _, v, c in {(f.template, f.verdict, f.channel) for f in fresh})


def _places(cells: _Cells, rules: RoundRules) -> int:
    """The places of a round these templates offer whatever kinds the split gives them, as
    rounds are composed (rounds.round_places over standing.balanced_capacity)."""
    return round_places({c: min(cells[c, v] for v in Verdict) for c in ScenarioType}, rules)


def _cheapest(
    cells: _Cells, rules: RoundRules, limit: _Cells | None = None
) -> tuple[int, dict[ScenarioType, int]] | None:
    """The fewest new items that would let these templates make a round, and the templates
    of each kind each channel would then hold: each channel raised to some level of both
    kinds (a place for each, or the whole round from 5 of each), the cheapest set of levels
    whose places reach `size`, no channel above what `limit` (what can still be generated)
    allows. Three channels of a few levels each: searched whole. None when no set does."""
    most = rules.size - rules.min_per_class
    channels = list(ScenarioType)
    levels = []
    for c in channels:
        low = min(cells[c, v] for v in Verdict)
        top = max(most, low) if limit is None else min(limit[c, v] for v in Verdict)
        levels.append(range(low, max(low, min(top, max(most, low))) + 1))
    best: tuple[tuple[int, tuple[int, ...]], dict[ScenarioType, int]] | None = None
    for chosen in product(*levels):
        targets = dict(zip(channels, chosen, strict=True))
        if round_places(targets, rules) < rules.size:
            continue
        cost = sum(max(0, targets[c] - cells[c, v]) for c in channels for v in Verdict)
        # Of the cheapest, the one that fills the earlier channels most (deterministic).
        key = (cost, tuple(-level for level in chosen))
        if best is None or key < best[0]:
            best = (key, targets)
    return None if best is None else (best[0][0], best[1])


def _items_short(cells: _Cells, rules: RoundRules) -> int:
    """The fewest new items that would let these templates make a round (_cheapest; five
    of each kind in one channel always make one)."""
    best = _cheapest(cells, rules)
    assert best is not None  # noqa: S101 - unlimited levels always reach a round
    return best[0]


def items_needed(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> int:
    """New items needed before a round of new items can start for this learner: 0 means
    startRound serves one now. Counted per channel and kind, as rounds are composed
    (rounds.compose_round): a channel holding one kind only offers no place."""
    return _items_short(_cells(_fresh(pool, (), seen_ids, seen_templates)), rules)


def _reachable(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
) -> _Cells:
    """Per channel and kind, the templates new to the learner that a round could still
    serve: in the pool, being generated, or still possible to generate."""
    cells = _cells(_fresh(pool, reserved, seen_ids, seen_templates))
    unavailable = unavailable_templates(pool, reserved)
    for v in Verdict:
        for c in ScenarioType:
            cells[c, v] += len(generatable(v, c, unavailable, seen_templates))
    return cells


def practice_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> bool:
    """Whether a round of new items can still be made for this learner from the pool, the
    fills in progress and every template that could still be generated, counted per
    channel and kind as rounds are composed."""
    return _places(_reachable(pool, reserved, seen_ids, seen_templates), rules) >= rules.size


class Supply(StrEnum):
    """What the learner's next ordinary round can be made of (practice_supply)."""

    NEW = "new"  # a round of new items, now
    FILL = "fill"  # a round of new items once fills (in progress or still possible) land
    REVISITS = "revisits"  # no round of new items can ever be made: a round of revisits, now
    NONE = "none"  # neither now; revisits may come due later (standing.next_revisit_at)


def practice_supply(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    *,
    revisits: RevisitItems = NO_REVISITS,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> Supply:
    """The one answer to what the learner's next ordinary round can be made of, which
    composition (the service's startRound), readiness (practice status), the deficits it
    reports and fill admission (fill_target) all read, so none of them can tell a learner
    something the others contradict. `seen_ids` and `seen_templates` count the items held
    for fix-it checks as seen; `revisits` are those a round may take
    (standing.revisits_for_learner, less the premises held for checks).

    New items first: while a round of new items can be made now, or by fills, revisits wait
    (never an old premise where a new one could be made). Only when none can ever be made
    does a round of revisits come, made by rounds.compose_revisits, every item of it a
    revisit, so recognising a story never says which kind it is."""
    if can_compose(new_to_learner(pool, seen_ids, seen_templates), rules):
        return Supply.NEW
    if practice_left(pool, reserved, seen_ids, seen_templates, rules):
        return Supply.FILL
    if can_compose_revisits(revisits, rules):
        return Supply.REVISITS
    return Supply.NONE


def fresh_rounds_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> int:
    """At most how many more rounds of templates new to this learner can be made: each
    needs `size` items with at least `min_per_class` of each class, and none can be made
    once the channels offer fewer than `size` places of both kinds (practice_left). An
    upper bound: rounds that draw more than the minimum of a class use it up sooner."""
    cells = _reachable(pool, reserved, seen_ids, seen_templates)
    if _places(cells, rules) < rules.size:
        return 0
    per_class = {v: sum(cells[c, v] for c in ScenarioType) for v in Verdict}
    return min(
        *(n // rules.min_per_class for n in per_class.values()),
        sum(per_class.values()) // rules.size,
    )


def fill_target(
    pool: Sequence[PoolItem],
    *,
    reserved: Sequence[Reservation] = (),
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    revisits: RevisitItems = NO_REVISITS,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> FillTarget:
    """What to generate next for this learner. `reserved` are the live fills in progress,
    `revisits` what a round of revisits could take (practice_supply).

    Raises OutOfPracticeError when no round that counts can be made for them now or by a
    fill, PoolAlreadySufficientError when a round of revisits can start now (no fill would
    make a round of new items) or the pool already holds what they need (or nothing that
    could be generated would add to it), FillInProgressError when only fills in progress
    stand between them and a round."""
    supply = practice_supply(
        pool, reserved, seen_ids, seen_templates, revisits=revisits, rules=rules
    )
    if supply is Supply.REVISITS:
        raise PoolAlreadySufficientError
    if supply is Supply.NONE:
        raise OutOfPracticeError
    if supply is Supply.FILL:
        target = _short_cell(
            pool,
            reserved,
            seen_ids=seen_ids,
            seen_templates=seen_templates,
            tiers=tiers,
            rules=rules,
        )
        return target or _in_progress()
    fresh = _fresh(pool, reserved, seen_ids, seen_templates)
    start, full = _deficits(fresh, tiers, rules)
    unavailable = unavailable_templates(pool, reserved)
    short = [v for v in Verdict if start[v] or full[v]]
    for verdict in _most_short_first(short, start, full, rng):
        tier_of = {
            c: tier
            for c in ScenarioType
            if (
                tier := _fill_tier(
                    verdict, c, tiers[c], unavailable, seen_templates, starting=start[verdict] > 0
                )
            )
            is not None
        }
        if not tier_of:
            continue
        # Channels that can write at the learner's own tier come first.
        options = [c for c in tier_of if tier_of[c] == tiers[c]] or list(tier_of)
        at_tier = {
            c: len(
                {
                    f.template
                    for f in fresh
                    if f.verdict is verdict and f.channel is c and f.tier == tiers[c]
                }
            )
            for c in options
        }
        fewest = min(at_tier.values())
        channel = rng.choice([c for c in options if at_tier[c] == fewest])
        return FillTarget(verdict=verdict, channel=channel, tier=tier_of[channel])
    published = _deficits(_fresh(pool, (), seen_ids, seen_templates), tiers, rules)
    if any(published.start.values()) or (not short and any(published.full.values())):
        raise FillInProgressError
    raise PoolAlreadySufficientError


def _in_progress() -> FillTarget:
    raise FillInProgressError


def _short_cell(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    *,
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    tiers: Mapping[ScenarioType, int],
    rules: RoundRules,
) -> FillTarget | None:
    """For a learner no round of new items can be made for yet, but fills can: a cell of
    the cheapest way to a round (_cheapest, within what can still be generated), counted
    per channel and kind as rounds are composed, so the filler writes what a one-sided
    channel lacks rather than more of what it has. Cells whose tier is the learner's first,
    then in channel and kind order, so fills finish one channel's round before starting
    another's. None when the fills in progress already make the round."""
    cells = _cells(_fresh(pool, reserved, seen_ids, seen_templates))
    if _places(cells, rules) >= rules.size:
        return None
    unavailable = unavailable_templates(pool, reserved)
    plan = _cheapest(cells, rules, _reachable(pool, reserved, seen_ids, seen_templates))
    if plan is None:
        return None
    _, targets = plan
    channels, kinds = list(ScenarioType), list(Verdict)
    options: list[tuple[int, int, int, Tier]] = []
    for c in channels:
        for v in kinds:
            if cells[c, v] >= targets[c]:
                continue
            tier = _fill_tier(v, c, tiers[c], unavailable, seen_templates, starting=True)
            if tier is not None:
                options.append(
                    (0 if tier == tiers[c] else 1, channels.index(c), kinds.index(v), tier)
                )
    if not options:
        return None
    _, channel, verdict, tier = min(options)
    return FillTarget(verdict=kinds[verdict], channel=channels[channel], tier=tier)


def _most_short_first(
    short: list[Verdict], start: Mapping[Verdict, int], full: Mapping[Verdict, int], rng: Random
) -> list[Verdict]:
    """The classes most short of a round first; the RNG breaks ties."""
    order: list[Verdict] = []
    left = list(short)
    while left:
        most = max((start[v], full[v]) for v in left)
        pick = rng.choice([v for v in left if (start[v], full[v]) == most])
        order.append(pick)
        left.remove(pick)
    return order


# Stock for everyone


def stock_target(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    *,
    rng: Random,
) -> FillTarget | None:
    """The cell the scheduled filler generates into next. The target is the catalog:
    every template that can be generated gets one practice item, so a template added to
    the library is picked up automatically. Of the cells with a template nobody has
    generated or is generating, one of those holding the fewest practice items (fills in
    progress included) comes first. Once every template is published, the revisit
    variants (variants_left): each template up to ITEMS_PER_TEMPLATE items, each about
    another company its entry admits, so a learner who met one can meet the premise again
    in another guise; of those, one in a cell holding the fewest items first. None when
    everything is published or being generated."""
    counts = Counter(
        (i.answer, i.channel, i.tier)
        for i in pool
        if i.use is ItemUse.PRACTICE and not withdrawn(i)
    ) + Counter((r.verdict, r.channel, r.tier) for r in reserved)
    unavailable = unavailable_templates(pool, reserved)
    open_cells = [
        (verdict, channel, tier)
        for verdict in Verdict
        for channel in ScenarioType
        for tier in TIERS
        if generatable(verdict, channel, unavailable, tier=tier)
    ]
    if open_cells:
        fewest = min(counts[cell] for cell in open_cells)
        verdict, channel, tier = rng.choice([c for c in open_cells if counts[c] == fewest])
        return FillTarget(verdict=verdict, channel=channel, tier=tier)
    variants = [
        FillTarget(verdict=verdict, channel=channel, tier=tier, template_id=template)
        for (template, verdict, channel) in variants_left(pool, reserved)
        for tier in TIERS
        if _variant_companies(pool, template, verdict, channel, tier)
    ]
    if not variants:
        return None
    fewest = min(counts[v.verdict, v.channel, v.tier] for v in variants)
    return rng.choice([v for v in variants if counts[v.verdict, v.channel, v.tier] == fewest])


# Revisit variants: a premise met again must come as another item about another company
# (standing.revisits_for_learner), so the pool holds each template once more for each
# revisit a premise may have.
ITEMS_PER_TEMPLATE = 1 + DEFAULT_REVISIT_RULES.per_premise


def _stocked(pool: Sequence[PoolItem], template: str) -> list[PoolItem]:
    """The template's practice items that count as held (live or unverified)."""
    return [
        i
        for i in pool
        if i.template_id == template
        and i.use is ItemUse.PRACTICE
        and item_state(i) is not ItemState.WITHDRAWN
    ]


def variants_left(
    pool: Sequence[PoolItem], reserved: Sequence[Reservation]
) -> list[tuple[str, Verdict, ScenarioType]]:
    """Catalog templates the pool holds at least one and fewer than ITEMS_PER_TEMPLATE
    items of (live or unverified), with a company its entry admits that none of them is
    about, and no fill of them in progress: what a variant fill may write, in library
    order."""
    busy = {r.template_id for r in reserved}
    left = []
    for verdict in Verdict:
        for channel in ScenarioType:
            companies = template_companies(verdict, channel)
            for template in template_catalog(verdict, channel):
                held = _stocked(pool, template)
                if template in busy or not 0 < len(held) < ITEMS_PER_TEMPLATE:
                    continue
                if companies.get(template, frozenset()) - {i.organization for i in held}:
                    left.append((template, verdict, channel))
    return left


def _variant_companies(
    pool: Sequence[PoolItem], template: str, verdict: Verdict, channel: ScenarioType, tier: Tier
) -> frozenset[str]:
    """The companies a variant of the template can be about at a difficulty of this tier
    (generation.plannable, as make_plan draws them), less those its held items are about."""
    held = {i.organization for i in _stocked(pool, template)}
    return frozenset(
        company
        for d in TIER_DIFFICULTIES[tier]
        for pretext, ids in plannable(channel, verdict, d).items()
        if template_id(pretext) == template
        for company in ids
        if company not in held
    )


def plan_variant(target: FillTarget, pool: Sequence[PoolItem], *, rng: Random) -> GenerationPlan:
    """A generation plan for a revisit variant: the target's template, at a difficulty of
    its tier its entry reaches, about a company its entry admits there that none of the
    template's held items is about, drawn by the weights make_plan draws companies by
    (generation.organization_weights, restricted to those whose pretext_weights hold the
    entry, as make_plan restricts a fill to the templates left), then planned by
    generation.plan_for as any fill is. Raises OutOfPracticeError when none is left."""
    template = target.template_id
    if template is None:
        raise ValueError("a variant names its template")
    catalog = template_catalog(target.verdict, target.channel)
    if template not in catalog:
        raise OutOfPracticeError
    entry = catalog[template]
    avoid = {i.organization for i in _stocked(pool, template) if i.organization}
    difficulties = [
        d
        for d in TIER_DIFFICULTIES[target.tier]
        for pretext, ids in plannable(target.channel, target.verdict, d).items()
        if pretext.id == entry.id and ids - avoid
    ]
    if not difficulties:
        raise OutOfPracticeError
    difficulty = rng.choice(difficulties)
    weights = {
        company: weight
        for company, weight in organization_weights(target.channel, (), target.verdict).items()
        if company.id not in avoid
        and entry in pretext_weights(company, target.channel, target.verdict, difficulty)
    }
    companies = list(weights)
    company = rng.choices(companies, weights=[weights[c] for c in companies])[0]
    return plan_for(
        company,
        entry,
        scenario_type=target.channel,
        difficulty=difficulty,
        verdict=target.verdict,
        targets=(),
        rng=rng,
        today=None,
    )


def plan_fill(
    target: FillTarget,
    *,
    weak_categories: Sequence[IndicatorCategory],
    unavailable: Collection[str],
    seen_templates: Collection[str],
    rng: Random,
    today: date | None,
) -> GenerationPlan:
    """A generation plan for the target cell, through make_plan restricted to the templates
    of the cell still available to the learner and the pool (never a repeat), so the
    company, family and entry are drawn with the library's weights. `weak_categories` is
    weakest first; for phishing the plan targets those the channel can teach, which weighs
    the entries that show them (and the genuine entries of their families) as any plan
    does. The difficulty is one of the tier's at which make_plan can plan a
    template left. Pool items pass `today` None, so the message names no calendar date and
    never looks out of date. Raises OutOfPracticeError when no template is left in the
    cell."""
    targets: tuple[IndicatorCategory, ...] = ()
    if target.verdict is Verdict.PHISHING:
        carried = TYPE_INDICATORS[target.channel]
        targets = tuple(c for c in weak_categories if c in carried)[:TARGET_COUNT]
    options = set(
        generatable(target.verdict, target.channel, unavailable, seen_templates, target.tier)
    )
    if not options:
        raise OutOfPracticeError
    difficulties = [
        d
        for d in TIER_DIFFICULTIES[target.tier]
        if options & _window_ids(target.verdict, target.channel, d)
    ]
    catalog = template_catalog(target.verdict, target.channel)
    return make_plan(
        target.channel,
        rng.choice(difficulties),
        target.verdict,
        targets,
        rng,
        today=today,
        among=frozenset(catalog[t].id for t in options),
    )
