"""Whether the library stands behind a pooled item, and which items a learner may be served.

Template ids are stored (pool claims, learners' served sets), so an entry retired, made an
alias or narrowed after its item was published leaves that item in the pool; item_state
says which items the library no longer stands behind (docs/progression.md, Withdrawn
items), and canonical_seen says which templates a learner has met, an alias met standing
for the entry it duplicates.

new_to_learner is the one rule for what a learner may be served as new, and
revisits_for_learner the one rule for what may come back to them as a spaced revisit (a
premise met long enough ago, as another item about another company); every path that picks
an item for a learner reads one of them: rounds (phishai.domain.progression.rounds), the
items held for fix-it checks and their similar and contrast items
(phishai.domain.progression.fixits), readiness and fills (phishai.domain.progression.pool)
and practice status (phishai.progression_service). Both apply the same servable rule
(withdrawn and unverified items, aliases, practice use only). They live below those modules
so each of them can import them.
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import NewType

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario, plannable
from phishai.domain.models import DomainModel, Scenario, ScenarioType, Verdict
from phishai.domain.pretext_model import MAX_DIFFICULTY, premise_fingerprint
from phishai.domain.pretexts import PRETEXTS, Pretext
from phishai.domain.progression.days import utc
from phishai.domain.progression.items import ItemUse, PoolItem, Revisit
from phishai.domain.progression.seeded import SEEDED_PREMISES, UNKNOWN_PREMISE


def template_id(pretext: Pretext) -> str:
    """The template of a library entry: stable as long as the entry's id is."""
    return f"tpl-{pretext.id}"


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


def library_entry(template: str) -> Pretext | None:
    """The library entry a template names, served or not (retired and alias entries
    included); None for a template that names none."""
    return _LIBRARY_TEMPLATES.get(template)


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


# Items a learner may be served as new, as new_to_learner chose them. The round composer
# and the fix-it holds take only this type, so the type checker proves that every path
# that picks an item for a learner read it through new_to_learner.
NewItems = NewType("NewItems", tuple[PoolItem, ...])


def new_to_learner(
    pool: Sequence[PoolItem], seen_ids: Collection[str], seen_templates: Collection[str]
) -> NewItems:
    """The practice items this learner may be served as new: servable (not withdrawn or
    unverified), and never served to them by scenario or by template, an alias they met
    counting as its entry (canonical_seen). Every path that picks an item for a learner
    (rounds, fix-it checks and the items held for them, practice status, fills) reads new
    items through this one function, so a rule about what may be served changes in one
    place."""
    met = canonical_seen(seen_templates)
    return NewItems(
        tuple(
            i
            for i in pool
            if _servable_practice(i) and i.id not in seen_ids and i.template_id not in met
        )
    )


def _servable_practice(item: PoolItem) -> bool:
    """A practice item the library stands behind now: the rule every item served to a
    learner meets, new or revisited."""
    return item.use is ItemUse.PRACTICE and not withdrawn(item)


# Spaced revisits (docs/progression.md, Spaced revisits)


@dataclass(frozen=True, slots=True)
class RevisitRules:
    """When a premise the learner met may come back, and how often (docs/progression.md,
    Spaced revisits, has the simulation behind each number)."""

    # Since the learner last met any item of the premise (in a round or a fix-it check).
    # Three weeks: well past the days in which the item itself is remembered, so
    # recognising the premise in a new guise is retrieval (spaced retrieval practice: the
    # revisit is a real test), and short enough that a learner who has used up the library
    # meets a premise again within a month. A duration, not a count of learner days, so no
    # zone a client sends can shorten it (days.py).
    after: timedelta = timedelta(days=21)
    # Revisits of one premise, ever. Each is one more meeting (and so more memory of the
    # premise's answer) and needs another pool item about another company. Two let most
    # learners who have used up the library push their mistakes out of a module's record
    # (the simulation), while no premise is met more than three times.
    per_premise: int = 2
    # New answers of each kind a module's history must hold before its premises come back:
    # two full records. Revisits refresh a record that new items earned; they never stand
    # in for it. The history bar (modules.history_bar_met) is over new items only, and on
    # a small history a guesser passes it by luck (on 10 of each kind about 1 in 48 times),
    # after which a guesser who remembers every answer would fill the record with right
    # revisits. On 16 of each it passes about 1 in 290 times. Honest learners hold 16 of
    # each in nearly every module by the time the library runs out (the simulation:
    # 178 of 180 modules at 85 percent right); a guesser, whose misses hold check pairs
    # back, rarely does (6 of 180).
    history_min: int = 16

    def __post_init__(self) -> None:
        if self.after <= timedelta(0):
            raise ValueError("a revisit waits a positive time")
        if self.per_premise < 0:
            raise ValueError("a premise is revisited a non-negative number of times")
        if self.history_min < 0:
            raise ValueError("a module's history holds a non-negative number of answers")


DEFAULT_REVISIT_RULES = RevisitRules()


def canonical_template(template: str) -> str:
    """The template a met template stands for: an alias's live entry, else itself."""
    entry = _LIBRARY_TEMPLATES.get(template)
    if entry is not None and entry.alias_of is not None:
        return template_id(_ENTRIES[entry.alias_of])
    return template


@dataclass(frozen=True, slots=True)
class PremiseSeen:
    """What the learner has met of one premise (a template, an alias met counting as its
    entry), from what the served pages already keep: the items served (ids), the companies
    they were about (from their pool descriptors; None when one names no company, or the
    pool holds no item of it the learner met, so no company can be ruled out) and the last
    UTC date any of them was served (templateDays; None when none is recorded)."""

    items: frozenset[str]
    companies: frozenset[str] | None
    last_seen_on: date | None


def premises_seen(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    served_days: Collection[tuple[str, date]],
) -> Mapping[str, PremiseSeen]:
    """Per premise the learner met (canonical_template), what they met of it: the input
    revisits_for_learner reads. Built from what the served pages store (ids, templates and
    templateDays) and the pool's descriptors; nothing new is stored."""
    by_id = {i.id: i for i in pool}
    items: dict[str, set[str]] = {canonical_template(t): set() for t in seen_templates}
    companies: dict[str, set[str]] = {}
    unknown: set[str] = set()
    for item_id in seen_ids:
        item = by_id.get(item_id)
        if item is None:
            continue  # no descriptor to attribute it by; its premise then rules nothing out
        key = canonical_template(item.template_id)
        items.setdefault(key, set()).add(item.id)
        if item.organization is None:
            unknown.add(key)
        else:
            companies.setdefault(key, set()).add(item.organization)
    last: dict[str, date] = {}
    for template, day in served_days:
        key = canonical_template(template)
        last[key] = max(day, last.get(key, day))
    return MappingProxyType(
        {
            t: PremiseSeen(
                items=frozenset(ids),
                companies=None if t in unknown or not ids else frozenset(companies.get(t, ())),
                last_seen_on=last.get(t),
            )
            for t, ids in items.items()
        }
    )


def revisit_due_at(last_seen_on: date, rules: RevisitRules = DEFAULT_REVISIT_RULES) -> datetime:
    """When a premise last met on this UTC date may come back: `rules.after` after the end
    of that date, so at least that long after the serve, whenever on the date it was."""
    return datetime.combine(last_seen_on + timedelta(days=1), time(), UTC) + rules.after


class RevisitCandidate(DomainModel):
    item: PoolItem
    revisit: Revisit


# Items a learner may be served as revisits, as revisits_for_learner chose them. The round
# composer takes only this type (beside NewItems), so every revisit was read through it.
RevisitItems = NewType("RevisitItems", tuple[RevisitCandidate, ...])
NO_REVISITS = RevisitItems(())


def revisits_for_learner(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    premises: Mapping[str, PremiseSeen],
    *,
    now: datetime,
    modules: Collection[ScenarioType],
    in_view: Collection[str],
    rules: RevisitRules = DEFAULT_REVISIT_RULES,
) -> RevisitItems:
    """The items this learner may be served as spaced revisits now, each with what makes it
    one. An item qualifies when it is servable by the rule new items meet (practice, not
    withdrawn or unverified, so never an alias's item), of a module in `modules` (for a
    round: those whose history holds at least `rules.history_min` new answers of each kind,
    learner.revisit_modules; for a fix-it check with no new pair left, any), and:
    - its premise was met, and the item itself was never served to them (another item);
    - it is about a company that no item of the premise they met was about (and when one
      of those names no company, nothing can be ruled out, so none qualifies);
    - the premise was met at most `rules.per_premise` times so far (the first meeting
      included), and last met, by any item, at least `rules.after` before `now`
      (revisit_due_at; a premise with no served day recorded never comes back);
    - it is not `in_view` (templates): a premise whose item is still on one of the
      learner's lists (an open fix-it shows it with its answer; a pending review offers
      it again and shows the answer) is not revisited, since the answer is a click away.
    Which of these a round may take, and when, is the composer's (rounds.compose_revisits:
    never by kind); this says only what may come back."""
    at = utc(now)
    shown = {canonical_template(t) for t in in_view}
    chosen: list[RevisitCandidate] = []
    for item in pool:
        if not _servable_practice(item) or item.id in seen_ids or item.channel not in modules:
            continue
        seen = premises.get(item.template_id)
        if seen is None or item.template_id in shown:
            continue
        if seen.companies is None or seen.last_seen_on is None or item.organization is None:
            continue
        if item.organization in seen.companies or len(seen.items) > rules.per_premise:
            continue
        if at < revisit_due_at(seen.last_seen_on, rules):
            continue
        revisit = Revisit(
            last_seen_on=seen.last_seen_on, days_since_seen=(at.date() - seen.last_seen_on).days
        )
        chosen.append(RevisitCandidate(item=item, revisit=revisit))
    return RevisitItems(tuple(chosen))


def without_templates(revisits: RevisitItems, templates: Collection[str]) -> RevisitItems:
    """The revisits whose premise is none of `templates` (the premises held for fix-it
    checks, which rounds never serve)."""
    return RevisitItems(tuple(c for c in revisits if c.item.template_id not in templates))


def balanced_capacity(items: Iterable[PoolItem]) -> Mapping[ScenarioType, int]:
    """Per module, the templates of each kind these items hold, the smaller of the two: how
    many places of a round a module may hold whatever kinds the drawn split gives them
    (rounds._compose_balanced, for new items and revisits alike). A module offering one
    kind only has none, so where an item comes from never says which kind it is."""
    kinds: dict[tuple[ScenarioType, Verdict], set[str]] = {}
    for item in items:
        kinds.setdefault((item.channel, item.answer), set()).add(item.template_id)
    return MappingProxyType(
        {module: min(len(kinds.get((module, v), ())) for v in Verdict) for module in ScenarioType}
    )


def next_revisit_at(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    premises: Mapping[str, PremiseSeen],
    *,
    after: datetime,
    modules: Collection[ScenarioType],
    in_view: Collection[str],
    enough: Callable[[RevisitItems], bool],
    rules: RevisitRules = DEFAULT_REVISIT_RULES,
) -> datetime | None:
    """The earliest instant after `after` at which revisits_for_learner offers revisits
    that are `enough` (for the caller: enough to start a round), with the pool and the
    learner's lists as they are now; None when that never comes. Time is the rule's only
    condition that changes by itself, and it only ever admits more, so the candidates are
    what the rule offers once everything is due, each from its premise's due time on."""
    everything = revisits_for_learner(
        pool,
        seen_ids,
        premises,
        now=_END_OF_TIME,
        modules=modules,
        in_view=in_view,
        rules=rules,
    )
    due = {c.item.id: revisit_due_at(c.revisit.last_seen_on, rules) for c in everything}
    start = utc(after)
    for moment in sorted({d for d in due.values() if d > start}):
        if enough(RevisitItems(tuple(c for c in everything if due[c.item.id] <= moment))):
            return moment
    return None


_END_OF_TIME = datetime(9000, 1, 1, tzinfo=UTC)  # later than any premise comes due
