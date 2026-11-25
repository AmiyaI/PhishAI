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
from random import Random
from types import MappingProxyType
from typing import TYPE_CHECKING, NamedTuple, Self

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.errors import PhishAIError, ServiceBusyError
from phishai.domain.generation import (
    TARGET_COUNT,
    TYPE_INDICATORS,
    GenerationPlan,
    GenerationRejectedError,
    check_stored_scenario,
    make_plan,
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
from phishai.domain.pretext_model import MAX_DIFFICULTY, premise_fingerprint
from phishai.domain.pretexts import PRETEXTS, Pretext
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import ItemUse, PoolItem, Tier, tier_for_difficulty
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundRules
from phishai.domain.progression.seeded import SEEDED_PREMISES, UNKNOWN_PREMISE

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


def template_id(pretext: Pretext) -> str:
    """The template of a library entry: stable as long as the entry's id is."""
    return f"tpl-{pretext.id}"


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


@cache
def template_companies(verdict: Verdict, channel: ScenarioType) -> Mapping[str, frozenset[str]]:
    """The companies a plan of each catalog template can be about, at any difficulty."""
    companies: dict[str, set[str]] = {}
    for d in range(1, MAX_DIFFICULTY + 1):
        for p, ids in plannable(channel, verdict, d).items():
            companies.setdefault(template_id(p), set()).update(ids)
    return MappingProxyType({t: frozenset(ids) for t, ids in companies.items()})


# Every library entry by its template, served or not: pool items and learners' served sets
# store these ids (docs/progression.md, Templates), so an entry's id is never reused.
_LIBRARY_TEMPLATES: Mapping[str, Pretext] = MappingProxyType({template_id(p): p for p in PRETEXTS})
_ENTRIES: Mapping[str, Pretext] = MappingProxyType({p.id: p for p in PRETEXTS})
# Each entry's premise as the library states it now (PoolItem.premise).
_PREMISES: Mapping[str, str] = MappingProxyType(
    {t: premise_fingerprint(p) for t, p in _LIBRARY_TEMPLATES.items()}
)


class ItemState(StrEnum):
    """Whether the library stands behind a pooled item now."""

    LIVE = "live"  # served to learners who have not met it
    # Never served again to a learner who has not met it, and replaceable when its entry is
    # in the catalog: its template names no library entry, its entry was retired or made an
    # alias, no company that plays its channel fits it any more, the entry no longer admits
    # the item's company, the entry's premise changed since the item was written from it
    # (PoolItem.premise), or its stored scenario failed the content rules when it was
    # judged again (PoolItem.rejected).
    WITHDRAWN = "withdrawn"
    # Not judged under the content rules in force (PoolItem.checked is not CONTENT_RULES), or
    # with no premise recorded: published under earlier rules or facts, or before
    # descriptors recorded their company and premise.
    # Not served, since nothing shows its content passes today's rules, and not replaced,
    # since nothing shows it fails them (a replacement would be paid for nothing). The
    # service logs these so the owner's alarm fires until the revalidation
    # (seed_practice_pool.py --backfill) judges them (revalidated).
    UNVERIFIED = "unverified"


def item_state(item: PoolItem) -> ItemState:  # noqa: PLR0911 (one return per state reason)
    """Whether the library stands behind this pooled item: by its template, company and the
    current facts (template_companies), and by the content rules its stored scenario was
    judged under (PoolItem.checked, PoolItem.rejected), and by the version of its entry it
    was written from (PoolItem.premise): an entry whose premise changed since withdraws it,
    whatever its content, since no rule can tell whether the text follows the correction.
    A template that names no library entry is withdrawn: nothing in the library stands
    behind it (an id is never deleted, so the pool should never hold one), and with no
    entry there is nothing to replace it with (the catalog never lists it).
    The item's tier is not judged: it is the difficulty the scenario was written at, which
    stays true when the entry's windows later reach other tiers (cells only say where new
    fills write)."""
    if item.template_id not in _LIBRARY_TEMPLATES:
        return ItemState.WITHDRAWN
    companies = template_companies(item.answer, item.channel).get(item.template_id)
    if companies is None:
        return ItemState.WITHDRAWN
    if item.organization is not None and item.organization not in companies:
        return ItemState.WITHDRAWN  # whatever its content: the entry no longer admits it
    if item.premise is not None and item.premise != _PREMISES[item.template_id]:
        return ItemState.WITHDRAWN  # written from another version of the entry
    if item.checked != CONTENT_RULES or item.premise is None:
        return ItemState.UNVERIFIED
    if item.rejected is not None or item.organization is None:
        return ItemState.WITHDRAWN
    return ItemState.LIVE


def revalidated(item: PoolItem, scenario: Scenario | None) -> PoolItem:
    """The descriptor once its stored scenario is judged under the content rules in force
    (phishai.domain.generation.check_stored_scenario, for its template's entry): its
    company from the scenario, CONTENT_RULES as the rules it was checked under, and the
    rule it broke, if any, which withdraws it (item_state) and frees its template for a
    replacement. A scenario that is gone, is another item's, or names no company fails
    too, so no descriptor holds its template for good. A descriptor with no premise
    (published before it was recorded) gets its entry's premise when dev's pool was seeded
    (seeded_premise), so item_state withdraws it when the entry changed since. Free: no
    model is called."""
    stored = scenario.organization.id if scenario and scenario.organization else None
    return item.model_copy(
        update={
            "organization": stored or item.organization,
            "checked": CONTENT_RULES,
            "rejected": _rejection(item, scenario),
            "premise": item.premise or seeded_premise(item.template_id),
        }
    )


def seeded_premise(template: str) -> str:
    """The premise a descriptor published before premises were recorded was written from:
    its entry's at the commit dev's pool was seeded from (seeded.SEEDED_PREMISES), the only
    library such items were ever generated from, or UNKNOWN_PREMISE, which matches no entry
    (withdrawn), for a template that library did not have, or that names no library entry
    today (item_state withdraws it either way)."""
    return SEEDED_PREMISES.get(template, UNKNOWN_PREMISE)


def current_premise(template: str) -> str | None:
    """The premise fingerprint of the template's entry as the library states it now (what a
    fill records, PoolItem.premise); None for a template that names no library entry."""
    return _PREMISES.get(template)


def needs_judgement(item: PoolItem) -> bool:
    """The owner's revalidation judges it: not judged under the content rules in force, or
    with no premise recorded (published before premises were)."""
    return item.checked != CONTENT_RULES or item.premise is None


def premise_changed(item: PoolItem) -> bool:
    """Its recorded premise is not its entry's now (item_state withdraws it)."""
    current = _PREMISES.get(item.template_id)
    return item.premise is not None and current is not None and item.premise != current


def _rejection(item: PoolItem, scenario: Scenario | None) -> str | None:
    if scenario is None:
        return "scenario_missing"
    if scenario.id != item.id:
        return "scenario_mismatch"
    if item.organization is not None and (
        scenario.organization is None or scenario.organization.id != item.organization
    ):
        return "organization_mismatch"
    entry = _LIBRARY_TEMPLATES.get(item.template_id)
    if entry is None:
        return None  # no entry to judge it by: item_state withdraws it by its template
    try:
        check_stored_scenario(scenario, entry)
    except GenerationRejectedError as error:
        return error.code
    return None


def withdrawn(item: PoolItem) -> bool:
    """The item is never served to a learner who has not met it (withdrawn or
    unverified). Served history stays valid: a round that served it, its review and its
    clip still open, and a learner who met it has met its template."""
    return item_state(item) is not ItemState.LIVE


def servable(pool: Sequence[PoolItem]) -> list[PoolItem]:
    """The items of the pool a round may serve to a learner who has not met them."""
    return [i for i in pool if not withdrawn(i)]


def canonical_seen(templates: Collection[str]) -> frozenset[str]:
    """The templates a learner has met, with each alias they met standing for the live
    entry it duplicates too (the library checks on import that an alias names a live
    entry): an alias is the same story, so meeting it is meeting its target."""
    met = set(templates)
    for t in templates:
        entry = _LIBRARY_TEMPLATES.get(t)
        if entry is not None and entry.alias_of is not None:
            met.add(template_id(_ENTRIES[entry.alias_of]))
    return frozenset(met)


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
    """A cell of the pool: what one fill generates."""

    verdict: Verdict
    channel: ScenarioType
    tier: Tier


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
        for i in pool
        if i.use is ItemUse.PRACTICE
        and not withdrawn(i)
        and i.id not in seen_ids
        and i.template_id not in seen_templates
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


def items_needed(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> int:
    """New items needed before a round that counts can start for this learner: 0 means
    startRound serves one now."""
    return sum(_start_deficits(_fresh(pool, (), seen_ids, seen_templates), rules).values())


def _fresh_per_class(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
) -> dict[Verdict, int]:
    """Per class, the templates new to the learner that a round could still serve: in the
    pool, being generated, or still possible to generate."""
    fresh = _fresh(pool, reserved, seen_ids, seen_templates)
    unavailable = unavailable_templates(pool, reserved)
    return {
        verdict: len({f.template for f in fresh if f.verdict is verdict})
        + sum(len(generatable(verdict, c, unavailable, seen_templates)) for c in ScenarioType)
        for verdict in Verdict
    }


def practice_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> bool:
    """Whether a round that counts can still be made for this learner from the pool, the
    fills in progress and every template that could still be generated."""
    per_class = _fresh_per_class(pool, reserved, seen_ids, seen_templates)
    return all(n >= rules.min_per_class for n in per_class.values())


def fresh_rounds_left(
    pool: Sequence[PoolItem],
    reserved: Sequence[Reservation],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> int:
    """At most how many more rounds of templates new to this learner can be made: each
    needs `size` items with at least `min_per_class` of each class. An upper bound: rounds
    that draw more than the minimum of a class use it up sooner."""
    per_class = _fresh_per_class(pool, reserved, seen_ids, seen_templates)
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
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> FillTarget:
    """What to generate next for this learner. `reserved` are the live fills in progress.

    Raises OutOfPracticeError when no round that counts can be made for them any more,
    FillInProgressError when only fills in progress stand between them and a round,
    PoolAlreadySufficientError when the pool already holds what they need (or nothing
    that could be generated would add to it)."""
    if not practice_left(pool, reserved, seen_ids, seen_templates, rules):
        raise OutOfPracticeError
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
    every template that can be generated gets one practice item (items are never used
    up, since each learner meets a template once), so a template added to the library is
    picked up automatically. Of the cells with a template nobody has generated or is
    generating, one of those holding the fewest practice items (fills in progress
    included) comes first. None when every template is published or being generated."""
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
    if not open_cells:
        return None
    fewest = min(counts[cell] for cell in open_cells)
    verdict, channel, tier = rng.choice([c for c in open_cells if counts[c] == fewest])
    return FillTarget(verdict=verdict, channel=channel, tier=tier)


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
