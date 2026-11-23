"""The curated demo pool: its shape, and that every lesson it teaches is true.

Demo scenarios are about real companies (an owner decision). So a legitimate scenario may
name only the company's true domains, and a phishing one names lookalikes in the forms
real phishing uses: the brand plus other words (paypal-security-verify.com), the true
domain as a subdomain of such a name, or the brand in the path of an unrelated domain.
Never a one character typo or a bare TLD swap of the true domain (the company usually owns
those itself, so the scenario would teach something false), and never a free mailbox.

The company and its true domains are test data (tests/demo_companies.json): nothing in the
Lambda reads them.
"""

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from phishai.domain.analyzer.urls import (
    extract_urls,
    has_known_public_suffix,
    parse_url,
    registrable_domain,
)
from phishai.domain.demo import DemoPool, load_demo_pool
from phishai.domain.models import (
    CONTENT_MODELS,
    EmailContent,
    Scenario,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)

POOL = load_demo_pool()
PHISHING = [s for s in POOL if s.answer is Verdict.PHISHING]
LEGITIMATE = [s for s in POOL if s.answer is Verdict.LEGITIMATE]
COMPANIES = json.loads((Path(__file__).parents[1] / "demo_companies.json").read_text())
SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
_EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_BARE_HOST = re.compile(r"(?<![\w.@-])(?:[\w-]+\.)+[a-z]{2,63}(?![\w-])", re.IGNORECASE)
# Free mailbox providers: an address there belongs to whoever signed up for it.
FREE_MAILBOXES = frozenset(
    {
        "aol.com",
        "gmail.com",
        "gmx.com",
        "googlemail.com",
        "hotmail.com",
        "icloud.com",
        "live.com",
        "mail.com",
        "me.com",
        "msn.com",
        "outlook.com",
        "proton.me",
        "protonmail.com",
        "yahoo.com",
        "yandex.com",
        "zoho.com",
    }
)


def _values(scenario: Scenario, *, display_text: bool = True) -> list[str]:
    """Every string the learner sees. Without display text, a link's label is left out:
    it may show the true address on purpose, which is the trick being taught."""
    exclude = set() if display_text else {"link_text"}
    values = scenario.content.model_dump(exclude=exclude | {"audio_url"}).values()
    return [
        v for value in values for v in (value if isinstance(value, (list, tuple)) else [value]) if v
    ]


def _all_text(scenario: Scenario) -> str:
    return "\n".join(_values(scenario))


def _hosts_in(text: str) -> list[str]:
    """Every host the text names: in URLs, in email addresses and as bare domain names."""
    urls = extract_urls(text)
    hosts = [parse_url(u).host or u for u in urls]
    rest = text
    for url in urls:
        rest = rest.replace(url, " ")
    hosts += _EMAIL.findall(rest)
    rest = _EMAIL.sub(" ", rest)
    hosts += [h for h in _BARE_HOST.findall(rest) if has_known_public_suffix(h)]
    return [h.lower().rstrip(".") for h in hosts]


def _hosts(scenario: Scenario, *, display_text: bool = True) -> list[str]:
    return [h for v in _values(scenario, display_text=display_text) for h in _hosts_in(v)]


def _true_domains(scenario: Scenario) -> list[str]:
    domains: list[str] = COMPANIES[scenario.id]["trueDomains"]
    return domains


def _is_true_host(scenario: Scenario, host: str) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in _true_domains(scenario))


def _label(domain: str) -> str:
    """The registered name without its public suffix: paypal for paypal.com."""
    registrable = registrable_domain(domain) or domain
    return registrable.split(".", 1)[0]


def _edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def _lookalike_problem(scenario: Scenario, host: str) -> str | None:
    """Why a phishing host is not an acceptable lookalike, or None when it is one."""
    registrable = registrable_domain(host) or host
    label = _label(registrable)
    for true in _true_domains(scenario):
        brand = _label(true)
        if label == brand:
            return f"{registrable} only swaps the TLD of {true}"
        words = label.split("-")
        if any(0 < _edit_distance(word, brand) <= 2 for word in [label, *words]):
            return f"{registrable} is a typo of {true}"
        if brand in words and len(words) > 1:
            return None  # the brand plus other words, also when the true domain is a subdomain
    # An unrelated domain: acceptable only when the brand is in the path.
    brands = [_label(d) for d in _true_domains(scenario)]
    paths = [parse_url(u).url for u in extract_urls(_all_text(scenario)) if host in u]
    in_path = any(b in p.split(host, 1)[1].lower() for p in paths for b in brands)
    return None if in_path else f"{registrable} is neither the brand plus words nor a brand path"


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
    assert pool.get("demo-web-04") == next(s for s in POOL if s.id == "demo-web-04")
    assert pool.get("demo-web-99") is None


def test_pool_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        DemoPool([POOL[0], POOL[0]])


def test_phone_numbers_use_the_fictional_555_01xx_range() -> None:
    numbers = re.findall(r"555-\d{4}", " ".join(_all_text(s) for s in POOL))
    assert numbers
    assert all(re.fullmatch(r"555-01\d\d", n) for n in numbers)


def test_every_scenario_records_its_company_slug_and_true_domains() -> None:
    assert set(COMPANIES) == {s.id for s in POOL}
    for company in COMPANIES.values():
        assert company["company"]
        assert company["trueDomains"]
        assert all(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d) for d in company["trueDomains"])
        assert not set(company["trueDomains"]) & FREE_MAILBOXES


def test_slugs_are_the_simple_icons_slugs_of_the_company_names() -> None:
    # Simple Icons derives a slug from the brand title: lowercase, "+" "." "&" spelled out,
    # everything else that is not a letter or digit dropped. Each slug below was checked
    # against simple-icons 16.38.1 (data/simple-icons.json).
    for company in COMPANIES.values():
        title = company["company"].lower()
        title = title.replace("+", "plus").replace(".", "dot").replace("&", "and")
        assert company["slug"] == re.sub(r"[^a-z0-9]", "", title), company


def test_a_company_has_one_slug_and_one_set_of_domains_everywhere() -> None:
    seen: dict[str, tuple[str | None, list[str]]] = {}
    for company in COMPANIES.values():
        facts = (company["slug"], company["trueDomains"])
        assert seen.setdefault(company["company"], facts) == facts


def test_no_company_is_used_twice_in_a_channel() -> None:
    for scenario_type in ScenarioType:
        names = [COMPANIES[s.id]["company"] for s in POOL if s.type is scenario_type]
        assert len(set(names)) == len(names), scenario_type


def test_host_extraction_reads_every_field_and_any_public_suffix() -> None:
    text = "Write to help@shop.co.uk, see spotify.io/x or https://www.ebay.de/s. Plan: Q3.xlsx"
    assert _hosts_in(text) == ["www.ebay.de", "shop.co.uk", "spotify.io"]


@pytest.mark.parametrize("scenario", LEGITIMATE, ids=lambda s: s.id)
def test_legitimate_names_only_the_companys_true_domains(scenario: Scenario) -> None:
    hosts = _hosts(scenario)
    # Every legitimate scenario, calls included, sends the learner to the real site.
    assert hosts
    assert all(_is_true_host(scenario, h) for h in hosts), hosts


@pytest.mark.parametrize("scenario", PHISHING, ids=lambda s: s.id)
def test_phishing_never_sends_the_learner_to_the_companys_true_domain(scenario: Scenario) -> None:
    hosts = _hosts(scenario, display_text=False)
    if not isinstance(scenario.content, VoiceContent):
        assert hosts  # the sender, the link or the page address
    assert not [h for h in hosts if _is_true_host(scenario, h)]


@pytest.mark.parametrize("scenario", PHISHING, ids=lambda s: s.id)
def test_phishing_lookalikes_are_brand_names_never_typos(scenario: Scenario) -> None:
    lookalikes = [h for h in _hosts(scenario) if not _is_true_host(scenario, h)]
    problems = [p for h in lookalikes if (p := _lookalike_problem(scenario, h))]
    assert not problems


@pytest.mark.parametrize(
    ("host", "problem"),
    [
        ("paypa1.com", "typo"),
        ("paypal.net", "swaps the TLD"),
        ("paypal-security-verify.com", None),
        ("www.paypal.com.paypal-security-verify.com", None),
        ("paypai-security.com", "typo"),
        ("account-review-center.com", "neither"),
    ],
)
def test_the_lookalike_rule_itself(host: str, problem: str | None) -> None:
    scenario = next(s for s in POOL if s.id == "demo-email-01")  # PayPal
    found = _lookalike_problem(scenario, host)
    assert found is None if problem is None else (found is not None and problem in found)


def test_a_brand_in_the_path_of_an_unrelated_domain_is_a_lookalike() -> None:
    paypal = next(s for s in POOL if s.id == "demo-email-01")
    content = paypal.content.model_copy(
        update={"link_url": "https://account-review-center.com/paypal/verify"}
    )
    scenario = paypal.model_copy(update={"content": content})
    assert _lookalike_problem(scenario, "account-review-center.com") is None


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_no_scenario_names_a_free_mailbox(scenario: Scenario) -> None:
    assert not [h for h in _hosts(scenario) if registrable_domain(h) in FREE_MAILBOXES]


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_explanations_name_only_domains_the_learner_can_see_or_the_true_ones(
    scenario: Scenario,
) -> None:
    shown = {registrable_domain(h) for h in _hosts(scenario)}
    named = _hosts_in(scenario.explanation)
    assert all(registrable_domain(h) in shown or _is_true_host(scenario, h) for h in named), named


@pytest.mark.parametrize("scenario", PHISHING, ids=lambda s: s.id)
def test_red_flag_evidence_is_an_exact_quote(scenario: Scenario) -> None:
    values = _values(scenario)
    assert all(any(f.evidence in v for v in values) for f in scenario.red_flags)


@pytest.mark.parametrize(
    "scenario", [s for s in PHISHING if isinstance(s.content, VoiceContent)], ids=lambda s: s.id
)
def test_a_caller_id_showing_the_company_is_not_flagged_as_a_mismatch(scenario: Scenario) -> None:
    # Caller ID can be spoofed to show any name, so one that shows the company proves
    # nothing either way; calling it a mismatch contradicts that lesson.
    content = scenario.content
    assert isinstance(content, VoiceContent)
    company = COMPANIES[scenario.id]["company"].lower()
    if company in content.caller_id.lower():
        assert all(content.caller_id not in f.evidence for f in scenario.red_flags)


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_demo_content_is_plain_text_with_web_links_only(scenario: Scenario) -> None:
    text = _all_text(scenario)
    schemes = re.findall(r"\b([a-z][a-z0-9+.-]*)://", text, re.IGNORECASE)
    assert {s.lower() for s in schemes} <= {"http", "https"}
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)


def test_sender_and_page_addresses_are_fields_the_checks_read() -> None:
    # Guards _values: the fields that say where a scenario comes from or leads are read.
    email = next(s for s in POOL if isinstance(s.content, EmailContent))
    web = next(s for s in POOL if isinstance(s.content, WebContent))
    assert isinstance(email.content, EmailContent)
    assert isinstance(web.content, WebContent)
    assert email.content.from_address in _values(email, display_text=False)
    assert web.content.url in _values(web, display_text=False)
