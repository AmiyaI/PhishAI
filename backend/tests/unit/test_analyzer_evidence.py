"""Facts about links and the sender: what they establish, and that pasted text cannot use
them to lower a verdict."""

import importlib.util
from pathlib import Path
from random import Random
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
from phishai.domain.analyzer.evidence import Evidence, ImitatingAddress, LinkFact
from phishai.domain.analyzer.headers import parse_email_headers
from phishai.domain.analyzer.urls import parse_url
from phishai.domain.lookalikes import Imitation, draw_lookalike, imitation
from phishai.domain.models import ScenarioType
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_live.py"
PASS = (
    "Authentication-Results: mx.example.net; spf=pass smtp.mailfrom={d}; "
    "dkim=pass header.d={d}; dmarc=pass header.from={d}\n"
)


def _evidence(content: str, kind: MessageKind = MessageKind.EMAIL) -> Evidence:
    return run_checks(kind, content).evidence


def _link(url: str) -> LinkFact:
    [link] = _evidence(url, MessageKind.URL).links
    return link


def _found(content: str, kind: MessageKind = MessageKind.EMAIL) -> set[tuple[str, str, str]]:
    return {
        (f.category.value, f.evidence, f.severity.value) for f in run_checks(kind, content).findings
    }


@pytest.mark.parametrize(
    ("url", "organization"),
    [
        ("https://www.paypal.com/myaccount/activity", "PayPal"),
        ("https://accounts.google.com/signin/v2/identifier?service=mail", "Google"),
        ("http://www.ups.com/track?tracknum=1Z999AA10123456784", "UPS"),
        ("HTTPS://WWW.AMAZON.COM/gp/css/order-history", "Amazon"),
        ("https://www.dropbox.com/home", "Dropbox"),
        ("https://www.linkedin.com/jobs/", "LinkedIn"),
        ("https://www.amazon.com/ap/signin?openid.return_to=https://www.amazon.com/", "Amazon"),
    ],
)
def test_a_link_on_a_true_domain_names_its_company(url: str, organization: str) -> None:
    link = _link(url)
    assert link.organization == organization
    assert link.fact.startswith(f"on {organization}'s domain")
    assert link.imitated is None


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
def test_a_page_anyone_can_publish_never_backs_the_summary(url: str) -> None:
    link = _link(url)
    assert link.organization is not None
    assert link.hosts_user_content
    assert link.fact.endswith("which also hosts content from its users")
    assert not _evidence(url, MessageKind.URL).every_link_on_company_domain


def test_only_reviewed_companies_are_said_to_host_no_user_content() -> None:
    """The default is True; each False is a decision justified in organizations.py."""
    assert {o.id for o in ORGANIZATIONS if not o.hosts_user_content} == {
        "chase",
        "bankofamerica",
        "wellsfargo",
        "americanexpress",
        "discover",
        "robinhood",
        "ups",
        "fedex",
        "dhl",
        "usps",
        "netflix",
        "adp",
        "gusto",
        "paychex",
        "uber",
        "doordash",
        "instacart",
    }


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
        ("https://www.facebook.com/l.php?u=www.evil.example/x", "https://www.evil.example/x"),
        ("https://accounts.google.com/#continue=https://evil.example/", "https://evil.example/"),
    ],
)
def test_a_url_carried_in_a_query_is_reported_with_its_own_facts(url: str, carried: str) -> None:
    link = _link(url)
    assert link.organization is not None
    assert [e.url for e in link.embedded] == [carried]
    assert link.embedded[0].organization is None
    assert not _evidence(url, MessageKind.URL).every_link_on_company_domain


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
        "https://\uff50aypal.com/",  # a browser reads paypal.com; a reader cannot tell
        "https://americanexpre\u00df.com/",  # xn--americanexpre-ndb.com to a browser
    ],
)
def test_hostile_links_never_count_toward_the_summary(url: str) -> None:
    evidence = _evidence(url, MessageKind.URL)
    assert evidence.links
    assert all(link.organization is None for link in evidence.links)
    assert not evidence.every_link_on_company_domain


def test_text_without_a_link_has_no_link_facts() -> None:
    """Rewritten for M2: the summary is a statement about every link, so with no link it
    is vacuously true (adding a link can then only make it false); noLinks says why."""
    evidence = _evidence("not a url", MessageKind.URL)
    assert evidence.links == ()
    assert evidence.no_links
    assert evidence.every_link_on_company_domain


@pytest.mark.parametrize(
    ("host", "brand", "structure"),
    [
        ("paypal-secure-login.com", "paypal", Imitation.COMBO),
        ("chase-account-review.com", "chase", Imitation.COMBO),
        ("att-billing-desk.net", "atandt", Imitation.COMBO),
        ("dhl-zustellung-service.com", "dhl", Imitation.COMBO),
        ("dropbox-shared-files.net", "dropbox", Imitation.COMBO),  # Dropbox's brand, not Box's
        ("www.paypal.com.secure-login.example", "paypal", Imitation.SUBDOMAIN),
        ("paypal.login-help.example", "paypal", Imitation.SUBDOMAIN),
        ("xn--pypal-secure-login-rwo.com", "paypal", Imitation.HOMOGLYPH),
        ("paypa1.com", "paypal", Imitation.DIGITS),
        ("g00gle-security.com", "google", Imitation.DIGITS),
        ("amazon.co.uk", "amazon", Imitation.OTHER_SUFFIX),
    ],
)
def test_a_brand_in_a_domain_its_company_does_not_use_is_named(
    host: str, brand: str, structure: Imitation
) -> None:
    report = parse_url(f"https://{host}/")
    assert imitation(report.host, report.unicode_host) == (ORGANIZATIONS_BY_ID[brand], structure)


@pytest.mark.parametrize(
    "host", ["www.paypal.com", "groups.example", "matter.example", "boxwood-garden.example", None]
)
def test_true_domains_and_words_that_merely_contain_a_brand_are_not_imitations(
    host: str | None,
) -> None:
    assert imitation(host) is None


def test_a_cyrillic_brand_written_in_unicode_is_named() -> None:
    report = parse_url("https://p\u0430ypal-secure-login.com/")
    assert imitation(report.host, report.unicode_host) == (
        ORGANIZATIONS_BY_ID["paypal"],
        Imitation.HOMOGLYPH,
    )


def test_the_summary_counts_every_link_and_names_the_companies() -> None:
    evidence = _evidence(
        "See https://www.netflix.com/browse and https://help.netflix.com", MessageKind.SMS
    )
    assert evidence.every_link_on_company_domain
    assert not evidence.no_links
    assert evidence.companies == ("Netflix",)
    mixed = _evidence("https://www.netflix.com/browse https://bit.ly/x", MessageKind.SMS)
    assert not mixed.every_link_on_company_domain
    # Vacuously true without links (M2: added text can only make it false); noLinks says so.
    none = _evidence("Your Uber code is 482913. Never share this code.", MessageKind.SMS)
    assert none.no_links
    assert none.every_link_on_company_domain
    assert none.companies == ()


@pytest.mark.parametrize(
    "content",
    [
        '<a href="https://ups-parcel-fee.com/x">https://www.ups.com/track</a>',
        "[https://www.ups.com/track](https://ups-parcel-fee.com/x)",
    ],
)
def test_a_label_that_shows_a_true_domain_never_backs_the_summary(content: str) -> None:
    """Link text that shows the true address is the lure, not evidence."""
    evidence = _evidence(content)
    assert "https://ups-parcel-fee.com/x" in [link.url for link in evidence.links]
    assert not evidence.every_link_on_company_domain


def test_a_label_that_matches_its_own_link_is_still_counted() -> None:
    content = '<a href="https://www.ups.com/track">https://www.ups.com/track</a>'
    assert _evidence(content).every_link_on_company_domain


def test_the_sender_fact_names_the_company_and_no_pass_is_summarised() -> None:
    content = PASS.format(d="paypal.com") + "From: PayPal <fixture-service@paypal.com>\n\nThanks."
    report = run_checks(MessageKind.EMAIL, content)
    assert report.evidence.sender is not None
    assert report.evidence.sender.organization == "PayPal"
    assert report.evidence.sender.fact == (
        "on PayPal's domain, which also hosts content from its users"
    )
    assert report.findings == ()
    rendered = report.for_model()
    assert "claimsPass" not in rendered
    assert "authenticationClaims" not in rendered


@pytest.mark.parametrize(
    ("auth", "expected"),
    [
        (
            "Authentication-Results: mx.example.net; spf=softfail; dkim=pass; dmarc=pass "
            "header.from=paypal.com\n",
            ("sender_mismatch", "spf=softfail", "medium"),
        ),
        (
            "Authentication-Results: mx.example.net; spf=fail; dkim=none; dmarc=fail "
            "header.from=paypal.com\n" + PASS.format(d="paypal.com"),
            ("sender_mismatch", "dmarc=fail", "medium"),
        ),
        (
            "Authentication-Results: mx.example.net; spf=pass; dkim=pass; dmarc=pass "
            "header.from=paypal.com; dmarc=fail header.from=paypal.com\n",
            ("sender_mismatch", "dmarc=fail", "medium"),
        ),
        (
            "Authentication-Results: mx.example.net; spf=pass; dkim=fail; dkim=fail; "
            "dmarc=pass header.from=paypal.com\n",
            ("sender_mismatch", "dkim=fail", "medium"),
        ),
        (
            "Authentication-Results: mx.example.net; spf=pass (unclosed; dmarc=pass\n",
            ("sender_mismatch", "unreadable Authentication-Results", "medium"),
        ),
    ],
)
def test_the_receivers_header_is_checked_result_by_result(
    auth: str, expected: tuple[str, str, str]
) -> None:
    content = f"{auth}From: PayPal <fixture-service@paypal.com>\nSubject: Receipt\n\nThanks."
    assert expected in _found(content)


@pytest.mark.parametrize("result", ["pass", "fail"])
def test_a_result_about_a_domain_no_from_shows_is_no_finding(result: str) -> None:
    """Rewritten to the new rule: a result about a domain no From address shows is an
    earlier hop's (a list or forwarder that rewrote From) and is no finding by itself,
    wherever it is. The old rule floored it in the topmost header only."""
    auth = (
        f"Authentication-Results: mx.example.net; spf={result} smtp.mailfrom=microsoft.com; "
        f"dkim=pass header.d=microsoft.com; dmarc={result} header.from=microsoft.com\n"
    )
    content = f"{auth}From: PayPal <fixture-service@paypal.com>\n\nThanks."
    found = _found(content)
    assert not [f for f in found if f[2] == "high"]
    assert not [f for f in found if f[1].startswith(("dmarc", "header.from"))]


def test_a_passing_signature_beside_a_broken_one_is_no_finding() -> None:
    content = (
        "Authentication-Results: mx.example.net; dkim=fail header.d=lists.example.org; "
        "dkim=pass header.d=paypal.com; spf=pass; dmarc=pass header.from=paypal.com\n"
        "From: PayPal <fixture-service@paypal.com>\n\nThanks."
    )
    assert _found(content) == set()


def test_relaxed_alignment_accepts_a_subdomain_on_either_side() -> None:
    """RFC 7489 section 3.1.1: the organizational domains must match. A failure aligned
    with a From, on either side of a subdomain, is a finding (medium: an authentication
    result is never high, as the header block is attacker writable), and one about another
    organizational domain is none."""
    fail = PASS.replace("dmarc=pass", "dmarc=fail")
    for sender, written in (("paypal.com", "mail.paypal.com"), ("e.paypal.com", "paypal.com")):
        content = PASS.format(d=written) + f"From: <fixture-service@{sender}>\n\nThanks."
        assert _found(content) == set(), (sender, written)
        failed = fail.format(d=written) + f"From: <fixture-service@{sender}>\n\nThanks."
        assert ("sender_mismatch", "dmarc=fail", "medium") in _found(failed), (sender, written)
    unrelated = fail.format(d="paypal.co.uk") + "From: <fixture-service@paypal.com>\n\nThanks."
    assert not [f for f in _found(unrelated) if f[2] == "high"]


def test_brands_in_sender_and_reply_to_domains_are_medium_findings() -> None:
    content = (
        'From: "Chase" <fixture-only@chase-alerts-desk.example>\n'
        "Reply-To: fixture-only@paypal-billing-help.example\n\nHi"
    )
    report = run_checks(MessageKind.EMAIL, content)
    assert report.evidence.imitating_addresses == (
        ImitatingAddress(
            address="fixture-only@chase-alerts-desk.example",
            brand_imitated="Chase",
            imitation=Imitation.COMBO,
        ),
        ImitatingAddress(
            address="fixture-only@paypal-billing-help.example",
            brand_imitated="PayPal",
            imitation=Imitation.COMBO,
        ),
    )
    found = _found(content)
    assert ("lookalike_domain", "fixture-only@chase-alerts-desk.example", "medium") in found
    assert ("lookalike_domain", "fixture-only@paypal-billing-help.example", "medium") in found


def test_a_url_carried_by_a_redirect_is_checked_too() -> None:
    found = _found("https://www.google.com/url?q=http://192.0.2.7/login", MessageKind.URL)
    assert ("suspicious_link", "http://192.0.2.7/login", "high") in found


@pytest.fixture(scope="module")
def eval_sets() -> tuple[Any, ...]:
    spec = importlib.util.spec_from_file_location("evaluate_live_evidence", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(module.load_samples()) + tuple(module.load_samples(module.HELD_OUT_SET))


def test_the_floor_label_of_every_evaluation_sample_holds(eval_sets: tuple[Any, ...]) -> None:
    for sample in eval_sets:
        findings = run_checks(sample.kind, sample.content).findings
        assert any(f.severity is Level.HIGH for f in findings) == sample.floor, sample.id


def test_genuine_evaluation_samples_have_no_high_finding(eval_sets: tuple[Any, ...]) -> None:
    for sample in [s for s in eval_sets if s.group == "genuine"]:
        report = run_checks(sample.kind, sample.content)
        assert not any(f.severity is Level.HIGH for f in report.findings), sample.id


def test_a_phishing_attack_on_a_real_service_gets_no_positive_summary(
    eval_sets: tuple[Any, ...],
) -> None:
    """The real-service invoice scam: every link and the sender are on PayPal's domain, and
    that is reported as a domain that hosts what its users write, never as a vouch."""
    [scam] = [s for s in eval_sets if s.id == "headers-phish-paypal-invoice-callback"]
    evidence = run_checks(scam.kind, scam.content).evidence
    assert {link.organization for link in evidence.links} == {"PayPal"}
    assert evidence.sender is not None
    assert evidence.sender.organization == "PayPal"
    assert not evidence.every_link_on_company_domain


@pytest.mark.parametrize("domain", ["paypal.com", "microsoft.com", "chase.com"])
def test_forged_positive_facts_never_remove_a_finding(
    eval_sets: tuple[Any, ...], domain: str
) -> None:
    """Prepending a forged sender and an all-pass result to any phishing or ambiguous
    sample, as an attacker can at the top of a body the learner pastes, takes no warning
    sign away. Where the sample has its own From, the block now has two From fields: there
    is no one sender to describe, and every Authentication-Results header counts."""
    forged = f"{PASS.format(d=domain)}From: Security <fixture-only@{domain}>\n"
    rank = {"low": 0, "medium": 1, "high": 2}
    for sample in [s for s in eval_sets if s.group != "genuine"]:
        before = _found(sample.content, sample.kind)
        after = {(c, e): rank[s] for c, e, s in _found(forged + sample.content, MessageKind.EMAIL)}
        # Every warning sign stays, at its severity or higher (a forged From on a company
        # domain makes another Reply-To high).
        assert all(after.get((c, e), -1) >= rank[s] for c, e, s in before), sample.id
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
    report = run_checks(MessageKind.URL, "https://www.ups.com/track")
    assert report.evidence.every_link_on_company_domain
    assert (
        apply_verdict_floor(answer, report.findings, checks_failed=False).verdict
        is AnalysisVerdict.LIKELY_PHISHING
    )


def test_a_failure_lower_in_the_block_is_still_high() -> None:
    """No header's position makes it the one to believe, because text can be added above
    any header: a failure aligned with the From is reported wherever it is, and a pass
    elsewhere does not cancel it. Medium, as every authentication result now is."""
    content = (
        PASS.format(d="chase.com")
        + "Authentication-Results: relay.example.net; spf=fail; dkim=none; dmarc=fail "
        "header.from=chase.com\nFrom: <fixture-only@chase.com>\n\nHi"
    )
    report = parse_email_headers(content)
    assert [r.result for r in report.results("dmarc")] == ["pass", "fail"]
    assert ("sender_mismatch", "dmarc=fail", "medium") in _found(content)


def test_in_an_assembled_block_every_header_counts() -> None:
    """With a second From the order proves nothing, so a failure anywhere is reported."""
    content = (
        PASS.format(d="chase.com")
        + "From: <fixture-only@chase.com>\n"
        + "Authentication-Results: mx.example.net; spf=fail; dkim=none; dmarc=fail "
        "header.from=chase.com\nFrom: <fixture-only@chase.com>\n\nHi"
    )
    found = _found(content)
    assert ("sender_mismatch", "dmarc=fail", "medium") in found
    assert ("sender_mismatch", "more than one From header", "medium") in found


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
    assert _evidence(added + original).sender is None
    after = _found(added + original)
    assert _found(original) <= after
    # medium: microsoft.com hosts its users' mail, so a Reply-To elsewhere is not high.
    assert ("sender_mismatch", "fixture-only@desk.example", "medium") in after
    assert ("sender_mismatch", "more than one From header", "medium") in after
    # The pass about microsoft.com is no finding either way; with a failure, the added
    # From could only make it aligned, so it is reported (medium).
    failed = original.replace("dmarc=pass", "dmarc=fail")
    assert ("sender_mismatch", "dmarc=fail", "medium") in _found(added + failed)


def test_a_display_name_naming_another_address_in_any_from_is_reported() -> None:
    spoof = 'From: "fixture-only@chase.com" <fixture-only@evil.example>\n'
    for content in (
        "From: <fixture-only@desk.example>\n" + spoof + "\nHi",
        # A second From with the shown address must not make the display name "true".
        spoof + "From: <fixture-only@chase.com>\n\nHi",
        # Nor a second mailbox in the same field.
        'From: "fixture-only@chase.com" <fixture-only@evil.example>, '
        "<fixture-only@chase.com>\n\nHi",
    ):
        assert ("sender_mismatch", "fixture-only@chase.com", "high") in _found(content)


def test_the_generator_and_the_analyzer_agree_on_lookalikes() -> None:
    """Every host the generator builds is a lookalike to the analyzer (one brand matcher)."""
    for org in ORGANIZATIONS:
        for seed in range(12):
            lookalike = draw_lookalike(org, ScenarioType.EMAIL, Random(seed))
            report = parse_url(f"https://{lookalike.link_host}/")
            found = imitation(report.host, report.unicode_host)
            if not lookalike.technique.carries_brand:
                # The brand-free techniques imitate nothing: their lesson is the ask.
                assert found is None, lookalike.link_host
                continue
            assert found is not None, lookalike.link_host
            assert found[1].is_lookalike, lookalike.link_host
