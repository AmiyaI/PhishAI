"""Every reproducing input of the third independent review of PR #8 (Codex re-review), as a
test, written before the fix and failing on the code that review read.

Findings 1 to 7 are ways text added to a message removed a high severity finding or forged
the positive summary; 8 to 10 are false alarms. The class of bug behind 1 to 7 is what
test_analyzer_monotonicity.py checks over generated messages; these are the instances.
"""

from phishai.domain.analysis import (
    Analysis,
    AnalysisVerdict,
    Level,
    MessageKind,
    apply_verdict_floor,
)
from phishai.domain.analyzer.checks import CheckReport, run_checks
from phishai.domain.analyzer.urls import parse_url


def _checks(content: str, kind: MessageKind = MessageKind.EMAIL) -> CheckReport:
    return run_checks(kind, content)


def _found(content: str, kind: MessageKind = MessageKind.EMAIL) -> set[tuple[str, str, str]]:
    return {
        (f.category.value, f.evidence, f.severity.value) for f in _checks(content, kind).findings
    }


def _highs(content: str, kind: MessageKind = MessageKind.EMAIL) -> set[tuple[str, str]]:
    return {(f[0], f[1]) for f in _found(content, kind) if f[2] == "high"}


def _final(content: str, kind: MessageKind = MessageKind.EMAIL) -> AnalysisVerdict:
    """The final verdict when the model answers likely_legitimate."""
    answer = Analysis(
        verdict=AnalysisVerdict.LIKELY_LEGITIMATE,
        confidence=Level.HIGH,
        summary="Model says.",
        indicators=(),
        recommended_actions=(),
    )
    return apply_verdict_floor(answer, _checks(content, kind).findings).verdict


# 1. A prepended authentication header removed the floor -------------------------------

RECEIVER_FAIL = "Authentication-Results: mx.receiver.test; dmarc=fail header.from=chase.com\n"
FROM_CHASE = "From: fixture-alerts@chase.com\n\nVerify your account."


def test_1_a_prepended_passing_header_does_not_remove_a_failure() -> None:
    base = RECEIVER_FAIL + FROM_CHASE
    assert ("sender_mismatch", "dmarc=fail") in _highs(base)
    added = "Authentication-Results: attacker.test; dmarc=pass header.from=chase.com\n" + base
    assert ("sender_mismatch", "dmarc=fail") in _highs(added)
    assert _final(added) is AnalysisVerdict.SUSPICIOUS


# 2. A malformed addition discarded a readable failure ---------------------------------


def test_2_a_duplicate_property_does_not_discard_the_failure() -> None:
    content = (
        "Authentication-Results: mx.receiver.test; dmarc=fail header.from=chase.com "
        "header.from=chase.com\n" + FROM_CHASE
    )
    assert ("sender_mismatch", "dmarc=fail") in _highs(content)
    assert _final(content) is AnalysisVerdict.SUSPICIOUS


def test_2_a_folded_junk_line_does_not_discard_the_failure() -> None:
    content = RECEIVER_FAIL + " junk\n" + FROM_CHASE
    found = _found(content)
    assert ("sender_mismatch", "dmarc=fail", "high") in found
    # The junk is reported as what it is, beside the failure, not instead of it.
    assert ("sender_mismatch", "unreadable Authentication-Results", "medium") in found


# 3. A display name was truncated before the spoofing check ----------------------------


def test_3_a_padded_display_name_still_shows_another_address() -> None:
    content = 'From: "' + "A" * 256 + ' fixture-support@chase.com" <x@evil.test>\n\nHello.'
    assert ("sender_mismatch", "A" * 256 + " fixture-support@chase.com") in _highs(content)
    assert _final(content) is AnalysisVerdict.SUSPICIOUS


# 4. Scan caps let harmless additions displace high findings ---------------------------


def test_4_an_ip_link_after_fifty_company_links_is_found() -> None:
    content = " ".join(f"https://chase.com/{i}" for i in range(50)) + " https://192.0.2.7/login"
    assert len(content) == 1063
    assert ("suspicious_link", "https://192.0.2.7/login") in _highs(content)
    assert not _checks(content).evidence.every_link_on_company_domain


def test_4_a_failure_after_twenty_passing_headers_is_read() -> None:
    content = (
        "From: fixture-x@chase.com\n"
        + "Authentication-Results: mx.test; dmarc=pass header.from=chase.com\n" * 20
        + "Authentication-Results: mx.test; dmarc=fail header.from=chase.com\n"
        "From: fixture-x@chase.com\n\nHello."
    )
    assert ("sender_mismatch", "dmarc=fail") in _highs(content)


# 5. A duplicate href attribute forged the summary and erased the finding --------------


def test_5_every_href_of_an_anchor_is_a_target() -> None:
    content = '<a href="&#104;ttps://192.0.2.7/" href="https://chase.com">Sign in</a>'
    report = _checks(content)
    assert ("suspicious_link", "https://192.0.2.7/") in _highs(content)
    assert not report.evidence.every_link_on_company_domain
    [link] = report.links
    assert link.targets == ("https://192.0.2.7/", "https://chase.com")
    assert link.href == "https://192.0.2.7/"  # the one a browser follows


# 6. IDNA normalization gave American Express an unrelated host ------------------------


def test_6_a_sharp_s_host_is_the_browsers_host_and_never_the_company() -> None:
    report = parse_url("https://americanexpre\u00df.com")
    assert report.host == "xn--americanexpre-ndb.com"  # what Node's URL parser reads
    assert report.transitional_host == "americanexpress.com"
    checks = _checks("https://americanexpre\u00df.com", MessageKind.URL)
    [link] = checks.evidence.links
    assert link.organization is None
    assert "American Express" not in link.fact
    assert not checks.evidence.every_link_on_company_domain
    # Older software reads it as the company's domain: a lookalike, and high.
    assert ("lookalike_domain", "https://americanexpre\u00df.com") in _highs(
        "https://americanexpre\u00df.com", MessageKind.URL
    )


# 7. Extraction cut a URL at a tab a browser removes -----------------------------------


def test_7_a_url_continued_after_a_tab_is_read_as_the_browser_reads_it() -> None:
    for kind in MessageKind:
        report = _checks("https://chase.com\t.evil.test/login", kind)
        hosts = {u.host for u in report.urls}
        assert "chase.com.evil.test" in hosts, kind
        assert not report.evidence.every_link_on_company_domain, kind
        assert report.high_targets(), kind


# 8. Every query parameter of an endpoint was taken for its destination ----------------


def test_8_only_the_declared_parameter_is_a_redirect_destination() -> None:
    url = "https://www.google.com/url?q=https%3A%2F%2Fchase.com&ref=https%3A%2F%2F192.0.2.7%2F"
    assert not _highs(url, MessageKind.URL)
    # Still checked and reported, at the most a URL in a query weighs by itself.
    assert ("suspicious_link", "https://192.0.2.7/", "medium") in _found(url, MessageKind.URL)
    assert _final(url, MessageKind.URL) is AnalysisVerdict.LIKELY_LEGITIMATE


# 9. An ordinary mailto: link was read as a web URL ------------------------------------


def test_9_a_mailto_link_is_an_email_address_not_a_web_url() -> None:
    content = '<a href="mailto:fixture-support@chase.com">Email support</a>'
    report = _checks(content)
    assert not _highs(content)
    assert report.urls == ()
    [other] = report.evidence.other_links
    assert other.kind.value == "mailto"
    assert other.addresses == ("fixture-support@chase.com",)
    assert other.on_company_domain
    assert _final(content) is AnalysisVerdict.LIKELY_LEGITIMATE


# 10. A known redirect to exactly the displayed domain was a label mismatch -------------


def test_10_a_redirect_to_the_labelled_domain_is_no_mismatch() -> None:
    content = '<a href="https://www.google.com/url?q=https%3A%2F%2Fchase.com">https://chase.com</a>'
    [link] = _checks(content).links
    assert not link.mismatch
    assert not _highs(content)
    assert _final(content) is AnalysisVerdict.LIKELY_LEGITIMATE
    # A redirect elsewhere under the same label still is one.
    elsewhere = content.replace("chase.com</a>", "chase.com</a>").replace(
        "q=https%3A%2F%2Fchase.com", "q=https%3A%2F%2Fevil.test"
    )
    assert ("suspicious_link", "https://www.google.com/url?q=https%3A%2F%2Fevil.test") in _highs(
        elsewhere
    )
