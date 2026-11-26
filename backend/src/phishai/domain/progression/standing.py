"""Whether the library stands behind a pooled item, and which items a learner may be served.

Template ids are stored (pool claims, learners' served sets), so an entry retired, made an
alias or narrowed after its item was published leaves that item in the pool; item_state
says which items the library no longer stands behind (docs/progression.md, Withdrawn
items), and canonical_seen says which templates a learner has met, an alias met standing
for the entry it duplicates.

new_to_learner is the one rule for what a learner may be served as new, and every path that
picks an item for a learner reads it: rounds (phishai.domain.progression.rounds), the items
held for fix-it checks and their similar and contrast items
(phishai.domain.progression.fixits), readiness and fills (phishai.domain.progression.pool)
and practice status (phishai.progression_service). Supply is the one rule for what a round
can be made of from them (cells that hold both kinds), read by the composer, readiness,
itemsNeeded, fill admission and the filler's choice alike. Both live below those modules
so each of them can import them.
"""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import NamedTuple, NewType

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario, plannable
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.pretext_model import MAX_DIFFICULTY, premise_fingerprint
from phishai.domain.pretexts import PRETEXTS, Pretext
from phishai.domain.progression.items import ItemUse, PoolItem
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
            if i.use is ItemUse.PRACTICE
            and i.id not in seen_ids
            and i.template_id not in met
            and not withdrawn(i)
        )
    )


# What a learner sees of an item before answering, and which cells can supply both kinds


class Cell(NamedTuple):
    """What the composer chooses an item by that a learner sees before answering: its
    channel and its difficulty tier (the site's Hard tag is tier 3). A round chooses every
    place's cell first and only then, by a fair coin of its own, the place's kind, so a
    cell, and anything that follows from the cells (a round's size, its channel mix, its
    order), says nothing about any item's answer (docs/progression.md, Rounds: nothing
    seen before answering tells the answer)."""

    channel: ScenarioType
    tier: int


def cell_of(item: PoolItem) -> Cell:
    return Cell(item.channel, item.tier)


class Potential(NamedTuple):
    """An item that could still join a learner's new items: a fill in progress (its one
    tier) or a template still to be generated (every tier its entry reaches)."""

    verdict: Verdict
    channel: ScenarioType
    tiers: frozenset[int]


def one_per_template(items: Collection[PoolItem]) -> NewItems:
    """One item of each template (and of each id), the smallest id: a round serves at most
    one item of a template, so a template counts once, in one cell, for every reader of
    the supply (composition, readiness, fills)."""
    chosen: dict[str, PoolItem] = {}
    for item in sorted({i.id: i for i in items}.values(), key=lambda i: i.id):
        chosen.setdefault(item.template_id, item)
    return NewItems(tuple(sorted(chosen.values(), key=lambda i: i.id)))


_UNBOUNDED = 1 << 30


@dataclass(frozen=True, slots=True)
class Supply:
    """A learner's new items by cell and kind (`have`, one per template), and what could
    still be added (`could`). The one rule for whether a round can be made, read by the
    composer (phishai.domain.progression.rounds), readiness, itemsNeeded, fill admission
    and the filler's choice (phishai.domain.progression.pool).

    A round's places get their cells before their kinds, so a place must be fillable
    whatever its coin draws: a cell holding m places needs at least m items of each kind
    (m phishing draws need m phishing items, m genuine draws m genuine ones). So a cell
    offers both(cell), the smaller of its two counts, and a round of up to `capacity`
    places, the sum over cells, can be made. A cell holding one kind offers nothing,
    whatever it holds."""

    have: Mapping[tuple[Cell, Verdict], int]
    could: Mapping[Potential, int] = field(default_factory=dict)

    def both(self, cell: Cell) -> int:
        return min(self.have.get((cell, v), 0) for v in Verdict)

    @property
    def cells(self) -> frozenset[Cell]:
        return frozenset(cell for cell, verdict in self.have if self.have[cell, verdict])

    @property
    def capacity(self) -> int:
        return sum(self.both(cell) for cell in self.cells)

    def one_sided(self) -> dict[Cell, Verdict]:
        """The cells holding one kind only, with the kind each lacks."""
        return {
            cell: next(v for v in Verdict if not self.have.get((cell, v)))
            for cell in self.cells
            if not self.both(cell)
        }

    def in_two_sided_cells(self) -> int:
        """The items of the cells that hold both kinds."""
        return sum(
            self.have.get((cell, v), 0) for cell in self.cells if self.both(cell) for v in Verdict
        )

    def fitting(self, verdict: Verdict, cell: Cell) -> list[Potential]:
        """The potentials of `could` that can stand in `cell` as `verdict`, in a fixed
        order."""
        return sorted(
            (
                p
                for p, n in self.could.items()
                if n and p.verdict is verdict and p.channel is cell.channel and cell.tier in p.tiers
            ),
            key=lambda p: (len(p.tiers), sorted(p.tiers)),
        )

    def adding(self, verdict: Verdict, cell: Cell, taken: Potential) -> Supply:
        """The supply once `taken`, one of `could`, is written as `verdict` in `cell`."""
        if taken not in self.fitting(verdict, cell):
            raise ValueError("the potential cannot stand in that cell")
        have = dict(self.have)
        have[cell, verdict] = have.get((cell, verdict), 0) + 1
        could = dict(self.could)
        could[taken] -= 1
        return Supply(have=have, could=could)

    def additions(self, places: int, within: Collection[Cell] | None = None) -> int | None:
        """The fewest items from `could` that would let a round of `places` places be made
        in the cells `within` (every cell when None); 0 when one can be made now, None
        when even every item of `could` would not do. Exact: a min-cost flow of pairs (a
        phishing and a genuine unit standing in a common cell; an item `have` holds costs
        nothing, an item of `could` one)."""
        pairs, cost = _pair_flow(self, within, places)
        return cost if pairs >= places else None

    def reach(self, within: Collection[Cell] | None = None) -> int:
        """The largest capacity `have` and all of `could` together can give."""
        return _pair_flow(self, within, _UNBOUNDED)[0]


def supply_of(items: Collection[PoolItem], could: Mapping[Potential, int] | None = None) -> Supply:
    """The supply of these new items (one per template) and of what could be added."""
    counts = Counter((cell_of(i), i.answer) for i in one_per_template(items))
    return Supply(have=dict(counts), could=dict(could or {}))


class _Group(NamedTuple):
    """Interchangeable units of one kind: the items of a cell, or potentials alike."""

    channel: ScenarioType
    tiers: frozenset[int]
    units: int
    cost: int


def _groups(supply: Supply, allowed: frozenset[Cell] | None) -> dict[Verdict, list[_Group]]:
    groups: dict[Verdict, list[_Group]] = {v: [] for v in Verdict}
    for (cell, verdict), n in supply.have.items():
        if n and (allowed is None or cell in allowed):
            groups[verdict].append(_Group(cell.channel, frozenset({cell.tier}), n, 0))
    for p, n in supply.could.items():
        tiers = frozenset(t for t in p.tiers if allowed is None or Cell(p.channel, t) in allowed)
        if n and tiers:
            groups[p.verdict].append(_Group(p.channel, tiers, n, 1))
    return groups


# A residual network: per node, its edges as [to, capacity, cost, index of the reverse edge].
_Graph = list[list[list[int]]]
_SOURCE, _SINK = 0, 1


def _network(supply: Supply, within: Collection[Cell] | None) -> _Graph:
    """Source to each phishing group, each genuine group to the sink (capacity: the
    group's units), and a phishing group to a genuine group when they can share a cell
    (cost: the potentials a pair of them uses)."""
    groups = _groups(supply, None if within is None else frozenset(within))
    left, right = groups[Verdict.PHISHING], groups[Verdict.LEGITIMATE]
    graph: _Graph = [[] for _ in range(2 + len(left) + len(right))]

    def edge(a: int, b: int, cap: int, cost: int) -> None:
        graph[a].append([b, cap, cost, len(graph[b])])
        graph[b].append([a, 0, -cost, len(graph[a]) - 1])

    for i, g in enumerate(left):
        edge(_SOURCE, 2 + i, g.units, 0)
    for j, g in enumerate(right):
        edge(2 + len(left) + j, _SINK, g.units, 0)
    for i, p in enumerate(left):
        for j, q in enumerate(right):
            if p.channel is q.channel and p.tiers & q.tiers:
                edge(2 + i, 2 + len(left) + j, _UNBOUNDED, p.cost + q.cost)
    return graph


def _cheapest_path(graph: _Graph) -> tuple[int, list[tuple[int, int]]] | None:
    """The cheapest source-to-sink path with room left, as (cost, its edges), by
    Bellman-Ford (residual costs can be negative); None when there is none."""
    dist = [_UNBOUNDED] * len(graph)
    back: list[tuple[int, int] | None] = [None] * len(graph)
    dist[_SOURCE] = 0
    for _ in range(len(graph)):
        changed = False
        for a, edges in enumerate(graph):
            for k, (b, cap, c, _) in enumerate(edges):
                if dist[a] < _UNBOUNDED and cap > 0 and dist[a] + c < dist[b]:
                    dist[b], back[b], changed = dist[a] + c, (a, k), True
        if not changed:
            break
    if dist[_SINK] == _UNBOUNDED:
        return None
    path, node = [], _SINK
    while (step := back[node]) is not None:
        path.append(step)
        node = step[0]
    return dist[_SINK], path


def _pair_flow(supply: Supply, within: Collection[Cell] | None, limit: int) -> tuple[int, int]:
    """(pairs, cost): the most pairs up to `limit`, at the least cost, by successive
    shortest paths on a network of groups (a few dozen nodes, so a read stays cheap)."""
    graph = _network(supply, within)
    pairs = cost = 0
    while pairs < limit and (found := _cheapest_path(graph)) is not None:
        price, path = found
        push = min(limit - pairs, *(graph[a][k][1] for a, k in path))
        for a, k in path:
            graph[a][k][1] -= push
            b, _, _, reverse = graph[a][k]
            graph[b][reverse][1] += push
        pairs += push
        cost += push * price
    return pairs, cost
