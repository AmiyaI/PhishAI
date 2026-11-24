import pytest

from phishai.domain.analysis import AnalysisIndicator, Level, MessageKind
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.analyzer.headers import HeaderReport, parse_email_headers
from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.urls import extract_urls
from phishai.domain.models import IndicatorCategory

HEADERS = """\
Return-Path: <bounce@mailer.bulk-sender.test>
Authentication-Results: mx.recipient.example; spf=fail smtp.mailfrom=bulk-sender.test;
 dkim=none; dmarc=fail header.from=fernhill.example
From: "Fernhill Savings" <alerts@fernhill.example>
Reply-To: help@fernhill-support.test
Subject: Action required

Body text here with https://fernhill-support.test/login
"""


def test_compare_link_text_flags_html_mismatch() -> None:
    html = '<p>Go to <a href="https://evil.test/login">https://fernhill.example/login</a></p>'
    [link] = compare_link_text(html)
    assert link.text == "https://fernhill.example/login"
    assert link.href == "https://evil.test/login"
    assert link.text_domain == "fernhill.example"
    assert link.href_domain == "evil.test"
    assert link.mismatch


def test_compare_link_text_handles_markdown_and_plain_labels() -> None:
    md = "[fernhill.example](https://fernhill.example/a) and [Click here](https://evil.test/x)"
    first, second = compare_link_text(md)
    assert not first.mismatch
    assert second.text_domain is None
    assert not second.mismatch
    assert second.href_domain == "evil.test"


def test_compare_link_text_ignores_anchors_without_href_and_nested_tags() -> None:
    html = '<a name="top">Top</a><a href="https://a.test/"><b>a.test</b> home</a>'
    [link] = compare_link_text(html)
    assert link.text == "a.test home"
    assert not link.mismatch


def test_compare_link_text_returns_empty_without_links() -> None:
    assert compare_link_text("no links here") == []


def test_compare_link_text_reads_every_link() -> None:
    """Rewritten for the monotone design: no cap on what is checked (it was 50 links)."""
    md = " ".join(f"[x{i}](https://a{i}.test/)" for i in range(100))
    assert len(compare_link_text(md)) == 100


def _results(report: HeaderReport, method: str) -> list[str]:
    return [r.result for r in report.results(method)]


def test_parse_email_headers_detects_mismatches_and_auth_failures() -> None:
    report = parse_email_headers(HEADERS)
    assert report.headers_found
    assert report.from_address == "alerts@fernhill.example"
    assert report.from_display_name == "Fernhill Savings"
    assert [m.address for m in report.reply_to] == ["help@fernhill-support.test"]
    assert [m.address for m in report.return_path] == ["bounce@mailer.bulk-sender.test"]
    found = _found(HEADERS)
    assert ("sender_mismatch", "help@fernhill-support.test", "medium") in found
    assert ("sender_mismatch", "bounce@mailer.bulk-sender.test", "low") in found
    assert _results(report, "spf") == ["fail"]
    assert _results(report, "dkim") == ["none"]
    assert _results(report, "dmarc") == ["fail"]


def test_parse_email_headers_matching_domains_and_passing_auth() -> None:
    text = (
        "Authentication-Results: mx.example; spf=pass; dkim=pass; dmarc=pass\n"
        "From: Tessera <billing@tesseracloud.example>\n"
        "Reply-To: support@help.tesseracloud.example\n"
        "Return-Path: <bounces@tesseracloud.example>\n\nHi"
    )
    report = parse_email_headers(text)
    assert [_results(report, m) for m in ("spf", "dkim", "dmarc")] == [["pass"]] * 3
    assert run_checks(MessageKind.EMAIL, text).findings == ()


def test_display_name_spoofing_an_address_is_detected() -> None:
    content = 'From: "billing@tesseracloud.example" <x@evil.test>\n\nhi'
    assert ("sender_mismatch", "billing@tesseracloud.example", "high") in _found(content)


def test_parse_email_headers_without_headers() -> None:
    report = parse_email_headers("Hi Sam, are we still on for lunch?")
    assert not report.headers_found
    assert report.from_address is None
    assert report.authentication == ()


def _found(content: str, kind: MessageKind = MessageKind.EMAIL) -> set[tuple[str, str, str]]:
    return {
        (f.category.value, f.evidence, f.severity.value) for f in run_checks(kind, content).findings
    }


def test_every_check_runs_on_every_message() -> None:
    report = run_checks(MessageKind.SMS, HEADERS)
    assert [u.url for u in report.urls] == ["https://fernhill-support.test/login"]
    assert report.headers.headers_found
    assert report.links == ()
    assert _found(HEADERS) == {
        ("sender_mismatch", "dmarc=fail", "high"),
        ("sender_mismatch", "spf=fail", "medium"),
        ("sender_mismatch", "help@fernhill-support.test", "medium"),
        ("sender_mismatch", "bounce@mailer.bulk-sender.test", "low"),
    }


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("Sign in: https://fernhill.example@evil.test/login", ("suspicious_link", "high")),
        ("Pay at http://203.0.113.9/pay", ("suspicious_link", "high")),
        ("Visit https://xn--frnhill-q2a.test/", ("lookalike_domain", "medium")),
        ("Visit https://fernhill.com.secure-login.test/", ("lookalike_domain", "high")),
        ("Visit https://\u0431\u0430\u043d\u043a.test/", ("lookalike_domain", "medium")),
        ("Visit https://a.b.c.d.fernhill.test/", ("suspicious_link", "medium")),
        ("Claim at https://prize.xyz/", ("suspicious_link", "medium")),
        ("Plain http://fernhill.example/", ("suspicious_link", "low")),
        (
            '<a href="https://evil.test/x">https://fernhill.example</a>',
            ("suspicious_link", "high"),
        ),
        ('From: "boss@fernhill.example" <x@evil.test>\n\nhi', ("sender_mismatch", "high")),
        ("Sign in: https://evil.test\\@fernhill.example/login", ("suspicious_link", "high")),
        ("Sign in: https://fern%68ill.example/login", ("suspicious_link", "high")),
        ("Pay at http://0xcb.0.113.9/pay", ("suspicious_link", "high")),
        ("Sign in: https://fernhill.example\u200b.evil.test/", ("suspicious_link", "high")),
    ],
    ids=[
        "userinfo",
        "ip-literal",
        "punycode",
        "embedded-domain",
        "non-ascii",
        "deep-subdomains",
        "abused-tld",
        "plain-http",
        "link-text-mismatch",
        "display-name-spoof",
        "backslash",
        "percent-encoded-host",
        "hex-ip",
        "hidden-character",
    ],
)
def test_findings_and_severities(content: str, expected: tuple[str, str]) -> None:
    assert expected in {(c, s) for c, _, s in _found(content)}


def test_mixed_script_host_is_high() -> None:
    assert ("lookalike_domain", "high") in {
        (c, s) for c, _, s in _found("Go to https://p\u0430ypal.test/")
    }


def test_one_finding_per_evidence_at_its_highest_severity() -> None:
    findings = run_checks(MessageKind.SMS, "http://user@198.51.100.4/x").findings
    assert findings == (
        AnalysisIndicator(
            category=IndicatorCategory.SUSPICIOUS_LINK,
            evidence="http://user@198.51.100.4/x",
            severity=Level.HIGH,
        ),
    )


def test_a_bare_pasted_url_is_checked() -> None:
    report = run_checks(MessageKind.URL, "  fernhill.com.verify-account.test/login  ")
    assert [u.host for u in report.urls] == ["fernhill.com.verify-account.test"]
    assert report.findings[0].severity is Level.HIGH
    assert run_checks(MessageKind.URL, "not a url at all").urls == ()
    assert run_checks(MessageKind.SMS, "fernhill.com.verify-account.test/login").urls == ()


def test_clean_message_has_no_findings() -> None:
    assert run_checks(MessageKind.SMS, "Lunch at noon? https://cafe.example/menu").findings == ()


def test_a_markdown_label_and_its_target_are_two_urls() -> None:
    text = "[https://www.paypal.com/signin](https://paypal-secure-login.example/x)"
    assert extract_urls(text) == [
        "https://www.paypal.com/signin",
        "https://paypal-secure-login.example/x",
    ]


@pytest.mark.parametrize(
    ("label", "mismatch"),
    [
        ("contract-draft-v3.pdf", False),  # a file name, not a domain
        ("report.final.docx", False),
        ("www.paypal.com", True),
        ("paypal.com/signin", True),
        ("login.fernhill.example", True),  # a reserved name reads as a domain
    ],
)
def test_a_label_reads_as_a_domain_only_with_a_known_suffix(label: str, mismatch: bool) -> None:
    [link] = compare_link_text(f"[{label}](https://www.dropbox.com/scl/fi/x/file?dl=0)")
    assert link.mismatch is mismatch
