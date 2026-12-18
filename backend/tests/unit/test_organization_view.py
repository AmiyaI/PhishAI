"""The company each scenario carries in the API, and why showing it gives nothing away.

Every scenario the API returns has an `organization` (id, name, logo, color) so the site
can draw the company's logo and colours. It is resolved from organizations.py by id and
from nothing else, so a phishing scenario that impersonates a company and a legitimate
one from it carry the same object: telling them apart is still the learner's job.

tests/fixtures/organizations.json is that object for every organization, with the
simple-icons version the slugs were checked against. The site's tests read it to check
that every slug has an icon in the installed package, that the site's icon map has
exactly these slugs, and that every brand colour gets readable text and logo grounds.
Run with UPDATE_FIXTURES=1 to rewrite it after a deliberate change to organizations.py.
"""

import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import (
    EmailContent,
    IndicatorCategory,
    OrganizationView,
    RedFlag,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS, SIMPLE_ICONS_VERSION, Organization
from tests.contract.openapi import validate_schema

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "organizations.json"


def _fixture() -> dict[str, Any]:
    return {
        "simpleIcons": SIMPLE_ICONS_VERSION,
        "organizations": [OrganizationView.of(o).model_dump(mode="json") for o in ORGANIZATIONS],
    }


def test_the_fixture_the_site_reads_is_organizations_py() -> None:
    built = _fixture()
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(FIXTURE.read_text()) == built


@pytest.mark.parametrize("org", ORGANIZATIONS, ids=lambda o: o.id)
def test_every_organization_validates_against_the_contract(org: Organization) -> None:
    dumped = OrganizationView.of(org).model_dump(mode="json", exclude_none=True)
    validate_schema("/components/schemas/Organization", dumped)
    assert dumped["logo"] == org.slug  # null stays null: the site shows a wordmark


def _scenario(org: Organization, verdict: Verdict) -> Scenario:
    phishing = verdict is Verdict.PHISHING
    host = f"{org.brand_token}-account-check.test" if phishing else org.primary_domain
    content = EmailContent(
        from_name=f"{org.name} Support",
        from_address=f"support@{host}",
        subject="About your account",
        body="Please review the recent activity on your account.",
    )
    flags = (RedFlag(category=IndicatorCategory.LOOKALIKE_DOMAIN, evidence=host),)
    return Scenario(
        id=f"case-{org.id}-{verdict.value}",
        type=ScenarioType.EMAIL,
        difficulty=2,
        content=content,
        answer=verdict,
        red_flags=flags if phishing else (),
        explanation="x",
        organization=ScenarioOrganization.of(org),
    )


@pytest.mark.parametrize("org", ORGANIZATIONS, ids=lambda o: o.id)
def test_the_organization_is_the_same_for_phishing_and_legitimate(org: Organization) -> None:
    phishing = _scenario(org, Verdict.PHISHING).view().model_dump(mode="json")
    legitimate = _scenario(org, Verdict.LEGITIMATE).view().model_dump(mode="json")
    assert phishing["organization"] == legitimate["organization"]
    # Nothing about the answer travels with it.
    assert set(phishing["organization"]) == {"id", "name", "logo", "color"}


def test_demo_scenarios_about_one_company_carry_the_same_organization() -> None:
    shown: dict[str, list[tuple[Verdict, dict[str, Any]]]] = defaultdict(list)
    for scenario in load_demo_pool():
        view = scenario.view().model_dump(mode="json")
        shown[view["organization"]["id"]].append((scenario.answer, view["organization"]))
    # Apple and Google each appear in two channels of the pool.
    assert any(len(views) > 1 for views in shown.values())
    for org_id, views in shown.items():
        assert len({json.dumps(o, sort_keys=True) for _, o in views}) == 1, org_id
