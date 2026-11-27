"""A round of spaced revisits tells nothing about an item's kind before the answer.

The exact counterpart, for revisits, of test_composition_leaks.py: over random worlds
(pools of premises each met once and stocked with another item about another company, the
learner's lists, tiers) and every kind vector the round could have drawn, nothing a learner
can read while the round is open (what the next round is made of, `itemsNeeded`, the
rounds left, the pairs held for fix-its, what a fill would write or why it is refused)
depends on a kind not yet told, and the items shown are the same whatever the kinds
(docs/progression.md, Can a revisit give the answer away?). The reads are computed as the
service computes them (progression_service._practice_snapshot), from the domain functions
it calls."""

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
ALL = frozenset(ScenarioType)


def _world(rng: Random) -> tuple[list[PoolItem], list[PoolItem]]:
    """A pool of premises (library templates that admit two companies or more) each held
    as two items about other companies, and the first item of each, which the learner met
    on MET_ON."""
    pool: list[PoolItem] = []
    met: list[PoolItem] = []
    for channel in ScenarioType:
        for verdict in Verdict:
            fitting = [
                t
                for t in library_templates(verdict, channel)
                if len(template_companies(verdict, channel)[t]) >= 2
            ]
            for n, template in enumerate(fitting[: rng.choice([0, 3, 5, 8, 12, 16])]):
                first, second = sorted(template_companies(verdict, channel)[template])[:2]
                for k, company in enumerate((first, second)):
                    pool.append(
                        item(
                            f"{channel.value}-{verdict.value}-{n}-{k}",
                            answer=verdict,
                            channel=channel,
                            tier=rng.randint(1, 3),
                            template=template,
                            organization=company,
                        )
                    )
                met.append(pool[-2])
    return pool, met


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
    pool: Sequence[PoolItem],
    met: Sequence[PoolItem],
    shown: Sequence[PoolItem],
    answered: int,
    *,
    tiers: Mapping[ScenarioType, int],
) -> tuple[object, ...]:
    """Every count the learner can read with `answered` of the round's items answered,
    phishing each time (each genuine item answered is a miss with a fix-it of its own)."""
    ids = {i.id for i in met} | {i.id for i in shown}
    templates = {i.template_id for i in met} | {i.template_id for i in shown}
    days = {(i.template_id, MET_ON) for i in met} | {(i.template_id, TODAY) for i in shown}
    misses = [
        fx.open_fix_it(i, cause=fx.FixItCause.WRONG, at=NOW, zone=UTC, verdict=PHISHING)
        for i in shown[:answered]
        if i.answer is LEGITIMATE
    ]
    seen = counted(
        ids,
        templates,
        shown[answered:],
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
            revisits_ready=nxt.value == "revisits",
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


def test_nothing_read_while_a_round_of_revisits_is_open_depends_on_a_kind_not_yet_told(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """Exact, over random worlds and every kind vector of the round: before any answer
    every count, hold and fill decision reads the same whatever the vector, and after each
    answer the same for every vector agreeing on the answers so far; so does the item each
    answered place holds."""
    rng = Random(31)
    checked = 0
    for case in range(10):
        pool, met = _world(rng)
        tiers = {c: rng.randint(1, 3) for c in ScenarioType}
        due = _due(
            pool,
            {i.id for i in met},
            {i.template_id for i in met},
            {(i.template_id, MET_ON) for i in met},
            frozenset(),
        )
        seen: dict[tuple[int, tuple[Verdict, ...]], object] = {}
        for vector in product([PHISHING, LEGITIMATE], repeat=SIZE):
            forced_kinds(list(vector))
            shown = compose_revisits(due, weak_categories=(), tiers=tiers, rng=Random(case)).items
            if not shown:
                break
            if len(shown) < SIZE and vector[len(shown) :] != (PHISHING,) * (SIZE - len(shown)):
                continue  # the same round as the vector ending in phishing
            for k in range(len(shown) + 1):
                read = (_reads(pool, met, shown, k, tiers=tiers), shown[:k])
                key = (k, tuple(i.answer for i in shown[:k]))
                assert seen.setdefault(key, read) == read, (case, k, vector)
        checked += len(seen) > 1
    assert checked >= 5
