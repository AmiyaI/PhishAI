import re

import pytest

from phishai.domain.analyzer.urls import registrable_domain
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.organization_facts import FACTS, OWN_BUSINESS, OWN_BUSINESS_CAPABILITIES
from phishai.domain.organizations import (
    ORGANIZATIONS,
    ORGANIZATIONS_BY_ID,
    Capability,
    Organization,
    Sector,
)
from phishai.domain.pretexts import (
    AREA_CODES,
    ATTACKER_LOCAL_PARTS,
    FAMILY_NAMES,
    GIVEN_NAMES,
    LEGITIMATE_LOCAL_PARTS,
    PRETEXTS,
    channel_organizations,
)

# Free mailbox domains: an address there says nothing about who sent it.
FREE_MAILBOXES = {"gmail.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "yahoo.com"}


def test_the_list_is_large_and_spread_across_sectors() -> None:
    assert len(ORGANIZATIONS) >= 40
    per_sector = {s: [o for o in ORGANIZATIONS if o.sector is s] for s in Sector}
    assert all(per_sector.values()), [s for s, orgs in per_sector.items() if not orgs]


def test_ids_and_names_are_unique() -> None:
    assert len(ORGANIZATIONS_BY_ID) == len(ORGANIZATIONS)
    names = [n.casefold() for o in ORGANIZATIONS for n in o.names]
    assert len(names) == len(set(names))


def test_most_organizations_have_a_logo() -> None:
    with_logo = [o for o in ORGANIZATIONS if o.slug is not None]
    assert len(with_logo) / len(ORGANIZATIONS) >= 0.9
    assert all(o.slug == o.id for o in with_logo)


@pytest.mark.parametrize("org", ORGANIZATIONS, ids=lambda o: o.id)
def test_each_organization_is_well_formed(org: Organization) -> None:
    assert re.fullmatch(r"[a-z0-9]+", org.id)
    assert re.fullmatch(r"[0-9A-F]{6}", org.color)
    for domain in org.domains:
        assert domain == domain.lower()
        assert registrable_domain(domain) == domain  # a registrable domain, no subdomain
        assert domain not in FREE_MAILBOXES
    assert org.primary_domain == org.domains[0]


def test_no_two_organizations_share_a_domain() -> None:
    domains = [d for o in ORGANIZATIONS for d in o.domains]
    assert len(domains) == len(set(domains))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"id": "Pay Pal"}, "Simple Icons slug"),
        ({"slug": "other"}, "Simple Icons slug"),
        ({"color": "#003087"}, "colour"),
        ({"domains": ()}, "domain"),
    ],
)
def test_malformed_entries_are_refused(changes: dict[str, object], message: str) -> None:
    fields: dict[str, object] = {
        "id": "paypal",
        "name": "PayPal",
        "sector": Sector.PAYMENT,
        "domains": ("paypal.com",),
        "slug": "paypal",
        "color": "003087",
    }
    with pytest.raises(ValueError, match=message):
        Organization(**(fields | changes))  # type: ignore[arg-type]


def test_identity_pools_are_varied_and_safe() -> None:
    assert len(set(GIVEN_NAMES)) == len(GIVEN_NAMES) >= 20
    assert len(set(FAMILY_NAMES)) == len(FAMILY_NAMES) >= 20
    assert not set(LEGITIMATE_LOCAL_PARTS) & set(ATTACKER_LOCAL_PARTS)
    assert all(re.fullmatch(r"[a-z.-]+", p) for p in LEGITIMATE_LOCAL_PARTS + ATTACKER_LOCAL_PARTS)
    assert all(200 <= a <= 999 for a in AREA_CODES)


def test_pretexts_are_distinct() -> None:
    assert len(PRETEXTS) >= 150
    assert len({p.story for p in PRETEXTS}) == len(PRETEXTS)
    assert len({p.id for p in PRETEXTS}) == len(PRETEXTS)


@pytest.mark.parametrize("org", channel_organizations(ScenarioType.VOICE), ids=lambda o: o.id)
def test_legitimate_calls_have_more_than_one_story(org: Organization) -> None:
    stories = [
        p
        for p in PRETEXTS
        if p.verdict is Verdict.LEGITIMATE
        and p.scenario_type is ScenarioType.VOICE
        and p.live
        and p.fits(org)
    ]
    assert len(stories) >= 2, org.id


def test_brand_tokens_are_plain_domain_labels() -> None:
    for org in ORGANIZATIONS:
        assert re.fullmatch(r"[a-z0-9]+", org.brand_token), org.id
    assert ORGANIZATIONS_BY_ID["atandt"].brand_token == "att"
    assert ORGANIZATIONS_BY_ID["paypal"].brand_token == "paypal"


# What each company really offers or does (organization_facts)


def test_every_capability_of_a_company_names_where_it_was_confirmed() -> None:
    assert set(FACTS) == {o.id for o in ORGANIZATIONS if o.capabilities}
    for org in ORGANIZATIONS:
        sources = FACTS.get(org.id, {})
        assert org.capabilities == frozenset(sources), org.id
        for capability, source in sources.items():
            if source == OWN_BUSINESS:
                assert capability in OWN_BUSINESS_CAPABILITIES, (org.id, capability)
            else:
                assert source.startswith("https://"), (org.id, capability)


def test_security_features_and_calls_always_rest_on_a_page() -> None:
    page_only = {
        Capability.TWO_STEP,
        Capability.AUTHENTICATOR_APP,
        Capability.PASSKEYS,
        Capability.SUPPORT_CALLBACK,
        Capability.FRAUD_ALERT_CALLS,
        Capability.VOICE_CODE_CALLS,
    }
    assert not page_only & OWN_BUSINESS_CAPABILITIES


def test_a_status_page_is_on_one_of_the_companys_own_domains() -> None:
    # A genuine email links only to the company's listed domains, so a status page on
    # another domain (githubstatus.com) cannot be the one the premise points to.
    for org in ORGANIZATIONS:
        if Capability.STATUS_PAGE in org.capabilities:
            host = FACTS[org.id][Capability.STATUS_PAGE].split("/")[2]
            assert registrable_domain(host) in org.domains, org.id


def test_the_reviewed_company_facts() -> None:
    google = ORGANIZATIONS_BY_ID["google"]
    assert Capability.FRAUD_ALERT_CALLS not in google.capabilities
    assert Capability.STORE_APPOINTMENTS not in ORGANIZATIONS_BY_ID["etsy"].capabilities
    assert Capability.CLOUD_STORAGE not in ORGANIZATIONS_BY_ID["okta"].capabilities
    assert Capability.BOOKINGS not in ORGANIZATIONS_BY_ID["doordash"].capabilities
    assert Capability.MARKETPLACE_SALES not in ORGANIZATIONS_BY_ID["robinhood"].capabilities
    assert Capability.REWARDS_POINTS not in ORGANIZATIONS_BY_ID["airbnb"].capabilities
