"""Deterministic checks over a pasted message. Every check runs on every message.

The checks are pure string parsing (`urls`, `links`, `headers`, `evidence`): nothing is
fetched or resolved, so pasted content cannot cause outbound requests. Their facts are
given to the model to explain (`CheckReport.for_model`), and their findings set the verdict
floor (`apply_verdict_floor`). The facts in `evidence` only inform the model; why they never
lower a verdict is in that module's docstring.

Every URL is found by every path (raw text, decoded HTML anchor targets and labels,
Markdown targets and labels) and checked the same way. A URL carried in another URL's
query or fragment is checked too, with one rule for how much it can weigh: by itself a URL
in a query proves nothing (a search for a URL, a return address after sign in), so its
findings count at most medium, which never trips the floor. Only when the outer URL is a
known redirect endpoint (`REDIRECT_ENDPOINTS`: following it lands on the carried URL) does
a high finding of the carried URL stay high.

Authentication-Results (`headers` says which header is the receiver's and why): in the
topmost header, a failed DMARC result, or a DMARC result for a domain that is not aligned
with every From address, is high. Alignment is DMARC relaxed alignment (RFC 7489 section
3.1.1): the organizational domains, which the shared parser takes from the Public Suffix
List, must be equal. More than one DMARC result, disagreeing SPF results, a failed SPF
result, failed DKIM with no passing signature, a header.from that is not a domain, or a
topmost header that cannot be read are medium. Lower headers are earlier hops and
produce no finding, except in a block with more than one From field, where every header
is read as the receiver's (`HeaderReport.evaluated`).
"""

import json
import re
from collections.abc import Iterable, Iterator
from typing import Any
from urllib.parse import parse_qsl, unquote

from phishai.domain.analysis import AnalysisIndicator, Level, MessageKind
from phishai.domain.analyzer.evidence import (
    EmbeddedUrl,
    Evidence,
    ImitatingAddress,
    LinkFact,
    SenderFact,
    domain_fact,
    embedded_url,
    link_fact,
    summarize,
)
from phishai.domain.analyzer.headers import (
    FAILED_RESULTS,
    MAX_MAILBOXES,
    HeaderReport,
    Mailbox,
    parse_email_headers,
)
from phishai.domain.analyzer.links import LinkReport, scan_links
from phishai.domain.analyzer.urls import (
    MAX_URL_LENGTH,
    MAX_URLS,
    RESERVED_TLDS,
    UrlReport,
    has_known_public_suffix,
    parse_domain,
    parse_url,
    readable_text,
    scan_urls,
)
from phishai.domain.models import DomainModel, IndicatorCategory

_I = IndicatorCategory
_SEVERITY_ORDER = (Level.LOW, Level.MEDIUM, Level.HIGH)

# Endpoints that send the browser on to a URL they carry: (registrable domain, path, the
# query parameters holding the target, or None when the target follows the path).
REDIRECT_ENDPOINTS: tuple[tuple[str, str, frozenset[str] | None], ...] = (
    ("google.com", "/url", frozenset({"q", "url"})),
    ("google.com", "/amp/s/", None),
    ("facebook.com", "/l.php", frozenset({"u"})),
    ("instagram.com", "/", frozenset({"u"})),  # l.instagram.com/?u=
    ("linkedin.com", "/redir/redirect", frozenset({"url"})),
    ("youtube.com", "/redirect", frozenset({"q"})),
)
MAX_EMBEDDED_PER_URL = 3
MAX_EMBEDDED = 20
# The check results sent to the model never exceed this many characters (about 12,000
# tokens), whatever the input; tests/unit/test_analyzer_hostile.py holds it to that.
MAX_CHECKS_JSON = 40_000
_SHOWN_URL = 160  # characters of a URL shown in the check results; the message has it all
_SHOWN_TEXT = 120
_SHOWN_MAILBOXES = 10
_BARE_HOST = re.compile(r"([a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){1,16})(/\S*)?", re.IGNORECASE)
_SCHEME = re.compile(r"https?://", re.IGNORECASE)
# An address written in a display name. It may only start where a run of address
# characters starts, and every part is bounded, so the search is linear.
_ADDRESS_IN_TEXT = re.compile(
    r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,16}", re.IGNORECASE
)


class CheckReport(DomainModel):
    """The facts every check produced, and the warning signs they amount to."""

    urls: tuple[UrlReport, ...]
    links: tuple[LinkReport, ...]
    headers: HeaderReport
    evidence: Evidence
    findings: tuple[AnalysisIndicator, ...]

    def for_model(self) -> str:
        """The check results as compact JSON, each URL once, at most MAX_CHECKS_JSON long."""
        return model_view(self)


def _finding(
    category: IndicatorCategory, evidence: str | None, severity: Level
) -> Iterator[AnalysisIndicator]:
    if evidence:
        yield AnalysisIndicator(category=category, evidence=evidence, severity=severity)


def url_findings(report: UrlReport) -> Iterator[AnalysisIndicator]:
    """Warning signs in one URL's structure and the brand its host may imitate."""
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
    if not report.ambiguities and not report.is_ip_literal:
        _, imitated, _ = domain_fact(report.host, report.unicode_host)
        if imitated is not None and imitated[1].is_lookalike:
            yield from _finding(_I.LOOKALIKE_DOMAIN, url, Level.MEDIUM)


def _redirect_endpoint(report: UrlReport) -> tuple[str, str, frozenset[str] | None] | None:
    for registrable, path, parameters in REDIRECT_ENDPOINTS:
        if report.registrable_domain != registrable:
            continue
        if (parameters is None and report.path.startswith(path)) or report.path == path:
            return registrable, path, parameters
    return None


def _as_url(value: str, *, endpoint: bool) -> str | None:
    """The URL a carried value names, if it names one.

    A scheme, "//" or "www." always do; a bare host does when a path follows it or the
    outer URL is a redirect endpoint, and its suffix is a known or reserved one.
    """
    value = value.strip()
    if not value or len(value) > MAX_URL_LENGTH:
        return None
    if _SCHEME.match(value):
        return value
    if value.startswith("//"):
        return "https:" + value
    if value.lower().startswith("www."):
        return "https://" + value
    bare = _BARE_HOST.fullmatch(value)
    if bare is None or not (bare.group(2) or endpoint):
        return None
    host = bare.group(1).lower()
    known = has_known_public_suffix(host) or host.rpartition(".")[2] in RESERVED_TLDS
    return "https://" + value if known else None


def carried_urls(report: UrlReport) -> tuple[list[str], bool]:
    """(URLs carried in the query or fragment, or after a path-form endpoint, whether any
    were left out). Values are percent-decoded up to twice (a double-encoded target)."""
    endpoint = _redirect_endpoint(report)
    values: list[str] = []
    if endpoint is not None and endpoint[2] is None:
        values.append("https://" + report.path.removeprefix(endpoint[1]))
    for part in (report.query, report.fragment):
        if part:
            values += [v for _, v in parse_qsl(part, keep_blank_values=True)]
    if report.fragment and "=" not in report.fragment:
        values.append(unquote(report.fragment))
    found: list[str] = []
    for value in values:
        decoded = unquote(value) if "%" in value else value
        url = _as_url(decoded, endpoint=endpoint is not None)
        if url is not None and url not in found:
            found.append(url)
    return found[:MAX_EMBEDDED_PER_URL], len(found) > MAX_EMBEDDED_PER_URL


def _capped(findings: Iterable[AnalysisIndicator], keep_high: bool) -> Iterator[AnalysisIndicator]:
    for finding in findings:
        if finding.severity is Level.HIGH and not keep_high:
            yield finding.model_copy(update={"severity": Level.MEDIUM})
        else:
            yield finding


def _strongest(findings: Iterable[AnalysisIndicator]) -> tuple[AnalysisIndicator, ...]:
    """One finding per category and evidence, at its highest severity, in first-seen order."""
    best: dict[tuple[IndicatorCategory, str], AnalysisIndicator] = {}
    for finding in findings:
        key = (finding.category, finding.evidence)
        current = best.get(key)
        rank = _SEVERITY_ORDER.index(finding.severity)
        if current is None or rank > _SEVERITY_ORDER.index(current.severity):
            best[key] = finding
    return tuple(best.values())


# Headers -------------------------------------------------------------------------------


def _org_domains(mailboxes: Iterable[Mailbox]) -> list[str | None]:
    return [m.registrable_domain for m in mailboxes]


def _names_another_address(mailbox: Mailbox) -> bool:
    """A display name that shows an address other than the one it is sent from."""
    shown = (a.lower() for a in _ADDRESS_IN_TEXT.findall(mailbox.display_name or ""))
    return any(a != mailbox.address for a in shown)


def _imitating(headers: HeaderReport) -> tuple[ImitatingAddress, ...]:
    mailboxes = (*headers.from_mailboxes, *headers.reply_to, *headers.sender, *headers.return_path)
    found: dict[str, ImitatingAddress] = {}
    for mailbox in mailboxes:
        _, imitated, _ = domain_fact(mailbox.domain, mailbox.unicode_domain)
        if imitated is not None and imitated[1].is_lookalike and mailbox.address not in found:
            org, structure = imitated
            found[mailbox.address] = ImitatingAddress(
                address=mailbox.address, brand_imitated=org.name, imitation=structure
            )
    return tuple(found.values())


def _dmarc_findings(headers: HeaderReport) -> Iterator[AnalysisIndicator]:
    """Every DMARC result of the receiver's header, each with its own header.from."""
    senders = _org_domains(headers.from_mailboxes)
    dmarc = headers.receiver_results("dmarc")
    if len(dmarc) > 1:
        yield from _finding(_I.SENDER_MISMATCH, "more than one dmarc result", Level.MEDIUM)
    for result in dmarc:
        if result.result in FAILED_RESULTS:
            yield from _finding(_I.SENDER_MISMATCH, f"dmarc={result.result}", Level.HIGH)
        written = result.properties.get("header.from")
        if written is None:
            continue
        domain = parse_domain(written)
        if domain is None or domain.registrable_domain is None:
            yield from _finding(_I.SENDER_MISMATCH, "unreadable header.from", Level.MEDIUM)
        elif any(s != domain.registrable_domain for s in senders):  # relaxed alignment
            yield from _finding(_I.SENDER_MISMATCH, f"header.from={domain.host}", Level.HIGH)


def _authentication_findings(headers: HeaderReport) -> Iterator[AnalysisIndicator]:
    evaluated = headers.evaluated
    if not evaluated:
        return
    if not all(header.readable for header in evaluated):
        yield from _finding(_I.SENDER_MISMATCH, "unreadable Authentication-Results", Level.MEDIUM)
    yield from _dmarc_findings(headers)
    spf = headers.receiver_results("spf")
    if len({r.result for r in spf}) > 1:
        yield from _finding(_I.SENDER_MISMATCH, "spf results disagree", Level.MEDIUM)
    for result in spf:
        if result.result in FAILED_RESULTS:
            yield from _finding(_I.SENDER_MISMATCH, f"spf={result.result}", Level.MEDIUM)
    dkim = headers.receiver_results("dkim")
    if not any(
        r.result == "pass" for r in dkim
    ):  # one broken signature beside a good one is normal
        for result in dkim:
            if result.result in FAILED_RESULTS:
                yield from _finding(_I.SENDER_MISMATCH, f"dkim={result.result}", Level.MEDIUM)


def _first(
    findings: Iterator[AnalysisIndicator], limit: int = MAX_MAILBOXES
) -> Iterator[AnalysisIndicator]:
    """At most `limit` findings of one kind. All mailboxes are checked, so a warning sign
    added after many harmless addresses is still found; only the count reported is bounded."""
    for count, finding in enumerate(findings):
        if count == limit:
            return
        yield finding


def _spoofing(headers: HeaderReport) -> Iterator[AnalysisIndicator]:
    for mailbox in headers.from_mailboxes:
        if _names_another_address(mailbox):
            yield from _finding(_I.SENDER_MISMATCH, mailbox.display_name, Level.HIGH)


def _misaligned(
    mailboxes: tuple[Mailbox, ...], senders: list[str | None], severity: Level
) -> Iterator[AnalysisIndicator]:
    for mailbox in mailboxes:
        if any(s != mailbox.registrable_domain for s in senders):
            yield from _finding(_I.SENDER_MISMATCH, mailbox.address, severity)


def _header_findings(headers: HeaderReport) -> Iterator[AnalysisIndicator]:
    if not headers.headers_found:
        return
    yield from _first(_spoofing(headers))
    if headers.from_fields > 1:
        yield from _finding(_I.SENDER_MISMATCH, "more than one From header", Level.MEDIUM)
    elif len(headers.from_mailboxes) > 1:
        yield from _finding(_I.SENDER_MISMATCH, "more than one address in From", Level.MEDIUM)
    for name in headers.unreadable:
        yield from _finding(_I.SENDER_MISMATCH, f"unreadable {name}", Level.MEDIUM)
    yield from _authentication_findings(headers)
    senders = _org_domains(headers.from_mailboxes)
    yield from _first(_misaligned(headers.reply_to, senders, Level.MEDIUM))
    # A bounce address on another domain is common for bulk senders, so weak on its own.
    yield from _first(_misaligned(headers.return_path, senders, Level.LOW))
    for imitating in _imitating(headers)[:MAX_MAILBOXES]:
        yield from _finding(_I.LOOKALIKE_DOMAIN, imitating.address, Level.MEDIUM)


def _sender_fact(headers: HeaderReport) -> SenderFact | None:
    """The sender's facts. With more than one From there is no one sender to speak for."""
    if headers.multiple_from or len(headers.from_mailboxes) != 1 or "From" in headers.unreadable:
        return None
    [mailbox] = headers.from_mailboxes
    owner, _, fact = domain_fact(mailbox.domain, mailbox.unicode_domain)
    return SenderFact(
        address=mailbox.address,
        organization=owner.name if owner else None,
        hosts_user_content=owner.hosts_user_content if owner else False,
        fact=fact,
    )


# URLs from every path -------------------------------------------------------------------


def _candidates(
    kind: MessageKind, content: str, links: tuple[LinkReport, ...]
) -> tuple[dict[str, list[str]], bool]:
    """Every distinct URL with the paths it was found by, and whether a cap was hit."""
    found: dict[str, list[str]] = {}
    truncated = False

    def add(url: str, source: str) -> None:
        nonlocal truncated
        url = url.strip()
        if not url:
            return
        if url not in found and len(found) == MAX_URLS:
            truncated = True
            return
        sources = found.setdefault(url, [])
        if source not in sources:
            sources.append(source)

    scan = scan_urls(content)
    truncated = scan.truncated
    for url in scan.urls:
        add(url, "text")
    candidate = content.strip()
    # A pasted URL is often a bare host and path ("bank-login.test/verify").
    bare = 0 < len(candidate) <= MAX_URL_LENGTH and not any(ch.isspace() for ch in candidate)
    if not scan.urls and kind is MessageKind.URL and bare:
        add(candidate, "text")
    for link in links:
        add(link.href, "link target")
        for url in scan_urls(link.text).urls:
            add(url, "link label")
    return found, truncated


def run_checks(kind: MessageKind, content: str) -> CheckReport:
    """Run every check on the message and collect the findings."""
    content = readable_text(content)
    link_scan = scan_links(content)
    candidates, truncated = _candidates(kind, content, link_scan.links)
    truncated = truncated or link_scan.truncated
    headers = parse_email_headers(content)
    reports: list[UrlReport] = []
    facts: list[LinkFact] = []
    findings: list[AnalysisIndicator] = []
    embedded_total = 0
    for url, sources in candidates.items():
        report = parse_url(url)
        reports.append(report)
        findings += url_findings(report)
        carried, more = carried_urls(report) if report.valid else ([], False)
        endpoint = report.valid and _redirect_endpoint(report) is not None
        if embedded_total + len(carried) > MAX_EMBEDDED:
            carried, more = carried[: MAX_EMBEDDED - embedded_total], True
        truncated = truncated or more
        embedded_total += len(carried)
        embedded: list[EmbeddedUrl] = []
        for inner_url in carried:
            inner = parse_url(inner_url)
            own = tuple(url_findings(inner))
            keep_high = endpoint and any(f.severity is Level.HIGH for f in own)
            findings += _capped(own, keep_high)
            embedded.append(embedded_url(inner, own))
        facts.append(link_fact(report, tuple(sources), tuple(embedded), redirect_endpoint=endpoint))
    for link in link_scan.links:
        if link.mismatch:  # the label names one domain, the target is another
            findings += _finding(_I.SUSPICIOUS_LINK, link.href, Level.HIGH)
    findings += _header_findings(headers)
    evidence = summarize(
        tuple(facts),
        truncated=truncated,
        sender=_sender_fact(headers),
        imitating=_imitating(headers),
    )
    return CheckReport(
        urls=tuple(reports),
        links=link_scan.links,
        headers=headers,
        evidence=evidence,
        findings=_strongest(findings),
    )


# What the model is shown -----------------------------------------------------------------


def _shown(text: str | None, limit: int = _SHOWN_URL) -> str | None:
    if text is None:
        return None
    return text if len(text) <= limit else text[:limit] + "…"


# (name shown to the model, UrlReport attribute) for the structural facts of a URL.
_URL_FLAGS = (
    ("ip_address", "is_ip_literal"),
    ("userinfo", "userinfo_present"),
    ("mixed_script", "mixed_script"),
    ("punycode", "punycode"),
    ("invalid_punycode", "invalid_punycode"),
    ("non_ascii", "non_ascii"),
    ("domain_inside_host", "embedded_domain"),
    ("many_subdomains", "excessive_subdomains"),
    ("often_abused_tld", "suspicious_tld"),
    ("backslash", "backslash"),
    ("hidden_characters", "hidden_characters"),
    ("percent_encoded_host", "percent_encoded_host"),
    ("noncanonical_ip", "noncanonical_ip"),
)


def _flags(report: UrlReport) -> list[str]:
    flags = [name for name, attribute in _URL_FLAGS if getattr(report, attribute)]
    if report.scheme == "http":
        flags.append("plain_http")
    if not report.valid:
        flags.append(f"unreadable: {report.error}")
    return flags


def _brief(findings: Iterable[AnalysisIndicator]) -> list[str]:
    return [f"{f.severity.value} {f.category.value}" for f in findings]


def _url_entry(
    report: UrlReport, fact: LinkFact, findings: dict[str, list[AnalysisIndicator]]
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "url": _shown(report.url),
        "foundIn": list(fact.sources),
        "fact": fact.fact,
    }
    if report.host:
        entry["host"] = _shown(report.host, _SHOWN_TEXT)
    if flags := _flags(report):
        entry["flags"] = flags
    if own := findings.get(report.url):
        entry["findings"] = _brief(own)
    if fact.redirect_endpoint:
        entry["redirectEndpoint"] = True
    if fact.embedded:
        entry["containsAnotherUrlInItsQuery"] = [
            {"url": _shown(e.url), "fact": e.fact, "findings": _brief(e.findings)}
            for e in fact.embedded
        ]
    return entry


def _mailboxes(mailboxes: tuple[Mailbox, ...]) -> list[dict[str, Any]]:
    return [
        {
            "address": _shown(m.address, _SHOWN_TEXT),
            "displayName": _shown(m.display_name, _SHOWN_TEXT),
        }
        for m in mailboxes[:_SHOWN_MAILBOXES]
    ]


def _headers_view(headers: HeaderReport, evidence: Evidence) -> dict[str, Any]:
    if not headers.headers_found:
        return {"found": False}
    view: dict[str, Any] = {
        "found": True,
        "from": _mailboxes(headers.from_mailboxes),
        "fromFields": headers.from_fields,
        "fromAddresses": len(headers.from_mailboxes),
        "replyTo": _mailboxes(headers.reply_to),
        "sender": _mailboxes(headers.sender),
        "returnPath": _mailboxes(headers.return_path),
        "unreadable": list(headers.unreadable),
        "authenticationResults": {
            "receiver": _shown(headers.receiver.authserv_id, _SHOWN_TEXT)
            if headers.receiver
            else None,
            "earlierHops": len(headers.earlier_hops),
            "arcHeaders": headers.arc_hops,
        },
    }
    if evidence.sender is not None:
        view["senderFact"] = evidence.sender.fact
    return view


def _view(report: CheckReport, *, detail: int, general_limit: int) -> dict[str, Any]:
    url_values = {r.url for r in report.urls}
    by_url: dict[str, list[AnalysisIndicator]] = {}
    general: list[AnalysisIndicator] = []
    for finding in report.findings:
        if finding.evidence in url_values:
            by_url.setdefault(finding.evidence, []).append(finding)
        else:
            general.append(finding)
    evidence = report.evidence
    links = [
        _url_entry(r, f, by_url)
        for r, f in list(zip(report.urls, evidence.links, strict=True))[:detail]
    ]
    labels = [
        {
            "label": _shown(link.text, _SHOWN_TEXT),
            "target": _shown(link.href),
            "labelDomain": link.text_domain,
            "targetDomain": link.href_domain,
            "mismatch": link.mismatch,
        }
        for link in report.links[:detail]
        if link.text_domain is not None
    ]
    view: dict[str, Any] = {
        "findings": [
            {
                "category": f.category.value,
                "severity": f.severity.value,
                "evidence": _shown(f.evidence),
            }
            for f in general[:general_limit]
        ],
        "urls": links,
        "linkLabelsShowingADomain": labels,
        "headers": _headers_view(report.headers, evidence),
        "summary": {
            "noLinks": evidence.no_links,
            "everyLinkOnCompanyDomain": evidence.every_link_on_company_domain,
            "companies": list(evidence.companies),
            "truncated": evidence.truncated,
        },
    }
    if general_limit < len(general):
        view["summary"]["findingsNotShown"] = len(general) - general_limit
    if detail < len(report.urls):
        view["summary"]["urlsNotShown"] = len(report.urls) - detail
        view["summary"]["urlFindingsNotShown"] = sum(
            len(by_url.get(r.url, [])) for r in report.urls[detail:]
        )
    return view


def model_view(report: CheckReport) -> str:
    """Compact JSON for the model, never longer than MAX_CHECKS_JSON characters.

    Each URL appears once, shortened (the message holds it in full), with its own findings
    beside it; other findings are listed once. Should a message still produce more, URL
    details are dropped from the end until it fits, and the summary says how many.
    """
    detail, general_limit = len(report.urls), len(report.findings)
    while True:
        view = _view(report, detail=detail, general_limit=general_limit)
        rendered = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
        if len(rendered) <= MAX_CHECKS_JSON or (detail == 0 and general_limit == 0):
            return rendered
        if detail > 0:
            detail = max(0, detail - max(1, detail // 4))
        else:
            general_limit = max(0, general_limit - max(1, general_limit // 4))
