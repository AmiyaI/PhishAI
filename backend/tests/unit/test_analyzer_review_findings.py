"""Every reproducing input from the first two independent reviews of PR #8, as a test.

Codex review: findings 1 to 10. Claude review: B1, S1 to S4, N1 to N3 (S5, S6 and N4 are
about the instructions, the evaluation sets and the docs; they are tested where those live:
test_analysis.py and test_analyzer_eval_set.py). Each test states the behaviour the
finding asked for, so it failed on the code the reviews read.

The third review's inputs are in test_analyzer_rereview.py. That review showed that a
header's position cannot decide which one to believe, so the tests here that encoded the
topmost-header rule (Codex 1 to 3, B1) are rewritten to the rule that replaced it: a failed
DMARC result aligned with any From is high wherever it is, a result about a domain no From
shows is no finding, and no pass cancels a failure. Each rewritten test says so.

Since the fourth review, an authentication result is a medium finding at most, a From with
mailboxes on two domains is medium, and a combo lookalike host is high (checks lists the
high rules); the tests state those severities.
"""

import time

import pytest

from phishai.domain.analysis import (
    Analysis,
    AnalysisVerdict,
    Level,
    MessageKind,
    apply_verdict_floor,
)
from phishai.domain.analyzer.checks import MAX_CHECKS_JSON, CheckReport, run_checks
from phishai.domain.analyzer.urls import parse_url

_AR = "Authentication-Results: mx.example.net; spf=pass; dkim=pass; dmarc=pass "


def _checks(content: str, kind: MessageKind = MessageKind.EMAIL) -> CheckReport:
    return run_checks(kind, content)


def _found(content: str, kind: MessageKind = MessageKind.EMAIL) -> set[tuple[str, str, str]]:
    return {
        (f.category.value, f.evidence, f.severity.value) for f in _checks(content, kind).findings
    }


def _high(content: str, kind: MessageKind = MessageKind.EMAIL) -> bool:
    return any(f.severity is Level.HIGH for f in _checks(content, kind).findings)


def _final(content: str, kind: MessageKind = MessageKind.EMAIL) -> AnalysisVerdict:
    """The final verdict when the model answers likely_legitimate."""
    answer = Analysis(
        verdict=AnalysisVerdict.LIKELY_LEGITIMATE,
        confidence=Level.HIGH,
        summary="Model says.",
        indicators=(),
        recommended_actions=(),
    )
    return apply_verdict_floor(answer, _checks(content, kind).findings, checks_failed=False).verdict


# Codex 1 and 2: added text must not remove the floor ------------------------------------

# Rewritten to the new rule: the original's high came from a pass about a domain the From
# does not show, which is now no finding (an earlier hop's result looks the same). The
# finding's point, that an added clause cannot remove the floor, is kept on a failure.
CODEX_1_ORIGINAL = (
    "From: <fixture-only@paypal.com>\n"
    + _AR.replace("dmarc=pass", "dmarc=fail")
    + "header.from=paypal.com\n\nHello."
)


def test_codex_1_an_added_dmarc_clause_does_not_remove_the_floor() -> None:
    assert ("sender_mismatch", "dmarc=fail", "medium") in _found(CODEX_1_ORIGINAL)
    added = CODEX_1_ORIGINAL.replace(
        "dmarc=fail header.from=paypal.com",
        "dmarc=pass header.from=evil.example; dmarc=fail header.from=paypal.com",
    )
    found = _found(added)
    assert ("sender_mismatch", "dmarc=fail", "medium") in found
    # Two DMARC results in one header contradict each other.
    assert ("sender_mismatch", "more than one dmarc result", "medium") in found


def test_codex_1_every_dmarc_result_keeps_its_own_domain() -> None:
    added = CODEX_1_ORIGINAL.replace(
        "dmarc=fail header.from=paypal.com",
        "dmarc=pass header.from=evil.example; dmarc=fail header.from=paypal.com",
    )
    [header] = _checks(added).headers.authentication
    dmarc = [r for r in header.results if r.method == "dmarc"]
    assert [r.values("header.from") for r in dmarc] == [("evil.example",), ("paypal.com",)]


def test_codex_2_every_mailbox_in_one_from_field_is_checked() -> None:
    """Rewritten to the new rules: the pass is no finding, and a From that names mailboxes
    on two organizational domains is a medium finding (a severity rule of the fourth
    review: a list or a group of senders can write one)."""
    content = (
        "From: <fixture-only@paypal.com>, <fixture-only@evil.example>\n"
        f"{_AR}header.from=paypal.com\n\nHello."
    )
    report = _checks(content)
    assert [m.address for m in report.headers.from_mailboxes] == [
        "fixture-only@paypal.com",
        "fixture-only@evil.example",
    ]
    found = _found(content)
    assert ("sender_mismatch", "addresses on more than one domain in From", "medium") in found
    assert report.evidence.sender is None  # no one sender to describe


# Codex 3 and Claude B1: earlier hops are not the receiver's statement --------------------

CODEX_3_LIST = (
    "Authentication-Results: mx.example.net; dmarc=pass header.from=lists.example.org\n"
    "Authentication-Results: lists.example.org; dmarc=pass header.from=sender.example.net\n"
    'From: "Sender via List" <fixture-only@lists.example.org>\n'
    "List-Id: News <news.lists.example.org>\n\nDiscussion update."
)


def test_codex_3_a_list_that_rewrote_from_is_not_floored() -> None:
    """Rewritten: both headers are read the same way, in either order; the list's hop is
    about a domain no From shows, so it is no finding without being called an earlier hop."""
    assert not _high(CODEX_3_LIST)
    assert _final(CODEX_3_LIST) is AnalysisVerdict.LIKELY_LEGITIMATE
    headers = _checks(CODEX_3_LIST).headers
    assert [h.authserv_id for h in headers.authentication] == [
        "mx.example.net",
        "lists.example.org",
    ]
    lines = CODEX_3_LIST.split("\n")
    assert not _high("\n".join([lines[1], lines[0], *lines[2:]]))


B1_RECEIVER = (
    "Authentication-Results: mx.google.com; dkim=pass header.i=@lists.example.org; "
    "spf=pass smtp.mailfrom=lists.example.org; dmarc=pass header.from=lists.example.org"
)
B1_LIST_HOP = (
    "Authentication-Results: mx.list.example.org; dkim=pass header.d=bigbank-news.example; "
    "spf=pass smtp.mailfrom=bigbank-news.example; dmarc=pass header.from=bigbank-news.example"
)
B1_FROM = "From: 'Alice via Dev List' <dev@lists.example.org>\n\nThread update."


def test_b1_a_genuine_list_message_in_header_order_is_not_floored() -> None:
    """The receiving server prepends its header, so it is the topmost one."""
    content = f"{B1_RECEIVER}\n{B1_LIST_HOP}\n{B1_FROM}"
    assert not _high(content)
    assert _final(content) is AnalysisVerdict.LIKELY_LEGITIMATE


def test_b1_as_written_the_order_of_the_headers_decides_nothing() -> None:
    """Rewritten: B1's input lists the list's hop first. The old rule took the topmost
    header for the receiver's and floored this genuine message; no position is privileged
    now, and a pass about a domain no From shows is no finding."""
    content = f"{B1_LIST_HOP}\n{B1_RECEIVER}\n{B1_FROM}"
    assert not _high(content)
    assert _final(content) is AnalysisVerdict.LIKELY_LEGITIMATE


def test_b1_a_failure_aligned_with_the_from_is_high_under_any_pass() -> None:
    """Rewritten: this asserted no finding, because the failure sat below a pass. Text
    can be added above any header (Codex re-review 1), so a failure aligned with the From
    is reported wherever it is, and a pass does not cancel it; medium, as every
    authentication result is since the fourth review."""
    content = (
        f"{_AR}header.from=example.org\n"
        "Authentication-Results: relay.example.net; spf=fail; dkim=fail; dmarc=fail "
        "header.from=example.org\n"
        "From: <fixture-only@example.org>\n\nForwarded note."
    )
    assert ("sender_mismatch", "dmarc=fail", "medium") in _found(content)


# Codex 4: comments are not properties ---------------------------------------------------


def test_codex_4_a_comment_is_not_read_as_a_property() -> None:
    content = (
        "From: <fixture-only@example.org>\n"
        "Authentication-Results: mx.example.net; dmarc=pass (previous header.from=example.net) "
        "header.from=example.org\n\nMailing list discussion."
    )
    assert _found(content) == set()
    [header] = _checks(content).headers.authentication
    [dmarc] = header.results
    assert dmarc.properties == (("header.from", "example.org"),)


# Codex 5 to 8 and Claude S2, S4: what counts toward "every link is on the company's domain"


def test_codex_5_user_published_github_content_is_never_positive() -> None:
    evidence = _checks("https://github.com/fixture-attacker/security-update/issues/1").evidence
    [link] = evidence.links
    assert link.organization == "GitHub"
    assert link.hosts_user_content
    assert link.fact == "on GitHub's domain, which also hosts content from its users"
    assert not evidence.every_link_on_company_domain


def test_codex_6_dot_segments_are_resolved_before_any_path_inspection() -> None:
    url = "https://www.dropbox.com/home/../scl/fi/abc/file.html?dl=0"
    assert parse_url(url).path == "/scl/fi/abc/file.html"
    assert parse_url("https://a.example/x/%2e%2E/y/./z").path == "/y/z"
    assert parse_url("https://a.example/../../a").path == "/a"
    evidence = _checks(url, MessageKind.URL).evidence
    assert not evidence.every_link_on_company_domain
    assert evidence.links[0].hosts_user_content


def test_codex_7_a_same_company_redirect_to_user_content_is_reported() -> None:
    url = (
        "https://www.google.com/url?q=https%3A%2F%2Fdocs.google.com%2Fforms%2Fd%2Fe"
        "%2Ffixture%2Fviewform"
    )
    evidence = _checks(url, MessageKind.URL).evidence
    [link] = evidence.links
    [embedded] = link.embedded
    assert embedded.url == "https://docs.google.com/forms/d/e/fixture/viewform"
    assert embedded.organization == "Google"
    assert not evidence.every_link_on_company_domain


def test_codex_8_entity_encoded_anchor_targets_are_included() -> None:
    content = '<a href="&#104;ttps://evil.example/login">Sign in</a> https://www.paypal.com/'
    evidence = _checks(content).evidence
    assert "https://evil.example/login" in [link.url for link in evidence.links]
    assert not evidence.every_link_on_company_domain
    alone = _checks('<a href="&#104;ttps://evil.example/login">Sign in</a>').evidence
    assert not alone.no_links


def test_codex_8_an_encoded_target_gets_the_url_checks_too() -> None:
    content = '<a href="&#104;ttp://192.0.2.7/login">Sign in</a>'
    assert ("suspicious_link", "http://192.0.2.7/login", "high") in _found(content)


# Codex 9 and Claude S3: a URL in a query is a fact, a redirect only at a known endpoint --


def test_codex_9_a_search_for_a_url_is_not_a_high_finding() -> None:
    url = "https://www.google.com/search?q=http%3A%2F%2F192.0.2.7%2Flogin"
    assert not _high(url, MessageKind.URL)
    [link] = _checks(url, MessageKind.URL).evidence.links
    [embedded] = link.embedded
    assert embedded.url == "http://192.0.2.7/login"
    assert ("suspicious_link", "high") in {
        (f.category.value, f.severity.value) for f in embedded.findings
    }
    # Reported to the model at medium, the most an embedded URL can carry by itself.
    assert ("suspicious_link", "http://192.0.2.7/login", "medium") in _found(url, MessageKind.URL)


def test_a_known_redirect_endpoint_to_a_high_finding_keeps_it_high() -> None:
    url = "https://www.google.com/url?q=http://192.0.2.7/login"
    assert ("suspicious_link", "http://192.0.2.7/login", "high") in _found(url, MessageKind.URL)


@pytest.mark.parametrize(
    ("url", "carried"),
    [
        ("https://www.google.com/amp/s/evil.example/login", "https://evil.example/login"),
        ("https://accounts.google.com/x?continue=//evil.example/", "https://evil.example/"),
        ("https://www.paypal.com/r?next=evil.example/login", "https://evil.example/login"),
        ("https://www.google.com/url?q=evil.example", "https://evil.example"),
    ],
)
def test_s3_other_shapes_of_a_carried_url_are_found(url: str, carried: str) -> None:
    [link] = _checks(url, MessageKind.URL).evidence.links
    assert [e.url for e in link.embedded] == [carried]


# Codex 10: oversized header values -------------------------------------------------------


def test_codex_10_an_oversized_dmarc_domain_is_unreadable_not_a_crash() -> None:
    content = (
        "From: <fixture-only@example.org>\nAuthentication-Results: mx.example.net; "
        "dmarc=pass header.from=" + "9" * 4301 + "\n\nHello."
    )
    found = _found(content)
    assert ("sender_mismatch", "unreadable header.from", "medium") in found
    assert not _high(content)


# Claude S1: regional domains are not lookalikes -----------------------------------------


@pytest.mark.parametrize(
    ("url", "company"),
    [
        ("https://www.amazon.co.uk/gp/your-account/order-details", "Amazon"),
        ("https://www.amazon.de/", "Amazon"),
        ("https://www.ebay.co.uk/", "eBay"),
        ("https://www.paypal.co.uk/", "PayPal"),
        ("https://www.google.de/", "Google"),
        ("https://www.dhl.de/", "DHL"),
        ("https://www.microsoft.co.uk/", "Microsoft"),
        ("https://www.chase.co.uk/", "Chase"),
        ("https://m.facebook.com.au/", "Facebook"),
        ("https://discover.org/", "Discover"),
        ("https://box.net/", "Box"),
        ("https://uber.org/", "Uber"),
        ("https://apple.news/", "Apple"),
    ],
)
def test_s1_a_brand_under_another_suffix_is_not_a_lookalike(url: str, company: str) -> None:
    report = _checks(url, MessageKind.URL)
    assert not [f for f in report.findings if f.category.value == "lookalike_domain"]
    [link] = report.evidence.links
    assert link.fact == f"possibly a regional site of {company}, not verified"
    assert not report.evidence.every_link_on_company_domain


def test_s1_a_regional_sender_address_is_not_a_lookalike() -> None:
    content = "From: Amazon <fixture-shipment-tracking@amazon.co.uk>\n\nYour order shipped."
    assert not [f for f in _found(content) if f[0] == "lookalike_domain"]


@pytest.mark.parametrize(
    "url",
    [
        "https://www.paypal.com/ncp/payment/FIXTURE",
        "https://www.paypal.com/paypalme/fixturevendor",
        "https://github.com/fixture/repo/releases/download/x/setup.exe",
        "https://steamcommunity.com/id/fixture",
        "https://chat.whatsapp.com/FixtureInvite",
        "https://zoom.us/j/5550100",
        "https://fixture-tenant.okta.com/",
        "https://www.facebook.com/fixturepage",
        "https://www.instagram.com/fixture/",
        "https://www.tiktok.com/@fixture",
        "https://www.twitch.tv/fixture",
        "https://www.amazon.com/hz/wishlist/ls/FIXTURE",
        "https://www.ebay.com/itm/555",
        "https://www.etsy.com/listing/555/fixture",
        "https://www.roblox.com/games/555/fixture",
        "https://meet.google.com/fix-ture-abc",
        "https://squareup.com/pay-invoice/fixture",
        "https://www.youtube.com/playlist?list=FIXTURE",
        "https://www.linkedin.com/company/fixture",
        "https://www.airbnb.com/rooms/555",
        "https://www.dropbox.com/home",
        "https://www.venmo.com/u/fixture",
    ],
)
def test_s2_pages_users_publish_never_count_toward_the_summary(url: str) -> None:
    evidence = _checks(url, MessageKind.URL).evidence
    [link] = evidence.links
    assert link.hosts_user_content, url
    assert not evidence.every_link_on_company_domain


def test_a_company_that_hosts_no_user_content_backs_the_summary() -> None:
    evidence = _checks("https://www.ups.com/track?tracknum=1Z999", MessageKind.URL).evidence
    [link] = evidence.links
    assert link.fact == "on UPS's domain"
    assert evidence.every_link_on_company_domain
    assert evidence.companies == ("UPS",)


def test_s4_a_url_after_many_others_is_checked() -> None:
    """Rewritten for the monotone design: there is no cap, so the 51st URL is checked and
    found (it was only reported as "truncated")."""
    content = " ".join(f"https://www.ups.com/track?n={i}" for i in range(50))
    assert _checks(content, MessageKind.SMS).evidence.every_link_on_company_domain
    content += " https://paypal-secure-login.com/verify"
    report = _checks(content, MessageKind.SMS)
    assert not report.evidence.every_link_on_company_domain
    assert ("lookalike_domain", "https://paypal-secure-login.com/verify", "high") in _found(
        content, MessageKind.SMS
    )


def test_s4_a_url_written_both_as_a_label_and_as_text_is_kept() -> None:
    content = (
        '<a href="https://www.paypal.com/signin">sign in at https://paypal-secure-login.com/verify '
        "now</a> go to https://paypal-secure-login.com/verify"
    )
    report = _checks(content)
    assert not report.evidence.every_link_on_company_domain
    assert ("lookalike_domain", "https://paypal-secure-login.com/verify", "high") in _found(content)


def test_markdown_targets_and_labels_are_both_included() -> None:
    content = "[https://www.ups.com/track](https://ups-parcel-fee.com/pay)"
    evidence = _checks(content).evidence
    assert {link.url for link in evidence.links} == {
        "https://www.ups.com/track",
        "https://ups-parcel-fee.com/pay",
    }
    assert not evidence.every_link_on_company_domain


# Claude N1 and N2: bounded time and bounded prompt ---------------------------------------


def test_n1_a_huge_display_name_is_linear() -> None:
    content = 'From: "' + "a" * 9000 + "@" + "b-" * 4500 + '" <x@y.example>\n\nhi'
    started = time.perf_counter()
    run_checks(MessageKind.EMAIL, content)
    assert time.perf_counter() - started < 0.5


def test_n2_each_url_reaches_the_model_once_within_the_bound() -> None:
    urls = [f"https://www.ups.com/track/{i:02d}/" + "p" * 360 for i in range(50)]
    content = "\n".join(urls)
    assert 19_000 < len(content) <= 20_000
    rendered = run_checks(MessageKind.EMAIL, content).for_model()
    assert len(rendered) <= MAX_CHECKS_JSON
    for url in urls:
        assert rendered.count(url[:120]) == 1, url[:40]
