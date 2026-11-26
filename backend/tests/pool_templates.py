"""Library templates for the pool items the tests stock.

A pooled item is live only when its template names a catalog entry that admits its
company (standing.item_state): one that names no library entry is withdrawn. So tests that
serve stocked items give each a real template, distinct within a pool, as a fill would.
"""

from functools import cache

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.progression.pool import template_catalog
from phishai.domain.progression.standing import template_companies

DEMO_COPIES = 3  # the most copies of the demo pool any test stocks at once


EASIEST_OF_TIER_1 = 2  # a scenario difficulty of tier 1 (items.tier_for_difficulty)


@cache
def practice_demo_pool() -> tuple[Scenario, ...]:
    """The demo scenarios as the practice pool the service and route tests stock: each at
    tier 1 (a difficulty above 2 lowered to 2), so in every channel one cell holds both
    kinds. A round places items only in cells holding both kinds (docs/progression.md,
    Rounds), and the demo pool's own tiers leave four such places, too few for a round;
    at tier 1 the 15 offer six (two per channel: three of one kind and two of the other)."""
    return tuple(
        s.model_copy(update={"difficulty": min(s.difficulty, EASIEST_OF_TIER_1)})
        for s in load_demo_pool()
    )


def library_templates(verdict: Verdict, channel: ScenarioType) -> list[str]:
    """The class's catalog templates of a channel, in a fixed order."""
    return sorted(template_catalog(verdict, channel))


@cache
def _demo_templates() -> dict[tuple[str, int], str]:
    """Each demo scenario's template for each copy: a catalog template of its class and
    channel that admits its company, none shared by two (scenario, copy) pairs."""
    taken: set[str] = set()
    chosen: dict[tuple[str, int], str] = {}
    for copy in range(DEMO_COPIES):
        for scenario in load_demo_pool():
            assert scenario.organization is not None
            org = scenario.organization.id
            fitting = sorted(
                t
                for t, ids in template_companies(scenario.answer, scenario.type).items()
                if org in ids and t not in taken
            )
            assert fitting, f"no free template admits {org} for {scenario.id}"
            chosen[scenario.id, copy] = fitting[0]
            taken.add(fitting[0])
    return chosen


def demo_template(scenario: Scenario, copy: int = 0) -> str:
    """The template of a demo scenario (or of its copy-th copy) in a stocked pool."""
    return _demo_templates()[scenario.id, copy]
