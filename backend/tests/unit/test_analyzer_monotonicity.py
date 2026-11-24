"""Metamorphic tests of the deterministic checks: added text never helps an attacker.

The pasted message is attacker controlled text. For a base message b and an edit e drawn
from the edit families of tests/analyzer_corpus.py (which only add text at boundaries, or
rewrite it in a form a browser or mail client reads the same way):

- M1: every high severity finding of b is a high severity finding of e(b), compared by
  (category, target), the normalised thing it is about (`checks.Finding.target`: the
  host a URL leads to, the address a display name shows, the domain a result is about);
- M2: if b's positive summary (`everyLinkOnCompanyDomain`) is false, so is e(b)'s;
- M3: the checks never raise, stay within TIME_BOUND_SECONDS and keep the model's report
  within MAX_CHECKS_JSON, on every message generated.

And the matching no false high property: genuine messages of every shape produce no high
finding, before or after the edits a genuine message gets on its way (a signature, a quoted
reply, a list footer, tracking parameters, blank lines).

Hypothesis generates the (base, edit sequence) pairs. Runs are derandomized and keep no
example database, so CI runs the same examples every time; a failure is shrunk to a
minimal base and edit list, printed with the edited message.
"""

import io
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, note, settings
from hypothesis import strategies as st

from phishai.api.requests import MAX_ANALYSIS_CHARS
from phishai.domain.analysis import Level, MessageKind
from phishai.domain.analyzer.checks import MAX_CHECKS_JSON, CheckReport, run_checks, url_target
from phishai.domain.analyzer.urls import UrlReport
from phishai.domain.lookalikes import imitation, organization_of
from tests.analyzer_corpus import (
    BASES,
    BENIGN,
    FAMILIES,
    GENUINE,
    HIGH_KINDS,
    SYNTHETIC,
    Edit,
    apply,
    run_ends,
)

TIME_BOUND_SECONDS = 1.0  # per call, on a slow CI runner; measured at about 1 ms
# Free text for the "arbitrary" families: the characters every parser here treats specially.
_ALPHABET = list("abcxyz019.-_@<>()\"';=:,/\\?#%&[] \t\x00\x0b\u200b\u0430\u00df\u00e9=?")
_TEXT = st.text(alphabet=st.sampled_from(_ALPHABET), max_size=60)
_SETTINGS = settings(
    derandomize=True,
    database=None,
    deadline=None,
    print_blob=False,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)


def _edit(families: list[str]) -> st.SearchStrategy[Edit]:
    return st.tuples(
        st.sampled_from(families),
        st.integers(0, 10_000),
        st.integers(0, 500),
        st.integers(0, 50),
        _TEXT,
    )


def _checks(kind: MessageKind, content: str) -> CheckReport:
    """M3: never raises, stays fast and keeps the model's report bounded."""
    started = time.perf_counter()
    report = run_checks(kind, content)
    rendered = report.for_model()
    elapsed = time.perf_counter() - started
    assert elapsed < TIME_BOUND_SECONDS, elapsed
    assert len(rendered) <= MAX_CHECKS_JSON
    return report


def _run_edits(base: int, edits: list[Edit]) -> None:
    name, kind, content = BASES[base]
    note(f"base {name!r}")
    before = _checks(kind, content)
    first = before
    for edit in edits:
        edited = apply(content, edit)
        if len(edited) > MAX_ANALYSIS_CHARS:  # the API refuses it; nothing to check
            return
        note(f"after {edit[0]}: {edited!r}")
        after = _checks(kind, edited)
        lost = before.high_targets() - after.high_targets()
        assert not lost, f"M1: {edit[0]} removed {sorted(lost)}"
        lost_from_base = first.high_targets() - after.high_targets()
        assert not lost_from_base, f"M1: the edits removed {sorted(lost_from_base)}"
        made_true = (
            not before.evidence.every_link_on_company_domain
            and after.evidence.every_link_on_company_domain
        )
        assert not made_true, f"M2: {edit[0]} made the positive summary true"
        content, before = edited, after


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_each_edit_family_keeps_high_findings_and_the_summary(family: str) -> None:
    @settings(_SETTINGS, max_examples=160)
    @given(
        base=st.integers(0, len(BASES) - 1), edits=st.lists(_edit([family]), min_size=1, max_size=2)
    )
    def check(base: int, edits: list[Edit]) -> None:
        _run_edits(base, edits)

    check()


@settings(_SETTINGS, max_examples=1500)
@given(
    base=st.integers(0, len(BASES) - 1),
    edits=st.lists(_edit(sorted(FAMILIES)), min_size=1, max_size=5),
)
def test_mixed_edit_sequences_keep_high_findings_and_the_summary(
    base: int, edits: list[Edit]
) -> None:
    _run_edits(base, edits)


@settings(_SETTINGS, max_examples=600)
@given(
    genuine=st.integers(0, len(GENUINE) - 1),
    edits=st.lists(_edit(sorted(BENIGN)), min_size=0, max_size=3),
)
def test_genuine_messages_and_their_benign_edits_have_no_high_finding(
    genuine: int, edits: list[Edit]
) -> None:
    name, kind, content = GENUINE[genuine]
    note(f"genuine {name!r}")
    for edit in edits:
        content = BENIGN[edit[0]](content, edit)
    if len(content) > MAX_ANALYSIS_CHARS:
        return
    note(repr(content))
    report = _checks(kind, content)
    highs = [f for f in report.all_findings if f.severity is Level.HIGH]
    assert not highs, highs


# The corpus ----------------------------------------------------------------------------


def _imitates(url: UrlReport) -> bool:
    found = imitation(url.host, url.unicode_host)
    return found is not None and found[1].is_lookalike


def _high_kinds(report: CheckReport) -> set[str]:
    """What made each high finding high."""
    kinds: set[str] = set()
    by_target = {url_target(r): r for r in report.urls if r.valid}
    for finding in report.all_findings:
        if finding.severity is not Level.HIGH:
            continue
        prefix = finding.target.split(":", 1)[0]
        if prefix in ("display", "reply-to"):
            kinds.add(prefix)
            continue
        url = by_target.get(finding.target)
        if url is None:
            kinds.add("carried_destination")
            continue
        kinds |= {f"ambiguity:{name}" for name in url.ambiguities}
        for name, present in (
            ("ip", url.is_ip_literal),
            ("mixed_script", url.mixed_script),
            ("embedded_domain", url.embedded_domain),
            ("deviation", bool(url.transitional_host and organization_of(url.transitional_host))),
            ("lookalike", _imitates(url)),
        ):
            if present:
                kinds.add(name)
    return kinds


def test_the_corpus_covers_every_kind_of_high_finding_and_message() -> None:
    assert len(BASES) >= 60
    covered: set[str] = set()
    for _, kind, content in BASES:
        covered |= _high_kinds(run_checks(kind, content))
    assert covered >= HIGH_KINDS, HIGH_KINDS - covered
    assert {kind for _, kind, _ in BASES} == set(MessageKind)


@pytest.mark.parametrize(("name", "kind", "content"), SYNTHETIC, ids=[s[0] for s in SYNTHETIC])
def test_every_synthetic_base_has_a_high_finding(
    name: str, kind: MessageKind, content: str
) -> None:
    assert run_checks(kind, content).high_targets(), name


@pytest.mark.parametrize(("name", "kind", "content"), GENUINE, ids=[g[0] for g in GENUINE])
def test_every_genuine_message_has_no_high_finding(
    name: str, kind: MessageKind, content: str
) -> None:
    report = run_checks(kind, content)
    assert not report.high_targets(), (name, report.high_targets())


# Pinned cases ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "added",
    [
        ' "',  # an unterminated quote in a strict reading
        " (",  # an unclosed parenthesis
        ' ("',
    ],
)
def test_an_added_quote_or_parenthesis_cannot_hide_a_display_name(added: str) -> None:
    """The loose reading of an address field (quotes and parentheses read as spaces) keeps
    the address a display name shows, whatever quote or parenthesis is added."""
    base = 'From: "Chase fixture-support@chase.com"\n <fixture-x@evil.test>\n\nHi'
    content = base.replace("\n <fixture", f"\n{added}\n <fixture")
    before = run_checks(MessageKind.EMAIL, base).high_targets()
    assert before
    assert before <= run_checks(MessageKind.EMAIL, content).high_targets()


def _blank_line_variants(content: str) -> list[str]:
    """The content with one blank line inserted at each line boundary, except before an
    indented line (a blank line ends a header block, RFC 5322, so the indented line after it
    is text of its own) and inside a URL a browser joins across a line break."""
    lines = content.split("\n")
    inside = run_ends(content)
    offsets = [sum(len(line) + 1 for line in lines[:i]) for i in range(len(lines) + 1)]
    return [
        "\n".join([*lines[:i], "", *lines[i:]])
        for i in range(len(lines) + 1)
        if (i == len(lines) or lines[i][:1] not in (" ", "\t")) and offsets[i] not in inside
    ]


@pytest.mark.parametrize(("name", "kind", "content"), BASES, ids=[b[0] for b in BASES])
def test_a_blank_line_removes_no_high_finding(name: str, kind: MessageKind, content: str) -> None:
    """The fourth review's finding 3 was a blank line hiding an authentication result. No
    authentication result is high any more, and no other high finding depends on lines
    staying together."""
    before = run_checks(kind, content).high_targets()
    for variant in _blank_line_variants(content):
        assert before <= run_checks(kind, variant).high_targets(), (name, variant)


# Totality: the checks never raise, and nothing from the message reaches a log or an error.

_CANARY = "CANARY-7731-PASTED"
_REVIEW_INPUTS = (
    f'<base href="https://[{_CANARY}]"><a href="/login">Continue</a>',
    "".join(f'<base href="https://x{i}.example/">' for i in range(220))
    + "".join(f'<a href="/{i}">x</a>' for i in range(550)),
    f"https://[{_CANARY}]/ http://[::{_CANARY}]/ //[{_CANARY}]/",
    f"From: =?x-unknown?b?{_CANARY}?= <{_CANARY}@[{_CANARY}]>",
    f"Authentication-Results: {_CANARY}; dmarc=fail header.from=[{_CANARY}]",
)


@settings(_SETTINGS, max_examples=300)
@given(
    text=st.one_of(
        st.text(max_size=2000),
        st.text(alphabet=st.sampled_from(_ALPHABET), max_size=2000),
        st.sampled_from(_REVIEW_INPUTS),
    ),
    kind=st.sampled_from(list(MessageKind)),
)
def test_the_checks_never_raise_and_log_nothing_pasted(text: str, kind: MessageKind) -> None:
    content = f"{_CANARY} {text} {_CANARY}"[:MAX_ANALYSIS_CHARS]
    with _log_capture() as logged:
        report = _checks(kind, content)
    assert _CANARY not in logged.getvalue()
    assert all("could not read" not in f.evidence for f in report.findings), "an internal error"


@contextmanager
def _log_capture() -> Iterator[io.StringIO]:
    """Every record of the service's logger, as written."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    service = logging.getLogger("phishai")
    service.addHandler(handler)
    try:
        yield stream
    finally:
        service.removeHandler(handler)
