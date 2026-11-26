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
and practice status (phishai.progression_service). It lives below those modules so each
of them can import it.
"""

from collections.abc import Collection, Mapping, Sequence
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import NewType

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario, plannable
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.pretext_model import MAX_DIFFICULTY, premise_fingerprint
from phishai.domain.pretexts import PRETEXTS, Pretext
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.seeded import SEEDED_PREMISES, UNKNOWN_PREMISE
from phishai.domain.review import REVIEW_RUBRIC, passed_review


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
    # descriptors recorded their company and premise. Or with no publish review passed
    # under the rubric in force (PoolItem.reviewed is not REVIEW_RUBRIC): published before
    # items were reviewed, or under an earlier rubric; the owner's paid, capped review run
    # (seed_practice_pool.py --replace) judges it.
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
    if item.reviewed != REVIEW_RUBRIC:
        return ItemState.UNVERIFIED
    return ItemState.LIVE


def revalidated(item: PoolItem, scenario: Scenario | None) -> PoolItem:
    """The descriptor once its stored scenario is judged under the content rules in force
    (phishai.domain.generation.check_stored_scenario, for its template's entry): its
    company from the scenario, CONTENT_RULES as the rules it was checked under, the rule it
    broke, if any (the publish review's refusal under the rubric in force included), which
    withdraws it (item_state) and frees its template for a replacement, and the rubric of
    the publish review it passed, if any (none: it stays unverified until reviewed). A
    scenario that is gone, is another item's, or names no company fails
    too, so no descriptor holds its template for good. A descriptor with no premise
    (published before it was recorded) gets its entry's premise when dev's pool was seeded
    (seeded_premise), so item_state withdraws it when the entry changed since. Free: no
    model is called."""
    stored = scenario.organization.id if scenario and scenario.organization else None
    rejected = _rejection(item, scenario)
    review = scenario.review if scenario is not None else None
    if rejected is None and review is not None and review.rubric == REVIEW_RUBRIC:
        rejected = review.rejected  # what the publish review refused under the rubric in force
    passed = rejected is None and scenario is not None and passed_review(scenario)
    return item.model_copy(
        update={
            "organization": stored or item.organization,
            "checked": CONTENT_RULES,
            "rejected": rejected,
            "premise": item.premise or seeded_premise(item.template_id),
            "reviewed": REVIEW_RUBRIC if passed else None,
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
    with no premise recorded (published before premises were), or not withdrawn and with no
    passing review recorded under the rubric in force (a review the paid run stored with its
    scenario since is recorded on its descriptor by the next revalidation, which releases
    it)."""
    if item.checked != CONTENT_RULES or item.premise is None:
        return True
    return item.rejected is None and item.reviewed != REVIEW_RUBRIC


def awaits_review(item: PoolItem) -> bool:
    """Judged under the content rules in force and not withdrawn, but with no passing
    review under the rubric in force: what the owner's paid review run judges."""
    return item_state(item) is ItemState.UNVERIFIED and not (
        item.checked != CONTENT_RULES or item.premise is None
    )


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
