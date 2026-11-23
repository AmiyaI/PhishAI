"""Deterministic checks over a pasted message. Every check runs on every message.

The checks are pure string parsing (`urls`, `links`, `headers`, `evidence`): nothing is
fetched or resolved, so pasted content cannot cause outbound requests. Their facts are
given to the model to explain, and their findings set the verdict floor
(`apply_verdict_floor`). The positive facts in `evidence` only inform the model; why they
never lower a verdict is in that module's docstring.
"""

from collections.abc import Iterator

from phishai.domain.analysis import AnalysisIndicator, Level, MessageKind
from phishai.domain.analyzer.evidence import Evidence, carried_url, collect_evidence
from phishai.domain.analyzer.headers import FAILED_RESULTS, HeaderReport, parse_email_headers
from phishai.domain.analyzer.links import LinkReport, compare_link_text
from phishai.domain.analyzer.urls import MAX_URL_LENGTH, UrlReport, extract_urls, parse_url
from phishai.domain.models import DomainModel, IndicatorCategory

_I = IndicatorCategory
_SEVERITY_ORDER = (Level.LOW, Level.MEDIUM, Level.HIGH)


class CheckReport(DomainModel):
    """The facts every check produced, and the warning signs they amount to."""

    urls: tuple[UrlReport, ...]
    links: tuple[LinkReport, ...]
    headers: HeaderReport
    evidence: Evidence
    findings: tuple[AnalysisIndicator, ...]


def _finding(
    category: IndicatorCategory, evidence: str | None, severity: Level
) -> Iterator[AnalysisIndicator]:
    if evidence:
        yield AnalysisIndicator(category=category, evidence=evidence, severity=severity)


def _url_findings(report: UrlReport) -> Iterator[AnalysisIndicator]:
    if not report.valid:
        return
    url = report.url
    # https://bank.example@evil.test/ and https://evil.test\@bank.example/ each show one host
    # and open another; escapes, hidden characters and odd IPv4 forms hide the real one.
    if report.ambiguities:
        yield from _finding(_I.SUSPICIOUS_LINK, url, Level.HIGH)
    if report.is_ip_literal:
        yield from _finding(_I.SUSPICIOUS_LINK, url, Level.HIGH)
    if report.mixed_script or report.invalid_punycode or report.embedded_domain:
        yield from _finding(_I.LOOKALIKE_DOMAIN, url, Level.HIGH)
    elif report.punycode or report.non_ascii:
        yield from _finding(_I.LOOKALIKE_DOMAIN, url, Level.MEDIUM)
    if report.excessive_subdomains or report.suspicious_tld:
        yield from _finding(_I.SUSPICIOUS_LINK, url, Level.MEDIUM)
    if report.scheme == "http":
        yield from _finding(_I.SUSPICIOUS_LINK, url, Level.LOW)


def _link_findings(link: LinkReport) -> Iterator[AnalysisIndicator]:
    if link.mismatch:  # the label names one domain, the target is another
        yield from _finding(_I.SUSPICIOUS_LINK, link.href, Level.HIGH)


def _header_findings(headers: HeaderReport) -> Iterator[AnalysisIndicator]:
    if not headers.headers_found:
        return
    if headers.display_name_address_mismatch:
        yield from _finding(_I.SENDER_MISMATCH, headers.spoofing_display_name, Level.HIGH)
    if headers.multiple_from:
        yield from _finding(_I.SENDER_MISMATCH, "more than one From header", Level.MEDIUM)
    if headers.dmarc in FAILED_RESULTS:
        yield from _finding(_I.SENDER_MISMATCH, f"dmarc={headers.dmarc}", Level.HIGH)
    for domain in headers.misaligned_dmarc_domains:  # written for another sender: forged
        yield from _finding(_I.SENDER_MISMATCH, f"header.from={domain}", Level.HIGH)
    if headers.spf in FAILED_RESULTS:
        yield from _finding(_I.SENDER_MISMATCH, f"spf={headers.spf}", Level.MEDIUM)
    if headers.dkim in FAILED_RESULTS:
        yield from _finding(_I.SENDER_MISMATCH, f"dkim={headers.dkim}", Level.MEDIUM)
    if headers.reply_to_mismatch:
        yield from _finding(_I.SENDER_MISMATCH, headers.reply_to_address, Level.MEDIUM)
    if headers.return_path_mismatch:  # common for bulk senders, so weak on its own
        yield from _finding(_I.SENDER_MISMATCH, headers.return_path_address, Level.LOW)


def _evidence_findings(evidence: Evidence) -> Iterator[AnalysisIndicator]:
    """A company's brand inside a domain it does not own, in a link or a sender address."""
    for link in evidence.links:
        if link.brand_imitated:
            yield from _finding(_I.LOOKALIKE_DOMAIN, link.url, Level.MEDIUM)
    for imitating in evidence.imitating_addresses:
        yield from _finding(_I.LOOKALIKE_DOMAIN, imitating.address, Level.MEDIUM)


def _strongest(findings: Iterator[AnalysisIndicator]) -> tuple[AnalysisIndicator, ...]:
    """One finding per category and evidence, at its highest severity, in first-seen order."""
    best: dict[tuple[IndicatorCategory, str], AnalysisIndicator] = {}
    for finding in findings:
        key = (finding.category, finding.evidence)
        current = best.get(key)
        rank = _SEVERITY_ORDER.index(finding.severity)
        if current is None or rank > _SEVERITY_ORDER.index(current.severity):
            best[key] = finding
    return tuple(best.values())


def _urls(kind: MessageKind, content: str) -> list[str]:
    urls = extract_urls(content)
    candidate = content.strip()
    # A pasted URL is often a bare host and path ("bank-login.test/verify").
    bare = 0 < len(candidate) <= MAX_URL_LENGTH and not any(ch.isspace() for ch in candidate)
    if not urls and kind is MessageKind.URL and bare:
        urls = [candidate]
    return urls


def run_checks(kind: MessageKind, content: str) -> CheckReport:
    """Run every check on the message and collect the findings."""
    urls = tuple(parse_url(u) for u in _urls(kind, content))
    links = tuple(compare_link_text(content))
    headers = parse_email_headers(content)
    evidence = collect_evidence(urls, links, headers)

    def all_findings() -> Iterator[AnalysisIndicator]:
        for url in urls:
            yield from _url_findings(url)
            # A redirect leads where the URL it carries leads, so that URL is checked too.
            carried = carried_url(url) if url.valid else None
            if carried is not None:
                yield from _url_findings(parse_url(carried))
        for link in links:
            yield from _link_findings(link)
        yield from _header_findings(headers)
        yield from _evidence_findings(evidence)

    return CheckReport(
        urls=urls,
        links=links,
        headers=headers,
        evidence=evidence,
        findings=_strongest(all_findings()),
    )
