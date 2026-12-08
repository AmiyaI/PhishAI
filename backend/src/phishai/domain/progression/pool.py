"""The shared scenario pool: what a pool item is made of, and what to generate next.

Scenarios are generated once and served to many learners (approved by the owner on
2026-11-23), so a round of 8 items costs no model call when the pool already holds 8 the
learner has never been served. The pool's target is the catalog: every template
published once (a learner meets a template once as new, so new items are never used up;
revisit variants come after). The one-time seed publishes all of it; a scheduled filler,
under its own daily cap within the `pool` quota, then publishes templates added to the
library later, then revisit variants, and otherwise idles (stock_target). A learner who is
ahead of the pool can still ask for one item at a time (addPracticePoolItem, fill_target),
counted against the same `pool` quota, never the analyzer's `model` quota.

What is generated is decided here, in code, never by the client, by the one rule for what
a round can be made of (standing.Supply): a round's places stand in channels and each
needs an item of both kinds behind it there, since its kind is drawn after its channel.
For a learner:
- first the fewest fills that let a round start (6 places), then those that make a full
  round (8) at the tier the skill estimate prefers in each channel, so difficulty keeps
  adapting as the learner improves;
- of fills equally good, one that gives a channel holding one kind its other kind (it
  makes a place at once); a fill writes at the learner's tier when a template is left
  there, else the nearest;
- for phishing, the learner's weakest red flag categories the channel can teach as the
  plan's targets, which the library's weighting favours.
Readiness (items_needed), practice status (practice_left, fresh_rounds_left) and fill
admission read the same supply, so a learner is never told ready when no round can be
composed, nor out of practice while a fill would help. While a round is open they read it
as standing.Counted says (`open_places`: what its unanswered places take of each kind in
their channels, standing.Counted.taken), never by kind, and a fill then only ever aims at
letting a round start (a fuller round can wait for the open one to end).
The template is picked from the computed set of templates still available, so a refusal
always means none is left (no random draw decides exhaustion). When no fill could ever give
a round, that is its own honest state (OutOfPracticeError), not a retry.

A fill in progress is a Reservation: written before the model is paid, it counts toward
readiness and stock and makes its template unavailable, so concurrent fills neither pick
the same template nor overfill a nearly ready pool. It expires on its own if the fill
dies.

The response to a fill and the pool_exhausted problem carry only how many items are still
needed before a round can start, never per kind or cell: a function of what the learner
has met and the pool holds, never of the kinds a round will draw.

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
from random import Random
from types import MappingProxyType
from typing import TYPE_CHECKING, Self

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
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundRules
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NO_PLACES,
    NO_REVISITS,
    ItemState,
    NewItems,
    Places,
    RevisitItems,
    Supply,
    current_premise,
    item_state,
    new_to_learner,
    supply_of,
    template_companies,
    template_id,
    withdrawn,
)
from phishai.domain.stored import StoredModel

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
    fillable only when every item it has is withdrawn (unavailable_templates): two fills
    that plan the same replacement from one pool claim the same generation, so the store
    admits one of them (and reservations keep the other from paying)."""
    return sum(i.template_id == template for i in pool)


# Fills in progress


class FillTarget(DomainModel):
    """A cell of the pool: what one fill generates. `template_id` is set for a revisit
    variant (stock_target): another item of a template the pool holds, about a company none
    of its items is about (plan_variant)."""

    verdict: Verdict
    channel: ScenarioType
    tier: Tier
    template_id: Text | None = None


class Reservation(StoredModel):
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


# Readiness for one learner

_Counts = Counter[tuple[ScenarioType, Verdict]]


def _to_come(pool: Sequence[PoolItem], reserved: Sequence[Reservation]) -> list[Reservation]:
    """The fills in progress whose item the pool does not hold yet. A fill whose item is
    published or parked (a parked item keeps its reservation until adopted) has become
    that item, which the pool counts: counting its reservation too would count the one
    template twice, and the count would move when the reservation lapses. A template
    whose every item is withdrawn is still to come (its replacement)."""
    held = {i.template_id for i in pool if item_state(i) is not ItemState.WITHDRAWN}
    return [r for r in reserved if r.template_id not in held]


def _potentials(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_templates: Collection[str],
    *,
    reservations: bool,
    tiers: Mapping[ScenarioType, int] | None = None,
) -> _Counts:
    """What fills could still add per channel and kind: every catalog template nobody has
    generated or is generating and the learner has not met (with `tiers`, only those a
    fill can write at the channel's tier), and, when `reservations`, the fills in
    progress."""
    could: _Counts = Counter()
    if reservations:
        could.update(
            (r.channel, r.verdict)
            for r in _to_come(pool, reserved)
            if r.template_id not in seen_templates and (tiers is None or r.tier == tiers[r.channel])
        )
    unavailable = unavailable_templates(pool, reserved)
    for verdict in Verdict:
        for channel in ScenarioType:
            tier = None if tiers is None else tiers[channel]
            could[channel, verdict] += len(
                generatable(verdict, channel, unavailable, seen_templates, tier)
            )
    return could


def learner_supply(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    *,
    open_places: Places = NO_PLACES,
) -> Supply:
    """The learner's supply (standing.Supply): the published items new to them, and what
    fills could still add (fills in progress and templates still to generate), the open
    round's unanswered places taking one of each kind in their channels (standing.Counted:
    `seen_ids` and `seen_templates` then count those places' items as new)."""
    return supply_of(
        new_to_learner(pool, seen_ids, seen_templates),
        _potentials(pool, reserved, seen_templates, reservations=True),
        open_places,
    )


def _in_progress(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    tiers: Mapping[ScenarioType, int] | None = None,
    *,
    open_places: Places = NO_PLACES,
) -> Supply:
    """The supply with fills in progress counted as published (they are being written),
    and what could still be generated besides; with `tiers`, at those tiers only (what a
    full round at the learner's level is made of). The open round's unanswered places
    take one of each kind in their channels (at `tiers`, at the channel's tier: a place's
    tier is told with its answer, so each is counted where it would cost most)."""
    new = new_to_learner(pool, seen_ids, seen_templates)
    if tiers is not None:
        new = NewItems(tuple(i for i in new if i.tier == tiers[i.channel]))
    supply = supply_of(
        new, _potentials(pool, reserved, seen_templates, reservations=False, tiers=tiers)
    )
    have = Counter(supply.have)
    have.update(
        (r.channel, r.verdict)
        for r in _to_come(pool, reserved)
        if r.template_id not in seen_templates and (tiers is None or r.tier == tiers[r.channel])
    )
    return Supply(have=dict(have), could=supply.could).less(open_places)


def _anywhere(supply: Supply) -> Supply:
    """The supply with any number of items addable in every channel: what a round would
    need if the library had no limit."""
    return Supply(have=supply.have, could=dict.fromkeys(supply_keys(), 1 << 20))


def supply_keys() -> list[tuple[ScenarioType, Verdict]]:
    return [(c, v) for c in ScenarioType for v in Verdict]


def items_needed(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
    reserved: Sequence[Reservation] = (),
    *,
    open_places: Places = NO_PLACES,
) -> int:
    """New items needed before a round that counts can start for this learner: the fewest
    fills (fills in progress among them) that would let one start, each fill writing a
    template still left; 0 means startRound serves one now. When no fills could (out of
    practice), the fewest items that would if the library had them. While a round is
    open, read as standing.Counted says (`open_places`)."""
    supply = learner_supply(pool, reserved, seen_ids, seen_templates, open_places=open_places)
    needed = supply.additions(rules.min_size)
    if needed is None:
        needed = _anywhere(supply).additions(rules.min_size)
    assert needed is not None  # noqa: S101 - unbounded additions always reach a round
    return needed


def practice_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
    *,
    open_places: Places = NO_PLACES,
) -> bool:
    """Whether a round that counts can still be made for this learner from the pool, the
    fills in progress and every template that could still be generated: whether the
    channels could hold min_size places with both kinds behind each (while a round is
    open, as standing.Counted says)."""
    supply = learner_supply(pool, reserved, seen_ids, seen_templates, open_places=open_places)
    return supply.additions(rules.min_size) is not None


class NextRound(StrEnum):
    """What the learner's next ordinary round can be made of (next_round)."""

    NEW = "new"  # a round of new items, now
    FILL = "fill"  # a round of new items once fills (in progress or still possible) land
    REVISITS = "revisits"  # no round of new items can ever be made: a round of revisits, now
    NONE = "none"  # neither now; revisits may come due later (the service's next_revisit_at)


def next_round(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
    *,
    revisits: RevisitItems = NO_REVISITS,
    open_places: Places = NO_PLACES,
) -> NextRound:
    """The one answer to what the learner's next ordinary round can be made of, which
    composition (the service's startRound), readiness (practice status, itemsNeeded),
    fill admission (fill_target) and the checks that read them all take, so none of them
    can tell a learner something another contradicts. `seen_ids` and `seen_templates` count
    the items held for fix-it checks as seen and, while a round is open, its unanswered
    items as standing.Counted says (`open_places`); `revisits` are those a round may take
    (standing.revisits_for_learner read the same way, less the premises held for checks).

    New items first: while a round of new items can be made now, or once fills land,
    revisits wait (never an old premise where a new one could be made). Only when no round
    of new items can ever be made for the learner does a round of revisits come, composed
    like any round (rounds.compose_revisits) from the same supply rule."""
    supply = learner_supply(pool, reserved, seen_ids, seen_templates, open_places=open_places)
    if supply.additions(rules.min_size) == 0:
        return NextRound.NEW
    if supply.additions(rules.min_size) is not None:
        return NextRound.FILL
    back = supply_of([c.item for c in revisits], open_places=open_places)
    return NextRound.REVISITS if back.capacity >= rules.min_size else NextRound.NONE


def fresh_rounds_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
    *,
    open_places: Places = NO_PLACES,
) -> int:
    """About how many more rounds of `size` templates new to this learner can be made: the
    new items in channels that hold both kinds, and two for each pair that fills could
    still add, over `size`; 0 when no round can be. An upper bound in practice: when a
    round's coins use up a channel's scarcer kind, the rest of that channel is never
    served. While a round is open, as standing.Counted says."""
    supply = learner_supply(pool, reserved, seen_ids, seen_templates, open_places=open_places)
    if supply.additions(rules.min_size) is None:
        return 0
    added = supply.reach() - supply.capacity
    return max(1, (supply.in_two_sided_channels() + 2 * added) // rules.size)


def _tier_for(
    verdict: Verdict,
    channel: ScenarioType,
    preferred: int,
    unavailable: Collection[str],
    seen_templates: Collection[str],
) -> int | None:
    """The tier a fill writes in a channel: the learner's when a template is left in its
    cell, else the nearest with one (the easier on a tie)."""
    for tier in sorted(TIERS, key=lambda t: (abs(t - preferred), t)):
        if generatable(verdict, channel, unavailable, seen_templates, tier):
            return tier
    return None


def fill_target(
    pool: Sequence[PoolItem],
    *,
    reserved: Sequence[Reservation] = (),
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
    open_places: Places = NO_PLACES,
    revisits_ready: bool = False,
) -> FillTarget:
    """What to generate next for this learner. `reserved` are the live fills in progress.
    While a round is open, everything here reads it as standing.Counted says
    (`open_places`, Counted.taken), so neither the fill nor a refusal depends on a kind not
    yet told, and only a fill that lets a round start is made: the fuller round at the
    learner's tiers waits for the open round to end, so no fill is paid for that cannot
    change what the learner may start.

    By the same rule as readiness (standing.Supply): first what lets a round start (the
    fewest fills, and of fills equally good, one that gives a channel holding one kind its
    other kind, so it can serve at once), then what makes a full round at the tier the
    skill estimate prefers in each channel, so difficulty keeps adapting; a fill writes at
    the learner's tier when it can, else the nearest.

    Raises OutOfPracticeError when no round of new items can be made for them any more
    (and no round of revisits can start: `revisits_ready`, from next_round, which then is
    what the pool already holds: PoolAlreadySufficientError, since no fill would let
    anything start that does not start now), FillInProgressError when only fills in
    progress stand between them and a round, PoolAlreadySufficientError when the pool
    already holds what they need (or nothing that could be generated would add to it)."""
    if not practice_left(pool, reserved, seen_ids, seen_templates, rules, open_places=open_places):
        if revisits_ready:
            raise PoolAlreadySufficientError
        raise OutOfPracticeError
    unavailable = unavailable_templates(pool, reserved)
    goals: tuple[tuple[int, Mapping[ScenarioType, int] | None], ...] = (
        ((rules.min_size, None),) if open_places else ((rules.min_size, None), (rules.size, tiers))
    )
    for places, at in goals:
        pending = _in_progress(
            pool, reserved, seen_ids, seen_templates, at, open_places=open_places
        )
        need = pending.additions(places)
        if not need:  # 0: met; None: out of reach at the preferred tiers
            continue
        options = []
        for verdict in Verdict:
            for channel in ScenarioType:
                if not pending.could.get((channel, verdict)):
                    continue
                left = pending.adding(verdict, channel).additions(places)
                if left is None or left >= need:
                    continue
                gain = pending.adding(verdict, channel).capacity - pending.capacity
                options.append((left, -gain, verdict, channel))
        if options:
            first = min(o[:2] for o in options)
            # In the enums' own order (phishing first, then email, calls, pages), so the
            # same draw picks the same fill.
            picks = [(v, c) for v in Verdict for c in ScenarioType if (*first, v, c) in options]
            verdict, channel = rng.choice(picks)
            tier = (
                tiers[channel]
                if at is not None
                else _tier_for(verdict, channel, tiers[channel], unavailable, seen_templates)
            )
            assert tier is not None  # noqa: S101 - `could` counts a template left here
            return FillTarget(verdict=verdict, channel=channel, tier=tier)
    new = new_to_learner(pool, seen_ids, seen_templates)
    published = supply_of(new, open_places=open_places)
    at_level = supply_of([i for i in new if i.tier == tiers[i.channel]], open_places=open_places)
    full_now = at_level.capacity >= rules.size
    full_pending = (
        _in_progress(
            pool, reserved, seen_ids, seen_templates, tiers, open_places=open_places
        ).capacity
        >= rules.size
    )
    if published.capacity < rules.min_size or (not open_places and full_pending and not full_now):
        raise FillInProgressError
    raise PoolAlreadySufficientError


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
    progress included) comes first. Once every template is published, the revisit variants
    (variants_left): each template up to ITEMS_PER_TEMPLATE items, each about another
    company its entry admits, so a learner who met one can meet the premise again in
    another guise; of those, one in a cell holding the fewest items first. None when
    everything is published or being generated."""
    counts = Counter(
        (i.answer, i.channel, i.tier)
        for i in pool
        if i.use is ItemUse.PRACTICE and not withdrawn(i)
    ) + Counter((r.verdict, r.channel, r.tier) for r in _to_come(pool, reserved))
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
