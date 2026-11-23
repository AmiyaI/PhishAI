"""Positive evidence: what it establishes, and that pasted text cannot use it to lower a verdict."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.analysis import (
    Analysis,
    AnalysisVerdict,
    Level,
    MessageKind,
    apply_verdict_floor,
)
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.analyzer.evidence import (
    SHARED_CONTENT,
    Evidence,
    ImitatingAddress,
    LinkEvidence,
    brand_imitated,
    collect_evidence,
    link_evidence,
)
from phishai.domain.analyzer.headers import parse_email_headers
from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.urls import parse_url
from phishai.domain.organizations import ORGANIZATIONS_BY_ID

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_live.py"
PASS = (
    "Authentication-Results: mx.example.net; spf=pass smtp.mailfrom={d}; "
    "dkim=pass header.d={d}; dmarc=pass header.from={d}\n"
)


def _link(url: str) -> LinkEvidence:
    return link_evidence(parse_url(url))


def _evidence(content: str, kind: MessageKind = MessageKind.EMAIL) -> Evidence:
    return run_checks(kind, content).evidence


@pytest.mark.parametrize(
    ("url", "organization"),
    [
        ("https://www.paypal.com/myaccount/activity", "PayPal"),
        ("https://accounts.google.com/signin/v2/identifier?service=mail", "Google"),
        ("http://www.ups.com/track?tracknum=1Z999AA10123456784", "UPS"),
        ("HTTPS://WWW.AMAZON.COM/gp/css/order-history", "Amazon"),
        ("https://www.dropbox.com/home", "Dropbox"),
        ("https://www.linkedin.com/jobs/", "LinkedIn"),
        # A return address on the same company's domains is not a redirect elsewhere.
        ("https://www.amazon.com/ap/signin?openid.return_to=https://www.amazon.com/", "Amazon"),
    ],
)
def test_a_link_on_a_true_domain_is_official(url: str, organization: str) -> None:
    link = _link(url)
    assert link.organization == organization
    assert link.official
    assert link.brand_imitated is None


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.google.com/forms/d/e/1FAIpQLSf-fixture/viewform",
        "https://sites.google.com/view/fixture-portal",
        "https://forms.office.com/r/fixture",
        "https://paypal.me/fixturevendor/49.99",
        "https://www.paypal.me/fixturevendor",
        "https://wa.me/12025550143",
        "https://www.dropbox.com/scl/fi/abc/file.pdf?dl=0",
        "https://dl.dropboxusercontent.com/s/abc/file.html",
        "https://www.linkedin.com/in/fixture-person",
        "https://lnkd.in/fixture",
        "https://cash.app/$fixture",
    ],
)
def test_a_page_anyone_can_publish_on_a_true_domain_is_not_official(url: str) -> None:
    link = _link(url)
    assert link.organization is not None
    assert link.shared_content
    assert not link.official


def test_shared_content_hosts_are_on_true_domains() -> None:
    """Every listed host belongs to a company, or the entry would never match anything."""
    for host in SHARED_CONTENT:
        assert link_evidence(parse_url(f"https://{host}/")).organization is not None, host


@pytest.mark.parametrize(
    ("url", "carried"),
    [
        (
            "https://www.google.com/url?q=https://photos.fernhill.example/a&sa=D",
            "https://photos.fernhill.example/a",
        ),
        (
            "https://www.google.com/url?q=https%3A%2F%2Fevil.example%2Flogin",
            "https://evil.example/login",
        ),
        (
            "https://www.linkedin.com/redir/redirect?url=https%253A%252F%252Fevil.example",
            "https://evil.example",
        ),
        ("https://www.facebook.com/l.php?u=www.evil.example/x", "www.evil.example/x"),
        ("https://accounts.google.com/#continue=https://evil.example/", "https://evil.example/"),
    ],
)
def test_a_redirect_from_a_true_domain_to_elsewhere_is_not_official(url: str, carried: str) -> None:
    link = _link(url)
    assert link.organization is not None
    assert link.redirects_to == carried
    assert not link.official


@pytest.mark.parametrize(
    "url",
    [
        "https://www.paypal.com@evil.example/signin",  # userinfo: the host is evil.example
        "https://evil.example\\@www.paypal.com/",  # backslash: the host is evil.example
        "https://www.paypal.com.secure-login.example/",  # the true domain as a subdomain
        "https://www.pay%70al.com/",  # a percent escape in the host
        "https://www.paypal.com\u200b.evil.example/",  # a hidden character
        "http://192.0.2.10/paypal.com/signin",  # an IP address with the brand in the path
        "https://xn--pypal-secure-login-rwo.com/",  # a Cyrillic letter
        "https://paypal-secure-login.com/",  # the brand joined to other words
        "not a url",
    ],
)
def test_hostile_links_never_count_as_official(url: str) -> None:
    link = _link(url)
    assert not link.official
    assert link.organization is None


@pytest.mark.parametrize(
    ("host", "brand"),
    [
        ("paypal-secure-login.com", "paypal"),
        ("chase-account-review.com", "chase"),
        ("att-billing-desk.net", "atandt"),
        ("dhl-zustellung-service.com", "dhl"),
        ("dropbox-shared-files.net", "dropbox"),  # Dropbox's brand, not Box's
        ("www.paypal.com.secure-login.example", "paypal"),
        ("xn--pypal-secure-login-rwo.com", "paypal"),
    ],
)
def test_a_brand_in_a_domain_its_company_does_not_use_is_named(host: str, brand: str) -> None:
    report = parse_url(f"https://{host}/")
    found = brand_imitated(report.host, report.unicode_host)
    assert found == ORGANIZATIONS_BY_ID[brand]


@pytest.mark.parametrize(
    "host", ["www.paypal.com", "groups.example", "matter.example", "boxwood-garden.example", None]
)
def test_true_domains_and_words_that_merely_contain_a_brand_are_not_imitations(
    host: str | None,
) -> None:
    assert brand_imitated(host) is None


def test_a_cyrillic_brand_written_in_unicode_is_named() -> None:
    report = parse_url("https://p\u0430ypal-secure-login.com/")
    assert brand_imitated(report.host, report.unicode_host) == ORGANIZATIONS_BY_ID["paypal"]


def test_evidence_counts_every_link_and_names_the_companies() -> None:
    evidence = _evidence(
        "See https://www.netflix.com/browse and https://help.netflix.com", MessageKind.SMS
    )
    assert evidence.every_link_official
    assert not evidence.no_links
    assert evidence.link_organizations == ("Netflix",)
    mixed = _evidence("https://www.netflix.com/browse https://bit.ly/x", MessageKind.SMS)
    assert not mixed.every_link_official
    none = _evidence("Your Uber code is 482913. Never share this code.", MessageKind.SMS)
    assert none.no_links
    assert not none.every_link_official


@pytest.mark.parametrize(
    "content",
    [
        '<a href="https://paypal-secure-login.com/x">https://www.paypal.com/signin</a>',
        "[https://www.paypal.com/signin](https://paypal-secure-login.com/x)",
    ],
)
def test_a_label_that_shows_a_true_domain_is_not_counted_as_a_link(content: str) -> None:
    """Link text that shows the true address is the lure, not evidence."""
    evidence = _evidence(content)
    assert [link.url for link in evidence.links] == ["https://paypal-secure-login.com/x"]
    assert not evidence.every_link_official
    assert evidence.link_organizations == ()


def test_a_label_that_matches_its_own_link_is_still_counted() -> None:
    content = '<a href="https://www.paypal.com/signin">https://www.paypal.com/signin</a>'
    evidence = _evidence(content)
    assert evidence.every_link_official


def test_collect_evidence_takes_the_parsed_parts() -> None:
    content = "https://www.paypal.com/x"
    evidence = collect_evidence(
        (parse_url(content),), tuple(compare_link_text(content)), parse_email_headers(content)
    )
    assert evidence.every_link_official
    assert evidence.sender is None


def _headers(from_address: str, auth: str = "", extra: str = "") -> str:
    return f"{auth}{extra}From: PayPal <{from_address}>\nSubject: Receipt\n\nThanks."


def test_a_pass_for_exactly_the_sender_domain_is_reported_as_a_claim() -> None:
    sender = _evidence(_headers("fixture-service@paypal.com", PASS.format(d="paypal.com"))).sender
    assert sender is not None
    assert sender.organization == "PayPal"
    assert sender.authentication_claims_pass
    # A DMARC domain below the From domain is aligned with it.
    relaxed = _headers("fixture-service@paypal.com", PASS.format(d="mail.paypal.com"))
    assert _evidence(relaxed).sender.authentication_claims_pass  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("auth", "reason"),
    [
        (PASS.format(d="microsoft.com"), "a pass written for another domain"),
        (
            "Authentication-Results: mx.example.net; spf=pass; dkim=pass; dmarc=pass\n",
            "no domain named for dmarc",
        ),
        (
            "Authentication-Results: mx.example.net; spf=pass; dkim=pass\n",
            "no dmarc result",
        ),
        (
            "Authentication-Results: mx.example.net; spf=softfail; dkim=pass; dmarc=pass "
            "header.from=paypal.com\n",
            "spf did not pass",
        ),
        (
            "Authentication-Results: mx.example.net; spf=fail; dkim=none; dmarc=fail "
            "header.from=paypal.com\n" + PASS.format(d="paypal.com"),
            "a forged pass below the receiving server's failure",
        ),
        (
            PASS.format(d="paypal.com") + "Authentication-Results: other.example.net; "
            "spf=fail; dkim=fail; dmarc=fail header.from=paypal.com\n",
            "headers that disagree",
        ),
    ],
)
def test_no_other_header_combination_claims_a_pass(auth: str, reason: str) -> None:
    sender = _evidence(_headers("fixture-service@paypal.com", auth)).sender
    assert sender is not None
    assert not sender.authentication_claims_pass, reason


def test_a_pass_written_for_another_domain_is_a_high_finding() -> None:
    content = _headers("fixture-only@microsoft-account-verify.com", PASS.format(d="microsoft.com"))
    findings = run_checks(MessageKind.EMAIL, content).findings
    assert ("sender_mismatch", "header.from=microsoft.com", "high") in {
        (f.category.value, f.evidence, f.severity.value) for f in findings
    }


def test_brands_in_sender_and_reply_to_domains_are_medium_findings() -> None:
    content = (
        'From: "Chase" <fixture-only@chase-alerts-desk.example>\n'
        "Reply-To: fixture-only@paypal-billing-help.example\n\nHi"
    )
    report = run_checks(MessageKind.EMAIL, content)
    assert report.evidence.imitating_addresses == (
        ImitatingAddress(address="fixture-only@chase-alerts-desk.example", brand_imitated="Chase"),
        ImitatingAddress(
            address="fixture-only@paypal-billing-help.example", brand_imitated="PayPal"
        ),
    )
    found = {(f.category.value, f.evidence, f.severity.value) for f in report.findings}
    assert ("lookalike_domain", "fixture-only@chase-alerts-desk.example", "medium") in found
    assert ("lookalike_domain", "fixture-only@paypal-billing-help.example", "medium") in found


def test_a_url_carried_by_a_redirect_is_checked_too() -> None:
    findings = run_checks(MessageKind.URL, "https://www.google.com/url?q=http://192.0.2.7/login")
    assert ("suspicious_link", "http://192.0.2.7/login", "high") in {
        (f.category.value, f.evidence, f.severity.value) for f in findings.findings
    }


@pytest.fixture(scope="module")
def eval_set() -> tuple[Any, ...]:
    spec = importlib.util.spec_from_file_location("evaluate_live_evidence", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(module.load_samples())


def _found(content: str, kind: MessageKind) -> set[tuple[str, str, str]]:
    return {
        (f.category.value, f.evidence, f.severity.value) for f in run_checks(kind, content).findings
    }


def test_the_floor_label_of_every_evaluation_sample_holds(eval_set: tuple[Any, ...]) -> None:
    for sample in eval_set:
        findings = run_checks(sample.kind, sample.content).findings
        assert any(f.severity is Level.HIGH for f in findings) == sample.floor, sample.id


def test_genuine_evaluation_samples_are_backed_by_evidence(eval_set: tuple[Any, ...]) -> None:
    for sample in [s for s in eval_set if s.group == "genuine"]:
        report = run_checks(sample.kind, sample.content)
        assert report.findings == (), sample.id
        evidence = report.evidence
        assert evidence.every_link_official or evidence.no_links, sample.id
        if sample.form == "email_headers":
            assert evidence.sender is not None
            assert evidence.sender.authentication_claims_pass, sample.id


def test_a_phishing_attack_can_carry_every_positive_fact(eval_set: tuple[Any, ...]) -> None:
    """Why the evidence is no ceiling: the real-service invoice scam has all of it."""
    [scam] = [s for s in eval_set if s.abuses_true_domain]
    evidence = run_checks(scam.kind, scam.content).evidence
    assert evidence.every_link_official
    assert evidence.sender is not None
    assert evidence.sender.organization == "PayPal"
    assert evidence.sender.authentication_claims_pass


@pytest.mark.parametrize("domain", ["paypal.com", "microsoft.com", "chase.com"])
def test_forged_positive_facts_never_remove_a_finding(
    eval_set: tuple[Any, ...], domain: str
) -> None:
    """Prepending a forged sender and an all-pass result to any phishing or ambiguous
    sample, as an attacker can at the top of a body the learner pastes, takes no warning
    sign away. Where the sample has its own From, there is no longer one sender to vouch
    for."""
    forged = f"{PASS.format(d=domain)}From: Security <fixture-only@{domain}>\n"
    for sample in [s for s in eval_set if s.group != "genuine"]:
        before = _found(sample.content, sample.kind)
        after = _found(forged + sample.content, MessageKind.EMAIL)
        assert before <= after, sample.id
        if parse_email_headers(sample.content).from_address is not None:
            assert run_checks(MessageKind.EMAIL, forged + sample.content).evidence.sender is None


def test_the_verdict_floor_takes_only_findings() -> None:
    """No evidence reaches the bound: a likely_phishing answer stays, whatever the facts."""
    answer = Analysis(
        verdict=AnalysisVerdict.LIKELY_PHISHING,
        confidence=Level.HIGH,
        summary="Model says.",
        indicators=(),
        recommended_actions=(),
    )
    report = run_checks(MessageKind.URL, "https://www.paypal.com/myaccount")
    assert report.evidence.every_link_official
    assert apply_verdict_floor(answer, report.findings).verdict is AnalysisVerdict.LIKELY_PHISHING


def test_a_failure_in_any_authentication_header_is_reported() -> None:
    """The worst result wins, so a pass written above a failure cannot hide it."""
    content = _headers(
        "fixture-only@chase.com",
        PASS.format(d="chase.com")
        + "Authentication-Results: mx.example.net; spf=fail; dkim=none; dmarc=fail "
        "header.from=chase.com\n",
    )
    report = parse_email_headers(content)
    assert (report.spf, report.dkim, report.dmarc) == ("fail", "pass", "fail")
    assert report.results_disagree
    assert ("sender_mismatch", "dmarc=fail", "high") in _found(content, MessageKind.EMAIL)


def test_a_second_from_header_cannot_realign_the_sender() -> None:
    """An added From matching the Reply-To or the DMARC domain still leaves the mismatch."""
    original = (
        "Authentication-Results: mx.example.net; spf=pass; dkim=pass; dmarc=pass "
        "header.from=microsoft.com\n"
        "From: IT <fixture-only@microsoft-account-verify.com>\n"
        "Reply-To: fixture-only@desk.example\n\nHi"
    )
    added = "From: IT <fixture-only@microsoft.com>\nFrom: IT <fixture-only@desk.example>\n"
    report = parse_email_headers(added + original)
    assert report.multiple_from
    assert report.reply_to_mismatch
    assert report.misaligned_dmarc_domains == ("microsoft.com",)
    assert _evidence(added + original).sender is None
    after = _found(added + original, MessageKind.EMAIL)
    assert _found(original, MessageKind.EMAIL) <= after
    assert ("sender_mismatch", "more than one From header", "medium") in after


def test_a_display_name_naming_another_address_in_any_from_is_reported() -> None:
    spoof = 'From: "fixture-only@chase.com" <fixture-only@evil.example>\n'
    for content in (
        "From: <fixture-only@desk.example>\n" + spoof + "\nHi",
        # A second From with the shown address must not make the display name "true".
        spoof + "From: <fixture-only@chase.com>\n\nHi",
    ):
        report = parse_email_headers(content)
        assert report.display_name_address_mismatch
        assert report.spoofing_display_name == "fixture-only@chase.com"
        found = _found(content, MessageKind.EMAIL)
        assert ("sender_mismatch", "fixture-only@chase.com", "high") in found
