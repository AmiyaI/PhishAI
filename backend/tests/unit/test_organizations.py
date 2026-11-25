import re

import pytest

from phishai.domain.analyzer.urls import registrable_domain
from phishai.domain.call_statements import CALL_STATEMENTS, says_never_calls
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.organization_facts import FACTS, OWN_BUSINESS, OWN_BUSINESS_CAPABILITIES
from phishai.domain.organizations import (
    ORGANIZATIONS,
    ORGANIZATIONS_BY_ID,
    Capability,
    Organization,
    Purpose,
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


# A genuine call is one the company places (a bank's fraud alert) or one it takes: at a line
# it publishes, or as a call back the customer asks for.
_CALLS = {Capability.PHONE_SUPPORT, Capability.SUPPORT_CALLBACK, Capability.FRAUD_ALERT_CALLS}


def test_every_company_that_takes_or_places_calls_plays_the_voice_channel() -> None:
    """Not circular: a company confirmed to take or place calls (organization_facts) must
    have enough genuine calls to play the channel, and no other company may play it; so a
    fact or an entry lost by mistake fails here as well as against the pinned list
    (tests/unit/test_pretext_library.py, PLAYS)."""
    # A company whose own words say it never phones plays no genuine call, only the lane.
    calling = {
        o.id for o in ORGANIZATIONS if o.capabilities & _CALLS and not says_never_calls(o.id)
    }
    assert {o.id for o in channel_organizations(ScenarioType.VOICE)} == calling
    for org_id in calling:
        genuine = [
            p
            for p in PRETEXTS
            if p.live
            and p.verdict is Verdict.LEGITIMATE
            and p.scenario_type is ScenarioType.VOICE
            and p.fits(ORGANIZATIONS_BY_ID[org_id])
        ]
        assert len(genuine) >= 3, org_id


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


def test_every_fact_is_on_the_companys_own_pages() -> None:
    """Each page a fact cites is on the company's own domains, or on a host its
    organization data names for that (Organization.services: YouTube's help on
    support.google.com, Instagram's account pages on www.meta.com, Amazon's news on
    www.aboutamazon.com). A status page must be on the company's own domains: a genuine
    email links only there, so one on another domain (githubstatus.com) cannot be the one
    the premise points to."""
    for org in ORGANIZATIONS:
        related = {s.host for s in org.services}
        for capability, source in FACTS.get(org.id, {}).items():
            if source == OWN_BUSINESS:
                continue
            host = source.split("/")[2]
            assert registrable_domain(host) in org.domains or host in related, (org.id, host)
            if capability is Capability.STATUS_PAGE:
                assert registrable_domain(host) in org.domains, org.id
    for org_id, statement in CALL_STATEMENTS.items():
        org = ORGANIZATIONS_BY_ID[org_id]
        host = statement.source.split("/")[2]
        assert registrable_domain(host) in org.domains, org_id


def test_where_a_purpose_lives_off_the_companys_domains() -> None:
    """YouTube signs in with a Google Account; Apple's files open on iCloud.com, whose
    mailboxes are anyone's, so only that host is Apple's and never as a sender."""
    youtube, apple = ORGANIZATIONS_BY_ID["youtube"], ORGANIZATIONS_BY_ID["apple"]
    account = youtube.service(Purpose.ACCOUNT)
    assert account is not None
    assert account.host == "accounts.google.com"
    assert not account.sends_email
    files = apple.service(Purpose.FILES)
    assert files is not None
    assert files.host == "www.icloud.com"
    assert not files.sends_email
    assert "icloud.com" not in apple.domains
    # Every host is on a domain its company or a parent owns, and is an exact host.
    for org in ORGANIZATIONS:
        for service in org.services:
            assert service.host.count(".") >= 2 or service.host == registrable_domain(service.host)
            assert service.source.startswith("https://"), org.id
    with pytest.raises(ValueError, match="one host per purpose"):
        Organization(
            "youtube",
            "YouTube",
            Sector.STREAMING,
            ("youtube.com",),
            "youtube",
            "FF0000",
            services=(account, account),
        )


def test_the_reviewed_company_facts() -> None:
    def has(org_id: str, capability: Capability) -> bool:
        return capability in ORGANIZATIONS_BY_ID[org_id].capabilities

    # An emailed sign-in code is not a code that verifies an address or recovers an account:
    # Apple sends sign-in codes to a trusted device, by text or by call; UPS, AT&T and
    # WhatsApp email a code only to verify an address; Google's page was about recovery.
    for org_id in ("apple", "ups", "atandt", "whatsapp", "google", "doordash", "ticketmaster"):
        assert not has(org_id, Capability.EMAIL_SIGNIN_CODES), org_id
    for org_id in ("ups", "atandt", "whatsapp", "doordash", "ticketmaster"):
        assert has(org_id, Capability.EMAIL_VERIFICATION_CODES), org_id
    # Apple verifies an address by an emailed link (its pages 102409 and 102529 mention no
    # code), so no emailed address code.
    assert not has("apple", Capability.EMAIL_VERIFICATION_CODES)
    # Spotify offers a message form, not a chat; Apple's call back page was about
    # accessibility only; Microsoft's devices rest on its device page, not its repairs page.
    assert not has("spotify", Capability.LIVE_CHAT)
    assert not has("apple", Capability.SUPPORT_CALLBACK)
    assert "surface" in FACTS["microsoft"][Capability.DEVICE_MAKER]
    assert has("microsoft", Capability.DEVICE_REPAIR)
    # A delivery photo only where the company says it takes one (not USPS).
    assert {o.id for o in ORGANIZATIONS if Capability.DELIVERY_PHOTO in o.capabilities} == {
        "fedex",
        "amazon",
    }
    google = ORGANIZATIONS_BY_ID["google"]
    assert Capability.FRAUD_ALERT_CALLS not in google.capabilities
    assert Capability.STORE_APPOINTMENTS not in ORGANIZATIONS_BY_ID["etsy"].capabilities
    assert Capability.CLOUD_STORAGE not in ORGANIZATIONS_BY_ID["okta"].capabilities
    assert Capability.BOOKINGS not in ORGANIZATIONS_BY_ID["doordash"].capabilities
    assert Capability.MARKETPLACE_SALES not in ORGANIZATIONS_BY_ID["robinhood"].capabilities
    assert Capability.REWARDS_POINTS not in ORGANIZATIONS_BY_ID["airbnb"].capabilities
