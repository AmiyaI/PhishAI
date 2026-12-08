"""Whether the library stands behind a pooled item, and which items a learner may be served.

Template ids are stored (pool claims, learners' served sets), so an entry retired, made an
alias or narrowed after its item was published leaves that item in the pool; item_state
says which items the library no longer stands behind (docs/progression.md, Withdrawn
items), and canonical_seen says which templates a learner has met, an alias met standing
for the entry it duplicates.

new_to_learner is the one rule for what a learner may be served as new (and
revisits_for_learner the one rule for what may come back as a spaced revisit, once no round of
new items can be made: docs/progression.md, Spaced revisits), and every path that
picks an item for a learner reads it: rounds (phishai.domain.progression.rounds), the items
held for fix-it checks and their similar and contrast items
(phishai.domain.progression.fixits), readiness and fills (phishai.domain.progression.pool)
and practice status (phishai.progression_service). Supply is the one rule for what a round
can be made of from them (channels that hold both kinds), read by the composer, readiness,
itemsNeeded, fill admission and the filler's choice alike. Counted is the one rule for what
those counts read while a round is open: its places not answered yet count by channel,
never by the kind each holds (counted). All live below those modules so each of them can
import them.
"""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from functools import cache
from itertools import product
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
    # premise's answer) and needs another pool item about another company.
    per_premise: int = 2
    # New answers of each kind a module's history must hold before its premises come back
    # in rounds: two full records. Revisits refresh a record that new items earned; they
    # never stand in for it. A guesser passes the history bar on a short history by luck
    # less often (1 in 48 on 10 of each kind, 1 in 290 on 16), so fewer reach revisits at
    # all. It does not stop one who has passed it (or a learner whose history sits exactly
    # at the bar) from filling a record with revisits whose answers they remember: the
    # owner accepted that (docs/progression.md, The residual risk; pinned by
    # test_revisit_records.py and test_simulate_module_reach.py).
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
    pool holds no descriptor of an item met, so no company can be ruled out) and the last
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
    templateDays) and the pool's descriptors; nothing new is stored. An item the learner
    was served that the pool holds no descriptor of rules nothing out: the premise has no
    known companies, and nothing comes back (fail closed)."""
    by_id = {i.id: i for i in pool}
    items: dict[str, set[str]] = {canonical_template(t): set() for t in seen_templates}
    companies: dict[str, set[str]] = {}
    unknown: set[str] = set()
    for item_id in seen_ids:
        item = by_id.get(item_id)
        if item is None:
            continue  # no descriptor to attribute it by (the pool never drops one)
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
    one: the one rule for what may come back, beside new_to_learner (both apply
    _servable_practice). An item qualifies when it is servable as a new item is (a practice
    item, not withdrawn or unverified, so never an alias's or a retired entry's), of a
    module in `modules` (for a round: those whose history holds at least
    `rules.history_min` new answers of each kind, learner.revisit_modules; for a fix-it
    check with no new pair left, any), and:
    - its premise was met (an alias met counting as its entry), and the item itself was
      never served to them (another item, however they first met the premise: by any of its
      items);
    - it is about a company that no item of the premise they met was about (and when one
      of those names no company, or the pool holds none of them, nothing can be ruled out,
      so none qualifies);
    - the premise was met at most `rules.per_premise` times so far (the first meeting
      included, by any of its items, in rounds or fix-it checks), and last met at least
      `rules.after` before `now`, counted from the end of that UTC date (revisit_due_at);
      a premise with no served day recorded never comes back;
    - it is not `in_view` (templates): a premise whose item is still on one of the
      learner's lists (an open fix-it shows it with its answer; a pending review offers
      it again and shows the answer) is not revisited.
    Which of these a round may take, and when, is the composer's (rounds.compose_revisits:
    channel, then a coin for the kind, then the item); this says only what may come back."""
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


# Later than any premise comes due.
_END_OF_TIME = datetime(9000, 1, 1, tzinfo=UTC)


def revisit_moments(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    premises: Mapping[str, PremiseSeen],
    *,
    after: datetime,
    modules: Collection[ScenarioType],
    in_view: Collection[str],
    rules: RevisitRules = DEFAULT_REVISIT_RULES,
) -> list[datetime]:
    """The instants after `after`, earliest first, at which more revisits come due (each
    premise's due time that the rule would offer once everything is due), with the pool and
    the learner's lists as they are now. Time is the rule's only condition that changes by
    itself and it only ever admits more, so these are the only moments the answer to "can a
    round of revisits be made" can change by time alone; the caller asks it at each (the
    holds for fix-it checks, which also change with time, are the caller's:
    progression_service._next_revisit_at)."""
    everything = revisits_for_learner(
        pool, seen_ids, premises, now=_END_OF_TIME, modules=modules, in_view=in_view, rules=rules
    )
    start = utc(after)
    return sorted(
        {d for c in everything if (d := revisit_due_at(c.revisit.last_seen_on, rules)) > start}
    )


# What a learner sees of an item before answering, and which channels can supply both kinds


def one_per_template(items: Collection[PoolItem]) -> NewItems:
    """One item of each template (and of each id), the smallest id: a round serves at most
    one item of a template, so a template counts once for every reader of the supply
    (composition, readiness, fills)."""
    chosen: dict[str, PoolItem] = {}
    for item in sorted({i.id: i for i in items}.values(), key=lambda i: i.id):
        chosen.setdefault(item.template_id, item)
    return NewItems(tuple(sorted(chosen.values(), key=lambda i: i.id)))


# The places of a learner's open round not answered yet, by channel (Counted.open_places).
type Places = Mapping[ScenarioType, int]
NO_PLACES: Places = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class Counted:
    """What every count a learner can read is computed from: readiness, itemsNeeded,
    freshRoundsLeft and practice status, fill admission, the fill's target and its
    response, the refusals that carry them, and which fix-its hold a check pair
    (docs/progression.md, What an open round shows).

    A round's items are served when it opens, but their kinds are told only as each is
    answered. Counting an unanswered item by its kind would let these counts tell it
    (with eight phishing and eight genuine emails, itemsNeeded read 6, 5 or 4 by the
    round's split). So an unanswered place counts as its channel alone: the item it holds
    is counted as new (`ids` and `templates` leave it out), and the place by what it
    takes, whatever its coin drew, when another round starts over it (the counts say what
    a start would do now): its own item, of a kind not told, so one of each kind in its
    channel; and the pair the fix-it its item then opens holds, one more of each kind
    (`taken`, Supply.less). The pairs already held for fix-its come first, from what the
    places leave after their own items (`open_places`, fixits.holds). An answered item
    counts as met, by the kind its grade showed. So the counts depend on the channels
    shown and the answers given, never on a kind not yet told. They are the fewest the
    learner can have once the round is left, over every way its coins fell: a start the
    counts admit always composes, and the counts are never above what the learner has.

    `ids` and `templates` are never what a round is composed from while a round is open:
    starting one closes the open round first, and composes from what the learner has
    really met (open_places then empty)."""

    ids: frozenset[str]
    templates: frozenset[str]
    open_places: Places = NO_PLACES
    # The (template, UTC date) of every serving still counted (templateDays): the day a
    # spaced revisit's premise was last met is read from these (premises_seen).
    days: frozenset[tuple[str, date]] = frozenset()

    @property
    def taken(self) -> Places:
        return taken_by(self.open_places)


# What an unanswered place takes of each kind in its channel when a round starts over it:
# its own item, of a kind not told, and the pair its item's fix-it then holds (Counted).
PLACE_TAKES = 2


def taken_by(open_places: Places) -> Places:
    """What these unanswered places take of each kind, by channel (Counted.taken)."""
    return MappingProxyType({c: PLACE_TAKES * n for c, n in open_places.items()})


def counted(
    served_ids: Collection[str],
    served_templates: Collection[str],
    unanswered: Collection[PoolItem] = (),
    *,
    served_days: Collection[tuple[str, date]] = (),
    revisiting: Collection[str] = (),
    served_on: date | None = None,
) -> Counted:
    """What the counts read, from what the learner has been served (every template as
    stored) and `unanswered`, the items of the round being read (open, or closed by the
    start being decided) whose kind was not told: their places counted by channel
    alone, each alias met standing for its entry (canonical_seen).

    An unanswered item is counted as it was before the round served it: as new (its
    template not met), or, when it is a spaced revisit (`revisiting`, by id), as still due
    to come back: its premise stays met by the earlier meeting, and the day this round
    served it (`served_on`, in `served_days`) is not recorded, so the premise is as due as
    it was and the counts of revisits never tell the kind of an item the round has not."""
    out_ids = {i.id for i in unanswered}
    out_templates = {i.template_id for i in unanswered if i.id not in set(revisiting)}
    out_days = {(i.template_id, served_on) for i in unanswered if served_on is not None}
    return Counted(
        ids=frozenset(served_ids) - out_ids,
        templates=canonical_seen(set(served_templates) - out_templates),
        open_places=MappingProxyType(dict(Counter(i.channel for i in unanswered))),
        days=frozenset(served_days) - out_days,
    )


@dataclass(frozen=True, slots=True)
class Supply:
    """A learner's new items by channel and kind (`have`, one per template), and how many
    of each kind fills could still add there (`could`). The one rule for what a round can
    be made of, read by the composer (phishai.domain.progression.rounds), readiness,
    itemsNeeded, fill admission and the filler's choice (phishai.domain.progression.pool).

    The channel is all a learner sees of an item before answering that the composer
    chooses by (its difficulty is told only with its answer: docs/progression.md, Rounds).
    A round's places get their channels before their kinds, so a place must be fillable
    whatever its coin draws: a channel holding m places needs at least m new items of
    each kind there. So a channel offers both(channel), the smaller of its two counts, and
    a round of up to `capacity` places can be made. A channel holding one kind offers
    nothing, whatever it holds."""

    have: Mapping[tuple[ScenarioType, Verdict], int]
    could: Mapping[tuple[ScenarioType, Verdict], int] = field(default_factory=dict)

    def both(self, channel: ScenarioType) -> int:
        return max(0, min(self.have.get((channel, v), 0) for v in Verdict))

    @property
    def capacity(self) -> int:
        return sum(self.both(c) for c in ScenarioType)

    def one_sided(self) -> dict[ScenarioType, Verdict]:
        """The channels holding one kind only, with the kind each lacks."""
        return {
            c: next(v for v in Verdict if self.have.get((c, v), 0) <= 0)
            for c in ScenarioType
            if not self.both(c) and any(self.have.get((c, v), 0) > 0 for v in Verdict)
        }

    def in_two_sided_channels(self) -> int:
        """The items of the channels that hold both kinds."""
        return sum(self.have.get((c, v), 0) for c in ScenarioType if self.both(c) for v in Verdict)

    def less(self, places: Places) -> Supply:
        """The supply with each place in `places` taking that many items of each kind in
        its channel (standing.Counted.taken): what the learner is counted as having while
        an open round's places are not answered, whatever kinds they hold. A channel can be
        left owing (a count below zero): the fix-its of a round left unanswered hold their
        pairs before any round is served, so fills there pay that first. Kept, not
        clamped, so a fill counts the same planned (added to this) as published (added,
        then the places taken)."""
        if not places:
            return self
        have = dict(self.have)
        for c, n in places.items():
            for v in Verdict:
                have[c, v] = have.get((c, v), 0) - n
        return Supply(have=have, could=self.could)

    def adding(self, verdict: Verdict, channel: ScenarioType) -> Supply:
        """The supply once one of `could` is written as `verdict` in `channel`."""
        if not self.could.get((channel, verdict)):
            raise ValueError("nothing of that kind can be added in that channel")
        have, could = dict(self.have), dict(self.could)
        have[channel, verdict] = have.get((channel, verdict), 0) + 1
        could[channel, verdict] -= 1
        return Supply(have=have, could=could)

    def _cost(self, channel: ScenarioType, places: int) -> int | None:
        """The fills that give `channel` this many places (one item of each kind behind
        each), None when fills cannot; 0 places cost nothing, even in a channel owing."""
        if not places:
            return 0
        total = 0
        for v in Verdict:
            short = max(0, places - self.have.get((channel, v), 0))
            if short > self.could.get((channel, v), 0):
                return None
            total += short
        return total

    def _most(self, channel: ScenarioType) -> int:
        """The most places `channel` can hold with every fill made."""
        return max(
            0,
            min(self.have.get((channel, v), 0) + self.could.get((channel, v), 0) for v in Verdict),
        )

    def additions(self, places: int) -> int | None:
        """The fewest fills that would let a round of `places` places be made; 0 when one
        can be made now, None when even every fill could not. Exact: every split of the
        places among the three channels is tried (a channel's cost is the items short of
        each kind, so a channel owing items pays them before its first place)."""
        costs = [[self._cost(c, k) for k in range(places + 1)] for c in ScenarioType]
        best: int | None = None
        for split in product(range(places + 1), repeat=len(costs) - 1):
            last = places - sum(split)
            if last < 0:
                continue
            parts = [cost[k] for cost, k in zip(costs, (*split, last), strict=True)]
            if all(part is not None for part in parts):
                total = sum(part for part in parts if part is not None)
                best = total if best is None else min(best, total)
        return best

    def reach(self) -> int:
        """The largest capacity what is had and every fill could give."""
        return sum(self._most(c) for c in ScenarioType)


def supply_of(
    items: Collection[PoolItem],
    could: Mapping[tuple[ScenarioType, Verdict], int] | None = None,
    open_places: Places = NO_PLACES,
) -> Supply:
    """The supply of these new items (one per template) and of what fills could add, with
    the open round's unanswered places taking one of each kind in their channels
    (Counted, Supply.less)."""
    counts = Counter((i.channel, i.answer) for i in one_per_template(items))
    return Supply(have=dict(counts), could=dict(could or {})).less(open_places)
