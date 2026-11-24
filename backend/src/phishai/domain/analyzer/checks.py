"""Deterministic checks over a pasted message: a safety net under the model's verdict.

The checks are pure string parsing (`urls`, `redirects`, `headers`, `evidence`): nothing is
fetched or resolved, so pasted content cannot cause outbound requests. Their facts are given
to the model to explain (`CheckReport.for_model`) and their findings can only raise the
verdict (`apply_verdict_floor`): a high finding rules out "likely_legitimate", nothing here
ever lowers a verdict, and the result is guidance, not a guarantee. If the checks
themselves fail, the final answer says so and is never rated likely_legitimate.

Pasted content is plain text. People paste what they copied from a mail app or a message;
pasted HTML source is text like anything else, with no markup structure to read (or
misread). In it the checks find:

- web URLs: tokens starting with http:// or https:// (any case), and scheme-less ones
  ("www.", "//host/", or a host name with a path; in a pasted URL any host name). A token
  with another scheme (ftp://, www.attacker://) is never a web URL and is on no company's
  domain. Text with character references or percent escapes is also read once decoded
  (`_readings`), and a URL continued across a tab or line break as a browser reads it
  (`urls.url_runs`);
- the URLs carried inside those (`redirects`), to the 20 redirects a browser follows;
- every header field the checks read, wherever it is (`headers`), and email addresses.

High findings, the only ones that set the floor, are reserved for what is deceptive by
construction in the text itself, which genuine mail does not write:

1. a URL whose host is an IP address, in any form;
2. a URL written so that a person and a browser read different hosts: userinfo
   (bank.example@evil.test), a backslash, invisible characters, a percent escaped host, an
   A-label that does not decode, or a host whose browser reading cannot be computed;
3. a host with letters of more than one script in a label;
4. a host imitating a known company (`lookalikes.imitation`): its brand joined to words
   with a hyphen, its brand or true domain in front of an unrelated registrable domain,
   its brand in another script's letters or with digits for letters, or a host older
   software reads as its domain (americanexpreß.com); and a host with a domain-shaped label
   in front of its registrable domain (bank.com.evil.test). A link whose label claims a
   company and whose target is such a host is high because of the host;
5. a From field whose display name shows an address on another domain than an address
   the field is sent from;
6. a Reply-To on another registrable domain than a From address on the true domain of a
   known company that hosts no user content (a bank, a carrier, a payroll service). A
   company that relays its users' messages (a calendar invitation, a shared file) sets the
   Reply-To to the user who wrote it, so there it is medium.

Everything else is medium or low, however suspicious, because genuine mail can show it:
authentication failures (the pasted header block is attacker writable, and mailing lists
and forwarders legitimately fail DMARC, so a result must neither floor nor reassure), two
From mailboxes on different domains, a non-ASCII host imitating no one, abused TLDs, plain
http, a tracking or unknown link domain, a URL carried in another URL's query (high only on
a known redirect endpoint's declared destination, which is where the browser lands).

Monotonicity. Text added to the message can never take a high finding away or make the
positive summary true: every finding is a union over everything present, no decision
depends on a position in the text, nothing is capped before it is checked (the API bounds
a message at 20,000 characters and every check is linear), and no fact cancels a finding.
tests/unit/test_analyzer_monotonicity.py checks this over generated messages and edits.
The checks are total: an unexpected error inside them becomes one medium finding with no
text from the message, and only its type is logged.
"""

import html
import json
from collections import deque
from collections.abc import Iterable, Iterator
from typing import Any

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
    ADDRESS_IN_TEXT,
    FAILED_RESULTS,
    AuthenticationHeader,
    HeaderReport,
    Mailbox,
    parse_email_headers,
)
from phishai.domain.analyzer.redirects import (
    MAX_REDIRECTS,
    Carried,
    carried_urls,
    redirect_endpoint,
)
from phishai.domain.analyzer.urls import (
    UrlReport,
    classify,
    parse_domain,
    parse_url,
    readable_text,
    text_urls,
)
from phishai.domain.lookalikes import organization_of
from phishai.domain.models import DomainModel, IndicatorCategory
from phishai.observability import logger

_I = IndicatorCategory
_SEVERITY_ORDER = (Level.LOW, Level.MEDIUM, Level.HIGH)
# The check results sent to the model never exceed this many characters (about 12,000
# tokens), whatever the input; tests/unit/test_analyzer_hostile.py holds it to that.
MAX_CHECKS_JSON = 40_000
_SHOWN_URL = 160  # characters of a URL shown in the check results; the message has it all
_SHOWN_TEXT = 120
_SHOWN_MAILBOXES = 10
UNANALYSED = "the automated checks could not read this message"


class Finding(DomainModel):
    """A warning sign with what it is about, normalised (`target`): the host a URL leads
    to, the address a display name shows, the domain a result is about. Two findings about
    the same thing written two ways (case, character references, percent escapes) have the
    same target."""

    category: IndicatorCategory
    severity: Level
    evidence: str
    target: str

    def indicator(self) -> AnalysisIndicator:
        return AnalysisIndicator(
            category=self.category, evidence=self.evidence, severity=self.severity
        )


class CheckReport(DomainModel):
    """The facts every check produced, and the warning signs they amount to."""

    urls: tuple[UrlReport, ...]
    headers: HeaderReport
    evidence: Evidence
    findings: tuple[AnalysisIndicator, ...]
    all_findings: tuple[Finding, ...]
    # The checks themselves failed. That says nothing about the message, so it is no
    # warning sign; the model is told, so it does not read the missing findings as clean,
    # and the final answer says so and is never likely_legitimate (apply_verdict_floor).
    checks_failed: bool = False

    def for_model(self) -> str:
        """The check results as compact JSON, each URL once, at most MAX_CHECKS_JSON long."""
        return model_view(self)

    def high_targets(self) -> frozenset[tuple[IndicatorCategory, str]]:
        """(category, target) of every high finding."""
        return frozenset(
            (f.category, f.target) for f in self.all_findings if f.severity is Level.HIGH
        )


def _finding(
    category: IndicatorCategory, evidence: str | None, severity: Level, target: str
) -> Finding:
    # Evidence is shown as written; a finding is never dropped for lack of it.
    return Finding(category=category, severity=severity, evidence=evidence or target, target=target)


def url_target(report: UrlReport) -> str:
    """What a URL finding is about: the host a browser connects to, however the URL is
    written (case, escapes, character references) and whatever path follows it."""
    return f"host:{report.host}" if report.valid else f"unreadable:{report.url}"


def url_findings(report: UrlReport) -> Iterator[Finding]:
    """Warning signs in one URL's structure and the brand its host may imitate."""
    if not report.valid:
        return
    url, target = report.url, url_target(report)
    if report.ambiguities or report.is_ip_literal:  # rules 1 and 2
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.HIGH, target)
    _, imitated, _ = domain_fact(report.host, report.unicode_host, report.attributable)
    lookalike = imitated is not None and imitated[1].is_lookalike
    deviation = report.transitional_host and organization_of(report.transitional_host)
    if report.mixed_script or report.embedded_domain or deviation or lookalike:  # rules 3, 4
        yield _finding(_I.LOOKALIKE_DOMAIN, url, Level.HIGH, target)
    elif report.punycode or report.non_ascii:
        yield _finding(_I.LOOKALIKE_DOMAIN, url, Level.MEDIUM, target)
    if report.excessive_subdomains or report.suspicious_tld:
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.MEDIUM, target)
    if report.scheme == "http":
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.LOW, target)


def _capped(findings: Iterable[Finding], keep_high: bool) -> Iterator[Finding]:
    for finding in findings:
        if finding.severity is Level.HIGH and not keep_high:
            yield finding.model_copy(update={"severity": Level.MEDIUM})
        else:
            yield finding


def _strongest(findings: Iterable[Finding]) -> tuple[AnalysisIndicator, ...]:
    """One indicator per category and evidence, at its highest severity, first seen first."""
    best: dict[tuple[IndicatorCategory, str], Finding] = {}
    for finding in findings:
        key = (finding.category, finding.evidence)
        current = best.get(key)
        rank = _SEVERITY_ORDER.index(finding.severity)
        if current is None or rank > _SEVERITY_ORDER.index(current.severity):
            best[key] = finding
    return tuple(f.indicator() for f in best.values())


# Headers and addresses -------------------------------------------------------------------


def _domain_key(address: str) -> str:
    """The registrable domain of an address, or its domain as written if not readable."""
    domain = address.rpartition("@")[2]
    report = parse_domain(domain)
    return (report.registrable_domain if report else None) or domain.lower()


def _imitating(headers: HeaderReport) -> tuple[ImitatingAddress, ...]:
    found: dict[str, ImitatingAddress] = {}
    for field in headers.fields:
        for mailbox in field.mailboxes:
            _, imitated, _ = domain_fact(
                mailbox.domain, mailbox.unicode_domain, mailbox.attributable
            )
            if imitated is not None and imitated[1].is_lookalike and mailbox.address not in found:
                org, structure = imitated
                found[mailbox.address] = ImitatingAddress(
                    address=mailbox.address, brand_imitated=org.name, imitation=structure
                )
    return tuple(found.values())


def _result_findings(header: AuthenticationHeader, senders: frozenset[str]) -> Iterator[Finding]:
    """Findings of one authentication header, medium at most: the block is attacker
    writable, and lists and forwarders fail DMARC for genuine mail."""
    dmarc = [r for r in header.results if r.method == "dmarc"]
    if len(dmarc) > 1:
        yield _finding(_I.SENDER_MISMATCH, "more than one dmarc result", Level.MEDIUM, "dmarc:")
    for result in dmarc:
        domains = [parse_domain(v) for v in result.values("header.from")]
        if any(d is None or d.registrable_domain is None for d in domains):
            yield _finding(_I.SENDER_MISMATCH, "unreadable header.from", Level.MEDIUM, "dmarc:?")
        aligned = any(d is not None and d.registrable_domain in senders for d in domains)
        if result.result in FAILED_RESULTS and (aligned or not domains):
            evidence = f"dmarc={result.result}"
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, evidence)
    for method in ("spf", "dkim"):
        results = [r for r in header.results if r.method == method]
        if method == "dkim" and any(r.result == "pass" for r in results):
            continue  # one broken signature beside a good one is normal
        for result in results:
            if result.result in FAILED_RESULTS:
                evidence = f"{method}={result.result}"
                yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, evidence)


def _spoofing(headers: HeaderReport) -> Iterator[Finding]:
    """Rule 5: a From field whose display text shows an address on another domain than an
    address the field is sent from. Read for the field as a whole, in both of its readings
    (`headers`), so that no mailbox, separator, quote or parenthesis added to it can make a
    shown address match: more mailboxes can only add a domain that differs."""
    for field in headers.fields:
        if field.name != "From":
            continue
        for mailboxes, shown_in_field in (
            (field.mailboxes, field.shown_addresses),
            (field.loose_mailboxes, field.loose_shown),
        ):
            domains = {_domain_key(m.address) for m in mailboxes}
            names = {s: m.display_name for m in mailboxes for s in m.shown_addresses}
            for shown in dict.fromkeys([*shown_in_field, *names]):
                if domains - {_domain_key(shown)}:
                    evidence = names.get(shown) or shown
                    yield _finding(_I.SENDER_MISMATCH, evidence, Level.HIGH, f"display:{shown}")


def _reply_to(headers: HeaderReport) -> Iterator[Finding]:
    """Rule 6, and medium for any other Reply-To on a domain a From does not use."""
    froms = [
        m for f in headers.fields if f.name == "From" for m in (*f.mailboxes, *f.loose_mailboxes)
    ]
    company = {
        m.registrable_domain
        for m in froms
        if m.attributable
        and (owner := organization_of(m.domain)) is not None
        and not owner.hosts_user_content
    }
    senders = {m.registrable_domain for m in headers.from_mailboxes}
    replies = [
        m
        for f in headers.fields
        if f.name == "Reply-To"
        for m in (*f.mailboxes, *f.loose_mailboxes)
    ]
    for mailbox in {m.address: m for m in replies}.values():
        target = f"reply-to:{mailbox.address}"
        if any(domain != mailbox.registrable_domain for domain in company):
            yield _finding(_I.SENDER_MISMATCH, mailbox.address, Level.HIGH, target)
        elif any(domain != mailbox.registrable_domain for domain in senders):
            yield _finding(_I.SENDER_MISMATCH, mailbox.address, Level.MEDIUM, target)


def _header_findings(headers: HeaderReport) -> Iterator[Finding]:
    if not headers.headers_found:
        return
    yield from _spoofing(headers)
    yield from _reply_to(headers)
    for field in headers.fields:
        domains = {m.registrable_domain for m in field.mailboxes if m.registrable_domain}
        if field.name == "From" and len(domains) > 1:
            evidence = "addresses on more than one domain in From"
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, "from:domains")
    if headers.from_fields > 1:
        yield _finding(_I.SENDER_MISMATCH, "more than one From header", Level.MEDIUM, "from:fields")
    for name in headers.unreadable:
        yield _finding(_I.SENDER_MISMATCH, f"unreadable {name}", Level.MEDIUM, f"unreadable:{name}")
    senders = headers.from_domains
    for header in headers.authentication:
        if not header.readable:
            evidence = f"unreadable {header.field}"
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, evidence)
        yield from _result_findings(header, senders)
    from_domains = [m.registrable_domain for m in headers.from_mailboxes]
    for mailbox in headers.return_path:  # common for bulk senders, so weak on its own
        if any(d != mailbox.registrable_domain for d in from_domains):
            target = f"return-path:{mailbox.address}"
            yield _finding(_I.SENDER_MISMATCH, mailbox.address, Level.LOW, target)
    for imitating in _imitating(headers):
        target = f"address:{imitating.address}"
        yield _finding(_I.LOOKALIKE_DOMAIN, imitating.address, Level.MEDIUM, target)


def _address_findings(texts: Iterable[str]) -> Iterator[Finding]:
    """An email address anywhere in the text on a lookalike of a company's domain."""
    for address in dict.fromkeys(
        a.lower() for text in texts for a in ADDRESS_IN_TEXT.findall(text)
    ):
        domain = parse_domain(address.rpartition("@")[2])
        if domain is None:
            continue
        _, imitated, _ = domain_fact(domain.host, domain.unicode_host, domain.attributable)
        if imitated is not None and imitated[1].is_lookalike:
            yield _finding(_I.LOOKALIKE_DOMAIN, address, Level.MEDIUM, f"address:{address}")


def _sender_fact(headers: HeaderReport) -> SenderFact | None:
    """The sender's facts. With more than one From there is no one sender to speak for."""
    if headers.multiple_from or len(headers.from_mailboxes) != 1 or "From" in headers.unreadable:
        return None
    [mailbox] = headers.from_mailboxes
    owner, _, fact = domain_fact(mailbox.domain, mailbox.unicode_domain, mailbox.attributable)
    return SenderFact(
        address=mailbox.address,
        organization=owner.name if owner else None,
        hosts_user_content=owner.hosts_user_content if owner else False,
        fact=fact,
    )


# URLs ----------------------------------------------------------------------------------


def _readings(content: str) -> list[tuple[str, str]]:
    """(text, source): the text, and once more with its character references decoded if it
    holds any, as they can hide a URL from a plain scan (h&#116;tps://). Percent escapes in
    a host are decoded by the URL parser itself (`urls`)."""
    readings = [(content, "text")]
    decoded = html.unescape(content)
    if decoded != content:
        readings.append((decoded, "decoded text"))
    return readings


def _signature(report: UrlReport) -> tuple[object, ...]:
    """Everything any check reads from a URL: its host, how it is written, what it carries."""
    return (
        report.valid,
        report.error,
        report.scheme,
        report.host,
        report.unicode_host,
        report.port,
        report.userinfo,
        report.ambiguities,
        report.non_ascii,
        report.transitional_host,
        redirect_endpoint(report),
        tuple(carried_urls(report)),
    )


def _candidates(kind: MessageKind, content: str) -> tuple[dict[str, list[str]], list[str]]:
    """({web URL: how it was found}, URLs of another scheme), in order."""
    web: dict[str, list[str]] = {}
    other: list[str] = []
    for text, source in _readings(content):
        for found in text_urls(text, any_host=kind is MessageKind.URL):
            if source == "text" and html.unescape(found.url) != found.url:
                continue  # read decoded: as written it is no URL, or the same one
            kind_and_text = classify(found.url)
            if kind_and_text is None:
                continue
            if kind_and_text[0] == "other":
                if found.url not in other:
                    other.append(found.url)
                continue
            how = source
            if found.cut is not None:
                cut = classify(found.cut)
                if (
                    cut is not None
                    and cut[0] == "web"
                    and _signature(parse_url(kind_and_text[1])) == _signature(parse_url(cut[1]))
                ):
                    continue  # a longer path only: nothing a check reads changes
                how = f"{source}, read across a line break"
            sources = web.setdefault(kind_and_text[1], [])
            if how not in sources:
                sources.append(how)
    return web, other


class _Carried:
    """The URLs carried inside the message's URLs (redirects.carried_urls), each read once."""

    def __init__(self) -> None:
        self._reports: dict[str, UrlReport] = {}
        self._children: dict[str, list[Carried]] = {}

    def report(self, url: str) -> UrlReport:
        if url not in self._reports:
            self._reports[url] = parse_url(url)
        return self._reports[url]

    def _of(self, report: UrlReport) -> list[Carried]:
        if report.url not in self._children:
            self._children[report.url] = carried_urls(report)
        return self._children[report.url]

    def walk(self, root: UrlReport) -> tuple[dict[str, bool], bool]:
        """({carried URL: reached through declared destinations only}, whether more lie
        deeper than MAX_REDIRECTS), breadth first, so each is found at its shallowest."""
        found: dict[str, bool] = {}
        deeper = False
        queue = deque([(root, 0, True)])
        while queue:
            report, depth, chain = queue.popleft()
            children = self._of(report)
            if children and depth == MAX_REDIRECTS:
                deeper = True
                continue
            for carried in children:
                destination = chain and carried.destination
                if carried.url in found and (found[carried.url] or not destination):
                    continue
                found[carried.url] = destination
                queue.append((self.report(carried.url), depth + 1, destination))
        return found, deeper


# What stands for the URLs nested deeper than a browser follows: never on a company domain.
_NESTED_TOO_DEEP = EmbeddedUrl(
    url="(more URLs nested deeper than a browser follows redirects)",
    fact=f"nested more than {MAX_REDIRECTS} levels deep; not read",
)


def _url_facts(
    reports: list[UrlReport], sources: list[list[str]]
) -> tuple[list[Finding], list[LinkFact]]:
    carried = _Carried()
    findings: list[Finding] = []
    facts: list[LinkFact] = []
    own: dict[str, tuple[Finding, ...]] = {}
    for report, found_by in zip(reports, sources, strict=True):
        findings += url_findings(report)
        reached, deeper = carried.walk(report)
        embedded: list[EmbeddedUrl] = []
        for url, destination in reached.items():
            if url not in own:
                own[url] = tuple(url_findings(carried.report(url)))
            findings += _capped(own[url], keep_high=destination)
            indicators = tuple(f.indicator() for f in own[url])
            embedded.append(embedded_url(carried.report(url), indicators))
        if deeper:
            target = f"nested:{url_target(report)}"
            findings.append(_finding(_I.SUSPICIOUS_LINK, report.url, Level.MEDIUM, target))
            embedded.append(_NESTED_TOO_DEEP)
        endpoint = redirect_endpoint(report) is not None
        facts.append(
            link_fact(report, tuple(found_by), tuple(embedded), redirect_endpoint=endpoint)
        )
    return findings, facts


def _run_checks(kind: MessageKind, content: str) -> CheckReport:
    content = readable_text(content)
    web, other = _candidates(kind, content)
    reports = [parse_url(url) for url in web]
    findings, facts = _url_facts(reports, list(web.values()))
    headers = parse_email_headers(content)
    findings += _header_findings(headers)
    findings += _address_findings(text for text, _ in _readings(content))
    evidence = summarize(
        tuple(facts),
        non_web_links=tuple(other),
        sender=_sender_fact(headers),
        imitating=_imitating(headers),
    )
    return CheckReport(
        urls=tuple(reports),
        headers=headers,
        evidence=evidence,
        findings=_strongest(findings),
        all_findings=tuple(findings),
    )


def _unanalysed() -> CheckReport:
    """The report when the checks failed: no finding and nothing from the message, no
    positive summary, and a note for the model that the checks could not run."""
    evidence = Evidence(links=(), no_links=False, every_link_on_company_domain=False, companies=())
    return CheckReport(
        urls=(),
        headers=HeaderReport(headers_found=False),
        evidence=evidence,
        findings=(),
        all_findings=(),
        checks_failed=True,
    )


def run_checks(kind: MessageKind, content: str) -> CheckReport:
    """Run every check on the message and collect the findings. Never raises: an
    unexpected error is logged by type only (its message may hold pasted text) and becomes
    a report with no findings that tells the model the checks could not run."""
    try:
        return _run_checks(kind, content)
    except Exception as error:  # noqa: BLE001 - total by design; the type is logged
        logger.warning("analyzer checks failed", extra={"error_type": type(error).__name__})
        return _unanalysed()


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
    ("unverifiable_host", "unverifiable_host"),
)


def _flags(report: UrlReport) -> list[str]:
    flags = [name for name, attribute in _URL_FLAGS if getattr(report, attribute)]
    if report.transitional_host:
        shown = _shown(report.transitional_host, _SHOWN_TEXT)
        flags.append(f"older software reads the host as {shown}")
    if report.scheme == "http":
        flags.append("plain_http")
    if not report.valid:
        flags.append(f"unreadable: {report.error}")
    return flags


def _brief(findings: Iterable[AnalysisIndicator]) -> list[str]:
    return list(dict.fromkeys(f"{f.severity.value} {f.category.value}" for f in findings))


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
    auth = [h for h in headers.authentication if h.field == "Authentication-Results"]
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
            "headers": len(auth),
            "servers": [_shown(h.authserv_id, _SHOWN_TEXT) for h in auth[:_SHOWN_MAILBOXES]],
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
        "headers": _headers_view(report.headers, evidence),
        "summary": {
            "noLinks": evidence.no_links,
            "everyLinkOnCompanyDomain": evidence.every_link_on_company_domain,
            "companies": list(evidence.companies),
            # Every link was checked; true when this report leaves some out for length.
            "truncated": detail < len(report.urls) or detail < len(evidence.non_web_links),
        },
    }
    if evidence.non_web_links:
        view["linksOfAnotherScheme"] = [_shown(u) for u in evidence.non_web_links[:detail]]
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
    detail = max(len(report.urls), len(report.evidence.non_web_links))
    general_limit = len(report.findings)
    while True:
        view = _view(report, detail=detail, general_limit=general_limit)
        if report.checks_failed:
            view["checksFailed"] = UNANALYSED
        rendered = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
        if len(rendered) <= MAX_CHECKS_JSON or (detail == 0 and general_limit == 0):
            return rendered
        if detail > 0:
            detail = max(0, detail - max(1, detail // 4))
        else:
            general_limit = max(0, general_limit - max(1, general_limit // 4))
