"""The curated demo pool: its shape, its company references, and that it passes the rules
generated scenarios pass (phishai.domain.demo runs them as it loads).

Demo scenarios are about real companies (an owner decision). Every fact about a company
comes from phishai.domain.organizations; the pool names the company by its id.
"""

import json
import re
from collections import Counter
from importlib.resources import files
from typing import Any

import pytest

from phishai.domain.analyzer.urls import registrable_domain
from phishai.domain.demo import DemoPool, curate, load_demo_pool
from phishai.domain.generation import GenerationRejectedError, NamedHost, check_safe_content
from phishai.domain.models import (
    CONTENT_MODELS,
    EmailContent,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID, Organization

POOL = load_demo_pool()
BY_ID = {s.id: s for s in POOL}
PHISHING = [s for s in POOL if s.answer is Verdict.PHISHING]
LEGITIMATE = [s for s in POOL if s.answer is Verdict.LEGITIMATE]
RAW: list[dict[str, Any]] = json.loads(
    files("phishai.data").joinpath("demo_scenarios.json").read_text(encoding="utf-8")
)
SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")


def _org(scenario: Scenario) -> Organization:
    assert scenario.organization is not None
    return ORGANIZATIONS_BY_ID[scenario.organization.id]


def _unresolved(scenario: Scenario, **content: object) -> Scenario:
    """The scenario as the pool file holds it (organization by id), with content changes.

    Copied without validation, so a change may drop text a red flag quotes: these tests
    are about the rules curate adds, not the evidence rule Scenario enforces as it parses.
    """
    assert scenario.organization is not None
    return scenario.model_copy(
        update={
            "content": scenario.content.model_copy(update=content),
            "organization": ScenarioOrganization(id=scenario.organization.id),
        }
    )


def _hosts_in(text: str) -> list[NamedHost]:
    """Hosts in free text, read by the one parser the rules use."""
    return check_safe_content(VoiceContent(caller_id="-", claimed_identity="-", transcript=text))


def _distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (ca != cb))
    return row[-1]


def test_pool_has_five_scenarios_per_type() -> None:
    assert len(POOL) == 15
    assert Counter(s.type for s in POOL) == dict.fromkeys(ScenarioType, 5)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_each_type_mixes_phishing_and_legitimate(scenario_type: ScenarioType) -> None:
    answers = Counter(s.answer for s in POOL if s.type is scenario_type)
    assert answers[Verdict.PHISHING] >= 2
    assert answers[Verdict.LEGITIMATE] >= 2


def test_ids_are_unique_and_match_the_contract_pattern() -> None:
    ids = [s.id for s in POOL]
    assert len(set(ids)) == len(ids)
    assert all(SCENARIO_ID.fullmatch(i) for i in ids)


def test_difficulties_cover_the_whole_range() -> None:
    assert {s.difficulty for s in POOL} == {1, 2, 3, 4, 5}


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_content_matches_type_and_explanation_is_present(scenario: Scenario) -> None:
    assert isinstance(scenario.content, CONTENT_MODELS[scenario.type])
    assert len(scenario.explanation) > 40


def test_pool_lookup_by_type_is_sorted_and_by_id_is_exact() -> None:
    pool = DemoPool(POOL)
    assert [s.id for s in pool.of_type(ScenarioType.VOICE)] == [
        f"demo-voice-0{i}" for i in range(1, 6)
    ]
    assert pool.get("demo-web-04") == BY_ID["demo-web-04"]
    assert pool.get("demo-web-99") is None


def test_pool_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        DemoPool([POOL[0], POOL[0]])


# Company facts have one owner, organizations.py.


@pytest.mark.parametrize("raw", RAW, ids=lambda s: s["id"])
def test_the_pool_file_names_each_company_by_organization_id_only(raw: dict[str, Any]) -> None:
    assert set(raw["organization"]) == {"id"}
    assert raw["organization"]["id"] in ORGANIZATIONS_BY_ID


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_loaded_scenarios_carry_the_organization_as_generated_ones_do(scenario: Scenario) -> None:
    assert scenario.organization == ScenarioOrganization.of(_org(scenario))
    assert scenario.organization.slug is not None  # every demo company has a logo


def test_no_company_is_used_twice_in_a_channel() -> None:
    for scenario_type in ScenarioType:
        ids = [_org(s).id for s in POOL if s.type is scenario_type]
        assert len(set(ids)) == len(ids), scenario_type


# What the shared rules do not require but the demo teaches.


@pytest.mark.parametrize("scenario", LEGITIMATE, ids=lambda s: s.id)
def test_every_legitimate_scenario_sends_the_learner_to_the_real_site(scenario: Scenario) -> None:
    # Calls included: the lesson is to go to the company's own domain yourself.
    hosts = check_safe_content(scenario.content)
    assert hosts
    assert all(h.registrable in _org(scenario).domains for h in hosts)


@pytest.mark.parametrize("scenario", PHISHING, ids=lambda s: s.id)
def test_phishing_names_where_it_comes_from_or_leads(scenario: Scenario) -> None:
    hosts = check_safe_content(scenario.content)
    assert hosts or isinstance(scenario.content, VoiceContent)


@pytest.mark.parametrize("scenario", PHISHING, ids=lambda s: s.id)
def test_no_lookalike_is_a_typo_or_another_ending_of_a_true_domain(scenario: Scenario) -> None:
    """An independent check of what the lookalike rule promises, on the pool as shipped."""
    org = _org(scenario)
    for host in check_safe_content(scenario.content):
        registrable = host.registrable
        if registrable is None or registrable in org.domains:  # a label showing the truth
            continue
        label, _, ending = registrable.partition(".")
        for domain in org.domains:
            assert _distance(registrable, domain) > 1, (registrable, domain)
            assert registrable != f"{domain.split('.')[0]}.{ending}"
        assert "-" in label


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_explanations_name_only_domains_the_learner_can_see_or_the_true_ones(
    scenario: Scenario,
) -> None:
    shown = {h.registrable for h in check_safe_content(scenario.content)}
    named = {h.registrable for h in _hosts_in(scenario.explanation)}
    assert named <= shown | set(_org(scenario).domains), named


@pytest.mark.parametrize("raw", RAW, ids=lambda s: s["id"])
def test_shipped_evidence_is_already_the_exact_excerpt(raw: dict[str, Any]) -> None:
    """The site highlights evidence by exact match, and its tests read the file as shipped."""
    loaded = BY_ID[raw["id"]]
    assert [f["evidence"] for f in raw["redFlags"]] == [f.evidence for f in loaded.red_flags]
    content = raw["content"]
    fields = [v for v in content.values() if isinstance(v, str)] + content.get("formFields", [])
    for flag in raw["redFlags"]:
        assert any(flag["evidence"] in field for field in fields), flag["evidence"]


@pytest.mark.parametrize(
    "scenario", [s for s in PHISHING if isinstance(s.content, VoiceContent)], ids=lambda s: s.id
)
def test_a_caller_id_showing_the_company_is_not_flagged_as_a_mismatch(scenario: Scenario) -> None:
    # Caller ID can be spoofed to show any name, so one that shows the company proves
    # nothing either way; calling it a mismatch contradicts that lesson.
    content = scenario.content
    assert isinstance(content, VoiceContent)
    if _org(scenario).name.lower() in content.caller_id.lower():
        assert all(content.caller_id not in f.evidence for f in scenario.red_flags)


def test_sender_and_page_addresses_are_read_by_the_rules() -> None:
    email, web = BY_ID["demo-email-01"], BY_ID["demo-web-01"]
    assert isinstance(email.content, EmailContent)
    assert isinstance(web.content, WebContent)
    hosts = {h.name for h in check_safe_content(email.content)}
    assert "paypal-security-verify.com" in hosts
    assert {h.name for h in check_safe_content(web.content)} == {"netflix-account-update.com"}


# Loading holds every scenario to the shared rules, plus the curated lookalike rule.


def test_curate_resolves_the_organization_from_its_id() -> None:
    scenario = curate(_unresolved(BY_ID["demo-web-03"]))
    assert scenario.organization == ScenarioOrganization(id="ebay", slug="ebay")


@pytest.mark.parametrize(
    ("organization", "message"),
    [
        (None, "names no organization"),
        ({"id": "paypal", "slug": "paypal"}, "slug comes from organizations.py"),
        ({"id": "paypa1"}, "'paypa1' is not in organizations.py"),
    ],
)
def test_the_organization_reference_must_be_a_known_id_alone(
    organization: dict[str, str] | None, message: str
) -> None:
    raw = BY_ID["demo-email-01"].model_dump() | {"organization": organization}
    with pytest.raises(ValueError, match=message) as raised:
        curate(Scenario.model_validate(raw))
    assert raised.value.__notes__ == ["in demo scenario demo-email-01"]


@pytest.mark.parametrize(
    ("scenario_id", "content", "code"),
    [
        # Generated content rules, shared: phones, schemes, IPs, hidden characters.
        ("demo-voice-05", {"transcript": "Call us at (503) 555-1234."}, "phone_number"),
        ("demo-voice-05", {"transcript": "Call 1-800-555-0129 today."}, "phone_number"),
        ("demo-web-03", {"url": "ftp://signin.ebay.com/"}, "url_scheme"),
        ("demo-web-03", {"notice": "Or visit 8.8.8.8/signin"}, "ip_address"),
        ("demo-web-03", {"notice": "Sign\u200bin at ebay.com"}, "hidden_characters"),
        ("demo-voice-04", {"transcript": "Visit wells fargo dot com"}, "spoken_domain"),
        # Company rules, shared: the identity, and true domains in both directions.
        ("demo-email-04", {"from_name": "Netflix"}, "organization_missing"),
        ("demo-email-04", {"from_name": "Spotify and PayPal"}, "organization_other"),
        ("demo-email-04", {"link_url": "https://spotify-account.com/"}, "legitimate_foreign"),
        ("demo-voice-05", {"transcript": "Pay at verizon.net"}, "legitimate_foreign"),
        ("demo-email-01", {"body": "Sign in at paypal.com"}, "phishing_true_domain"),
        ("demo-email-01", {"from_address": "service@paypal.com"}, "phishing_true_domain"),
        ("demo-web-04", {"url": "https://www.dropbox.com/s/8f3k2"}, "phishing_true_domain"),
        ("demo-voice-01", {"transcript": "Go to www.fedex.com now."}, "phishing_true_domain"),
    ],
)
def test_the_rules_generated_content_passes_apply_to_the_demo(
    scenario_id: str, content: dict[str, str], code: str
) -> None:
    with pytest.raises(GenerationRejectedError) as raised:
        curate(_unresolved(BY_ID[scenario_id], **content))
    assert raised.value.code.startswith(code)


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        # A one character typo, with or without added words.
        ({"from_address": "security@paypa1.com"}, "could belong"),
        ({"from_address": "security@paypai-security-verify.com"}, "does not spell PayPal"),
        # The brand under another ending, which the company usually owns.
        ({"from_address": "security@paypal.net"}, "could belong"),
        # A free mailbox: anyone's address.
        ({"from_address": "paypal.security@gmail.com"}, "could belong"),
        # Another company's true domain.
        ({"link_url": "https://venmo.com/verify"}, "could belong"),
        # An unrelated domain with no brand anywhere on it.
        ({"link_url": "https://account-review-center.com/verify"}, "does not spell PayPal"),
        # A link label showing a lookalike is held to the lookalike rule.
        ({"link_text": "https://paypa1.com/verify"}, "could belong"),
    ],
)
def test_hand_written_lookalikes_are_the_brand_plus_words(
    content: dict[str, str], problem: str
) -> None:
    with pytest.raises(ValueError, match=problem):
        curate(_unresolved(BY_ID["demo-email-01"], **content))


@pytest.mark.parametrize(
    "content",
    [
        # The forms code built lookalikes take: a combo, a subdomain trick, a brand path.
        {"link_url": "https://paypal-resolve-desk.com/verify"},
        {"link_url": "https://www.paypal.com.secure-login.net/verify"},
        {"link_url": "https://account-review-center.com/paypal/verify"},
        {"link_url": "https://192.0.2.44/verify"},
        # A link label showing the true address is the lesson of a mismatched link.
        {"link_text": "https://www.paypal.com/signin"},
    ],
)
def test_lookalikes_in_the_forms_real_phishing_uses_are_accepted(content: dict[str, str]) -> None:
    scenario = _unresolved(BY_ID["demo-email-01"], **content)
    # A red flag's evidence must show its category (a link flag quotes the link), so the
    # flag that quoted the old link quotes the new one.
    old = BY_ID["demo-email-01"].content
    assert isinstance(old, EmailContent)
    new_link = content.get("link_url", old.link_url)
    flags = tuple(
        f.model_copy(update={"evidence": new_link}) if f.evidence == old.link_url else f
        for f in scenario.red_flags
    )
    scenario = scenario.model_copy(update={"red_flags": flags})
    assert curate(scenario).id == "demo-email-01"


def test_a_legitimate_link_label_is_held_to_the_true_domains() -> None:
    # Only a phishing label may differ from where the link goes.
    scenario = _unresolved(BY_ID["demo-email-04"], link_text="spotify-premium-offers.com")
    with pytest.raises(GenerationRejectedError, match=r"not on spotify\.com"):
        curate(scenario)


def test_demo_calls_may_carry_their_recording() -> None:
    call = BY_ID["demo-voice-01"]
    assert isinstance(call.content, VoiceContent)
    assert call.content.audio_url == "/voiceovers/demo-voice-01.mp3"
    assert curate(_unresolved(call)).content == call.content


def test_registrable_domains_of_the_pool_are_read_by_the_shared_parser() -> None:
    # The subdomain trick resolves to the attacker's registrable domain, not Apple's.
    apple = BY_ID["demo-email-03"]
    names = {h.name: h.registrable for h in check_safe_content(apple.content)}
    assert names["appleid.apple.com.apple-password-reset.net"] == "apple-password-reset.net"
    assert registrable_domain("appleid.apple.com") == "apple.com"
