"""A round of spaced revisits tells nothing about an item's kind by its metadata.

Metadata secrecy only: when and where a returning item appears, its channel, the counts the
API reports. A learner who recognises the story and remembers its verdict knows the answer,
by design, and nothing here claims otherwise.

The exact counterpart, for revisits, of test_composition_leaks.py: over random worlds (the
whole library met, each premise held as two items about other companies, a random share of
the premises of each channel and kind due to come back) and every kind vector the round
could have drawn, nothing a learner can read while the round is open (what the next round
is made of, `itemsNeeded`, the rounds left, the pairs held for fix-its, what a fill would
write or why it is refused) depends on a kind not yet told, and the items shown are the same
whatever the kinds (docs/progression.md, Can a revisit give the answer away?). The reads are
computed as the service computes them (progression_service._practice_snapshot), from the
domain functions it calls."""

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from itertools import product
from random import Random

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.pool import (
    FillInProgressError,
    NextRound,
    OutOfPracticeError,
    PoolAlreadySufficientError,
    fill_target,
    fresh_rounds_left,
    items_needed,
    next_round,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_revisits
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    RevisitItems,
    counted,
    new_to_learner,
    premises_seen,
    revisits_for_learner,
    taken_by,
    template_companies,
    without_templates,
)
from tests.pool_templates import library_templates

from .factories import LEGITIMATE, PHISHING, item
from .test_composition_leaks import _held_ids, forced_kinds

__all__ = ["forced_kinds"]  # the fixture, shared with test_composition_leaks

SIZE = DEFAULT_ROUND_RULES.size
MET_ON = date(2026, 10, 1)
NOW = datetime(2026, 10, 2, tzinfo=UTC) + DEFAULT_REVISIT_RULES.after + timedelta(days=3)
TODAY = NOW.date()
RECENT = TODAY - timedelta(days=2)  # met too lately to be due
ALL = frozenset(ScenarioType)


class World:
    """The whole library met once (each premise by its first item), the pool holding each
    premise a second time about another company where its entry admits one, and a share of
    each channel's and kind's premises met long enough ago to be due."""

    def __init__(self, pool: list[PoolItem], met: list[PoolItem], days: dict[str, date]) -> None:
        self.pool, self.met, self.days = pool, met, days

    def met_days(self) -> set[tuple[str, date]]:
        return {(i.template_id, self.days[i.template_id]) for i in self.met}


def _world(rng: Random, shares: Sequence[int] = (0, 3, 4, 5, 6, 7, 8)) -> World:
    pool: list[PoolItem] = []
    met: list[PoolItem] = []
    days: dict[str, date] = {}
    for channel in ScenarioType:
        for verdict in Verdict:
            due = rng.choice(shares)
            made_due = 0
            for template in library_templates(verdict, channel):
                companies = sorted(template_companies(verdict, channel)[template])
                first = item(
                    f"{template}-0",
                    answer=verdict,
                    channel=channel,
                    tier=rng.randint(1, 3),
                    template=template,
                    organization=companies[0],
                )
                pool.append(first)
                met.append(first)
                days[template] = RECENT
                if len(companies) > 1:
                    pool.append(
                        first.model_copy(
                            update={"id": f"{template}-1", "organization": companies[1]}
                        )
                    )
                    if made_due < due:
                        made_due += 1
                        days[template] = MET_ON
    return World(pool, met, days)


def _due(
    pool: Sequence[PoolItem],
    ids: set[str],
    templates: set[str],
    days: set[tuple[str, date]],
    in_view: frozenset[str],
) -> RevisitItems:
    premises = premises_seen(pool, ids, templates, days)
    return revisits_for_learner(list(pool), ids, premises, now=NOW, modules=ALL, in_view=in_view)


def _reads(
    world: World,
    shown: Sequence[PoolItem],
    answered: int,
    *,
    tiers: Mapping[ScenarioType, int],
    by_kind: bool = False,
) -> tuple[object, ...]:
    """Every count the learner can read with `answered` of the round's items answered,
    phishing each time (each genuine item answered is a miss with a fix-it of its own).
    `by_kind` reads the round with every served item counted met, by the kind it holds, as
    no count may."""
    pool = world.pool
    ids = {i.id for i in world.met} | {i.id for i in shown}
    templates = {i.template_id for i in world.met}
    days = world.met_days() | {(i.template_id, TODAY) for i in shown}
    misses = [
        fx.open_fix_it(i, cause=fx.FixItCause.WRONG, at=NOW, zone=UTC, verdict=PHISHING)
        for i in shown[:answered]
        if i.answer is LEGITIMATE
    ]
    seen = counted(
        ids,
        templates,
        () if by_kind else shown[answered:],
        served_days=days,
        revisiting={i.id for i in shown},
        served_on=TODAY,
    )
    in_view = ln.templates_in_view(ln.LearnerState(fix_its=tuple(misses)), {i.id: i for i in pool})
    everything = _due(pool, set(seen.ids), set(seen.templates), set(seen.days), in_view)
    held = fx.holds(
        misses,
        new_to_learner(pool, seen.ids, seen.templates),
        tiers,
        seen.open_places,
        returning=_due(pool, set(seen.ids), set(seen.templates), set(seen.days), frozenset()),
    )
    held_ids, held_templates = _held_ids(held)
    back = without_templates(everything, held_templates)
    seen_ids, seen_templates = seen.ids | held_ids, seen.templates | held_templates
    places = taken_by(seen.open_places)
    nxt = next_round(pool, (), seen_ids, seen_templates, revisits=back, open_places=places)
    try:
        target: object = fill_target(
            pool,
            seen_ids=seen_ids,
            seen_templates=seen_templates,
            tiers=tiers,
            rng=Random(0),
            open_places=places,
            revisits_ready=nxt is NextRound.REVISITS,
        )
    except (OutOfPracticeError, PoolAlreadySufficientError, FillInProgressError) as error:
        target = type(error).__name__
    return (
        nxt,
        items_needed(pool, seen_ids, seen_templates, open_places=places),
        fresh_rounds_left(pool, (), seen_ids, seen_templates, open_places=places),
        tuple(sorted(held)),
        target,
    )


def _round(world: World, tiers: Mapping[ScenarioType, int], seed: int) -> tuple[PoolItem, ...]:
    due = _due(
        world.pool,
        {i.id for i in world.met},
        {i.template_id for i in world.met},
        world.met_days(),
        frozenset(),
    )
    return compose_revisits(due, weak_categories=(), tiers=tiers, rng=Random(seed)).items


def test_nothing_read_while_a_round_of_revisits_is_open_depends_on_a_kind_not_yet_told(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """Exact, over random worlds and every kind vector of the round: before any answer
    every count, hold and fill decision reads the same whatever the vector, and after each
    answer the same for every vector agreeing on the answers so far; so does the item each
    answered place holds."""
    rng = Random(31)
    checked = 0
    for case in range(5):
        world = _world(rng)
        tiers = {c: rng.randint(1, 3) for c in ScenarioType}
        seen: dict[tuple[int, tuple[Verdict, ...]], object] = {}
        for vector in product([PHISHING, LEGITIMATE], repeat=SIZE):
            forced_kinds(list(vector))
            shown = _round(world, tiers, case)
            if not shown:
                break
            if len(shown) < SIZE and vector[len(shown) :] != (PHISHING,) * (SIZE - len(shown)):
                continue  # the same round as the vector ending in phishing
            for k in range(len(shown) + 1):
                read = (_reads(world, shown, k, tiers=tiers), shown[:k])
                key = (k, tuple(i.answer for i in shown[:k]))
                assert seen.setdefault(key, read) == read, (case, k, vector)
        checked += len(seen) > 1
    assert checked >= 3


def test_reading_the_round_by_kind_would_tell_it(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """The test above can fail: the same reads with every served item counted met by its
    kind differ between kind vectors of the same round."""
    rng = Random(31)
    for case in range(12):
        world = _world(rng, (4, 5, 6))
        tiers = {c: rng.randint(1, 3) for c in ScenarioType}
        first: object = None
        for vector in product([PHISHING, LEGITIMATE], repeat=SIZE):
            forced_kinds(list(vector))
            shown = _round(world, tiers, case)
            if len(shown) < SIZE:
                break
            read = _reads(world, shown, 0, tiers=tiers, by_kind=True)
            first = first or read
            if read != first:
                return
    raise AssertionError("reading the round by kind told nothing, so the test above proves nothing")
