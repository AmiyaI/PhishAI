"""Library templates for the pool items the tests stock.

A pooled item is live only when its template names a catalog entry that admits its
company (standing.item_state): one that names no library entry is withdrawn. So tests that
serve stocked items give each a real template, distinct within a pool, as a fill would.
"""

from functools import cache

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import Scenario, ScenarioOrganization, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression.pool import template_catalog
from phishai.domain.progression.standing import template_companies

DEMO_COPIES = 3  # the most copies of the demo pool any test stocks at once
BALANCING_SUFFIX = "-b"  # the copy every practice fixture stocks (practice_scenarios)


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


@cache
def _balancing() -> dict[str, tuple[str, str]]:
    """For each demo scenario, a template of its class and channel no demo copy uses and the
    first company it admits: what its balancing copy is about (practice_scenarios)."""
    taken = set(_demo_templates().values())
    chosen: dict[str, tuple[str, str]] = {}
    for scenario in load_demo_pool():
        free = sorted(
            (t, min(ids))
            for t, ids in template_companies(scenario.answer, scenario.type).items()
            if t not in taken and ids
        )
        assert free, f"no free template for a copy of {scenario.id}"
        chosen[scenario.id] = free[0]
        taken.add(free[0][0])
    return chosen


def practice_scenarios() -> dict[str, Scenario]:
    """The scenarios a practice fixture stocks, by id: the 15 demo scenarios and one copy of
    each (its id ends in BALANCING_SUFFIX; about a company its own template admits,
    practice_template). Rounds are composed per channel and kind (rounds.compose_round: a
    channel offers a place per template of its scarcer kind), and the demo's 3 phishing and
    2 genuine per channel offer 6 places, too few for a round of 8; with the copies, 6 and
    4 per channel offer 12."""
    demo = load_demo_pool()
    copies = []
    for s in demo:
        _, company = _balancing()[s.id]
        copies.append(
            s.model_copy(
                update={
                    "id": f"{s.id}{BALANCING_SUFFIX}",
                    "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
                }
            )
        )
    return {s.id: s for s in (*demo, *copies)}


def practice_template(scenario: Scenario) -> str:
    """The template of a practice fixture's scenario (practice_scenarios)."""
    if scenario.id.endswith(BALANCING_SUFFIX):
        return _balancing()[scenario.id.removesuffix(BALANCING_SUFFIX)][0]
    return demo_template(scenario)
