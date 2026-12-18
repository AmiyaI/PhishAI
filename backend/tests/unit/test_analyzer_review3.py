"""Every reproducing input of the fourth independent review of PR #8 (Codex, at e1dcdd4), as
a test, written before the fix and failing on the code that review read.

Six findings were in HTML handling. The fix removes HTML handling altogether: pasted
content is plain text, so markup is scanned like any other text and has no structure to
misread. The other two were authentication failures that floored genuine mail; those
results are now medium at most (checks says why).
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
from phishai.domain.analyzer import checks
from phishai.domain.analyzer.checks import CheckReport, run_checks

CANARY = "CONFIDENTIAL_TOKEN"


def _checks(content: str, kind: MessageKind = MessageKind.EMAIL) -> CheckReport:
    return run_checks(kind, content)


def _hosts(content: str) -> set[str]:
    return {t for c, t in _checks(content).high_targets() if t.startswith("host:")}


def _final(content: str) -> AnalysisVerdict:
    answer = Analysis(
        verdict=AnalysisVerdict.LIKELY_LEGITIMATE,
        confidence=Level.HIGH,
        summary="Model says.",
        indicators=(),
        recommended_actions=(),
    )
    return apply_verdict_floor(answer, _checks(content).findings, checks_failed=False).verdict


# 1. A malformed base URL raised, with pasted text in the exception ---------------------


def test_1_a_malformed_base_url_is_text_and_never_raises() -> None:
    report = _checks(f'<base href="https://[{CANARY}]"><a href="/login">Continue</a>')
    assert CANARY not in str(report.headers)


def test_1_an_internal_error_becomes_a_note_without_pasted_text(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise ValueError(f"{CANARY} does not appear to be an IPv4 or IPv6 address")

    monkeypatch.setattr(checks, "parse_email_headers", broken)
    report = run_checks(MessageKind.EMAIL, f"From: <fixture-{CANARY}@example.org>\n\nHi")
    # A failed check run is no warning sign about the message: no finding, and a note for
    # the model that the checks could not run.
    assert report.findings == ()
    assert report.checks_failed
    assert CANARY not in report.for_model()
    [record] = [r for r in caplog.records if r.name == "phishai"]
    assert record.__dict__["error_type"] == "ValueError"
    assert CANARY not in caplog.text
    assert all(CANARY not in str(value) for value in record.__dict__.values())


# 2. Every relative link resolved against every base: quadratic --------------------------


def test_2_many_bases_and_links_stay_linear() -> None:
    content = "".join(f'<base href="https://x{i}.example/">' for i in range(220))
    content += "".join(f'<a href="/{i}">x</a>' for i in range(550))
    started = time.perf_counter()
    report = _checks(content)
    assert time.perf_counter() - started < 0.5
    assert len(report.urls) <= 220  # one per URL written, nothing multiplied


# 3. A blank line removed an authentication high finding --------------------------------

CODEX_3 = (
    "Authentication-Results: mx.example;\n dmarc=fail header.from=chase.com\n"
    "From: fixture-alert@chase.com\n\nVerify your account."
)


def test_3_authentication_results_are_never_high_so_a_blank_line_removes_none() -> None:
    blank = CODEX_3.replace("\n dmarc", "\n\n dmarc")
    assert _checks(CODEX_3).high_targets() == frozenset()
    assert _checks(CODEX_3).high_targets() <= _checks(blank).high_targets()
    found = {(f.evidence, f.severity) for f in _checks(CODEX_3).findings}
    assert ("dmarc=fail", Level.MEDIUM) in found


# 4. A comment around markup removed a finding and made the summary true ----------------


@pytest.mark.parametrize(
    "content",
    [
        '<!--<area href="//192.0.2.1/">-->',
        '<area href="//192.0.2.1/">',
        '<img src="//192.0.2.1/">',
    ],
)
def test_4_markup_is_text_and_a_protocol_relative_url_is_read(content: str) -> None:
    assert "host:192.0.2.1" in _hosts(content)
    assert not _checks(content).evidence.every_link_on_company_domain


# 5. Genuine list mail that keeps From and fails DMARC was floored -----------------------

CODEX_5 = (
    "From: Alice <fixture-alice@example.org>\n"
    "Sender: fixture-list-bounces@lists.example.net\n"
    "List-Id: <team.lists.example.net>\n"
    "Authentication-Results: mx.example.com; spf=pass smtp.mailfrom=lists.example.net; "
    "dkim=fail header.d=example.org; dmarc=fail header.from=example.org\n\n"
    "Here are the minutes.\n--\nTeam mailing list"
)


def test_5_a_list_that_keeps_from_is_not_floored() -> None:
    assert _checks(CODEX_5).high_targets() == frozenset()
    assert _final(CODEX_5) is AnalysisVerdict.LIKELY_LEGITIMATE
    forwarded = "Forwarded message:\n\n" + CODEX_5
    assert _checks(forwarded).high_targets() == frozenset()


# 6. A tracking link under a domain label was floored -------------------------------------


def test_6_a_tracked_link_is_not_floored() -> None:
    content = (
        '<a href="https://example.us1.list-manage.com/track/click?u=abc&id=def">example.org</a>'
    )
    assert _checks(content).high_targets() == frozenset()
    assert _final(content) is AnalysisVerdict.LIKELY_LEGITIMATE


# 7. A custom scheme got web checks and the company's name -------------------------------


def test_7_another_scheme_is_never_a_web_url_or_a_company_link() -> None:
    report = _checks('<a href="www.attacker://chase.com/">Continue</a>')
    assert all(link.organization != "Chase" for link in report.evidence.links)
    assert not report.evidence.every_link_on_company_domain
    assert "www.attacker://chase.com/" in report.evidence.non_web_links


# 8. Only the first ping destination was read ---------------------------------------------


def test_8_every_url_in_the_text_is_read() -> None:
    content = '<a href="https://chase.com/" ping="https://chase.com/ //192.0.2.1/">Go</a>'
    assert "host:192.0.2.1" in _hosts(content)
    assert not _checks(content).evidence.every_link_on_company_domain
