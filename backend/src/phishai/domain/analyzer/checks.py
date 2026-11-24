"""Deterministic checks over a pasted message. Every check runs on every message.

The checks are pure string parsing (`urls`, `links`, `redirects`, `headers`, `evidence`):
nothing is fetched or resolved, so pasted content cannot cause outbound requests. Their facts
are given to the model to explain (`CheckReport.for_model`), and their findings set the
verdict floor (`apply_verdict_floor`). The facts in `evidence` only inform the model; why
they never lower a verdict is in that module's docstring.

Monotonicity. The pasted message is attacker controlled text, so the checks are built so
that adding text to it can never take a warning sign away or make the positive summary true:

- every finding is a union over everything present: every header field wherever it is,
  every authentication result and property, every mailbox of every address field, every
  attribute occurrence and link target, every URL from every path and every URL carried in
  one. No decision depends on a position (topmost, first, last) in the text;
- nothing is capped before it is checked (the API bounds a message at 20,000 characters, and
  every check is linear in it); only the report to the model is bounded, and a finding
  survives when its detail is not shown;
- parsing is local: a part that cannot be read adds an "unreadable" finding and never
  replaces what was read around it;
- no finding is cancelled by another fact. A pass never offsets a failure, and the summary
  (`evidence.summarize`) is a statement about every link, which more links can only falsify.

tests/unit/test_analyzer_monotonicity.py checks this property over generated messages and
edits rather than chosen examples.

URLs. Every URL is found by every path (raw text, the text with HTML character references
decoded, decoded HTML attribute values of every tag, anchor and Markdown targets and labels,
and for a pasted URL any token that starts with a host) and read the way a browser reads it
(`urls`). Only http and https targets are web URLs; other link kinds are classified
(`links.classify`). A URL carried in another URL's query or fragment is checked too, with
one rule for how much it can weigh: by itself it proves nothing (a search for a URL, a
return address after sign in), so its findings count at most medium, which never trips the
floor. Only on a chain of declared redirect destinations of known endpoints
(`redirects.REDIRECT_ENDPOINTS`: following it lands on the carried URL) does a high finding
stay high.

Authentication results, from every Authentication-Results and ARC-Authentication-Results
field: a failed DMARC result whose header.from is aligned (RFC 7489 relaxed alignment: equal
organizational domains, from the Public Suffix List) with any address a From field shows is
high, wherever it is. A result about a domain no From shows is an earlier hop's (a mailing
list or forwarder rewrote From, RFC 7489 section 10.5) and produces no finding by itself, so
genuine list and forwarded mail stay clean without trusting any header's position. A failed
SPF or DKIM result is medium: forwarding breaks SPF and gateways break DKIM signatures of
genuine mail whose DMARC result passes, and since no pass may cancel a failure, either one
at high would floor that mail. A passing result is never positive evidence.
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
    OtherLink,
    SenderFact,
    domain_fact,
    embedded_url,
    link_fact,
    summarize,
)
from phishai.domain.analyzer.headers import (
    FAILED_RESULTS,
    AuthenticationHeader,
    HeaderReport,
    Mailbox,
    parse_email_headers,
)
from phishai.domain.analyzer.links import (
    LinkKind,
    LinkReport,
    LinkScan,
    classify,
    mailto_addresses,
    scan_links,
)
from phishai.domain.analyzer.redirects import (
    MAX_REDIRECTS,
    Carried,
    carried_urls,
    redirect_endpoint,
)
from phishai.domain.analyzer.urls import (
    UrlReport,
    parse_domain,
    parse_url,
    readable_text,
    text_urls,
)
from phishai.domain.lookalikes import organization_of
from phishai.domain.models import DomainModel, IndicatorCategory

_I = IndicatorCategory
_SEVERITY_ORDER = (Level.LOW, Level.MEDIUM, Level.HIGH)
# The check results sent to the model never exceed this many characters (about 12,000
# tokens), whatever the input; tests/unit/test_analyzer_hostile.py holds it to that.
MAX_CHECKS_JSON = 40_000
_SHOWN_URL = 160  # characters of a URL shown in the check results; the message has it all
_SHOWN_TEXT = 120
_SHOWN_MAILBOXES = 10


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
    links: tuple[LinkReport, ...]
    headers: HeaderReport
    evidence: Evidence
    findings: tuple[AnalysisIndicator, ...]
    all_findings: tuple[Finding, ...]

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
    """What a URL finding is about: the host a browser connects to. Every warning sign of a
    URL is about where it leads, and the host is the same however the URL is written (case,
    escapes, character references) and whatever path follows it."""
    return f"host:{report.host}" if report.valid else f"unreadable:{report.url}"


def url_findings(report: UrlReport) -> Iterator[Finding]:
    """Warning signs in one URL's structure and the brand its host may imitate."""
    if not report.valid:
        return
    url, target = report.url, url_target(report)
    # https://bank.example@evil.test/ and https://evil.test\@bank.example/ each show one host
    # and open another; escapes, hidden characters and odd IPv4 forms hide the real one.
    if report.ambiguities:
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.HIGH, target)
    if report.is_ip_literal:
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.HIGH, target)
    # A host older software reads as a company's domain (americanexpreß.com).
    deviation = report.transitional_host and organization_of(report.transitional_host)
    if report.mixed_script or report.invalid_punycode or report.embedded_domain or deviation:
        yield _finding(_I.LOOKALIKE_DOMAIN, url, Level.HIGH, target)
    elif report.punycode or report.non_ascii:
        yield _finding(_I.LOOKALIKE_DOMAIN, url, Level.MEDIUM, target)
    if report.excessive_subdomains or report.suspicious_tld:
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.MEDIUM, target)
    if report.scheme == "http":
        yield _finding(_I.SUSPICIOUS_LINK, url, Level.LOW, target)
    if not report.ambiguities and not report.is_ip_literal:
        _, imitated, _ = domain_fact(report.host, report.unicode_host, report.attributable)
        if imitated is not None and imitated[1].is_lookalike:
            yield _finding(_I.LOOKALIKE_DOMAIN, url, Level.MEDIUM, target)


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


# Headers -------------------------------------------------------------------------------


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


def _aligned(domain: str | None, senders: frozenset[str]) -> bool:
    return domain is not None and domain in senders


def _dmarc_findings(header: AuthenticationHeader, senders: frozenset[str]) -> Iterator[Finding]:
    """A failed DMARC result is about its header.from, and, so that no text added inside the
    header can detach a property from its result, about every header.from the header names;
    it is high when any of them is aligned with a From. Both readings of the header
    count (`headers._lex`: strict, and loose with quotes and parentheses read as spaces).
    """
    dmarc = [r for r in header.results if r.method == "dmarc"]
    if len(dmarc) > 1:
        yield _finding(
            _I.SENDER_MISMATCH, "more than one dmarc result", Level.MEDIUM, "dmarc:several"
        )
    for written in dict.fromkeys(v for r in dmarc for v in r.values("header.from")):
        domain = parse_domain(written)
        if domain is None or domain.registrable_domain is None:
            yield _finding(
                _I.SENDER_MISMATCH, "unreadable header.from", Level.MEDIUM, "dmarc:unreadable"
            )
    readings = (*header.results, *header.loose_results)
    named = dict.fromkeys(v for r in readings for v in r.values("header.from"))
    aligned = [
        d.registrable_domain
        for value in named
        if (d := parse_domain(value)) is not None and _aligned(d.registrable_domain, senders)
    ]
    failures = dict.fromkeys(
        r.result for r in readings if r.method == "dmarc" and r.result in FAILED_RESULTS
    )
    for failure in failures:
        evidence = f"dmarc={failure}"
        for registrable in dict.fromkeys(aligned):
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.HIGH, f"{evidence}:{registrable}")
        if not named:
            # Which From it judged is not stated: a failure to report, not one to floor on.
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, f"{evidence}:")


def _result_findings(header: AuthenticationHeader, senders: frozenset[str]) -> Iterator[Finding]:
    """Findings of one authentication header. Each result stands alone: none cancels one."""
    yield from _dmarc_findings(header, senders)
    spf = [r for r in header.results if r.method == "spf"]
    if len({r.result for r in spf}) > 1:
        yield _finding(_I.SENDER_MISMATCH, "spf results disagree", Level.MEDIUM, "spf:disagree")
    for result in spf:
        if result.result in FAILED_RESULTS:
            evidence = f"spf={result.result}"
            yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, evidence)
    dkim = [r for r in header.results if r.method == "dkim"]
    if not any(
        r.result == "pass" for r in dkim
    ):  # one broken signature beside a good one is normal
        for result in dkim:
            if result.result in FAILED_RESULTS:
                evidence = f"dkim={result.result}"
                yield _finding(_I.SENDER_MISMATCH, evidence, Level.MEDIUM, evidence)


def _authentication_findings(headers: HeaderReport) -> Iterator[Finding]:
    senders = headers.from_domains
    for header in headers.authentication:
        if not header.readable:
            yield _finding(
                _I.SENDER_MISMATCH,
                f"unreadable {header.field}",
                Level.MEDIUM,
                f"unreadable:{header.field}",
            )
        yield from _result_findings(header, senders)


def _spoofing(headers: HeaderReport) -> Iterator[Finding]:
    """A display name that shows an address other than the one it is sent from: for each
    mailbox, and for the field as a whole (a shown address that is none of its mailboxes),
    so that no separator added between a display name and its address hides it. Both
    readings of each field count (`headers._lex`)."""
    for field in headers.fields:
        if field.name != "From":
            continue
        for mailboxes, shown_in_field in (
            (field.mailboxes, field.shown_addresses),
            (field.loose_mailboxes, field.loose_shown),
        ):
            for mailbox in mailboxes:
                for shown in mailbox.shown_addresses:
                    if shown != mailbox.address:
                        yield _finding(
                            _I.SENDER_MISMATCH, mailbox.display_name, Level.HIGH, f"display:{shown}"
                        )
            addresses = {m.address for m in mailboxes}
            for shown in shown_in_field:
                if shown not in addresses:
                    yield _finding(_I.SENDER_MISMATCH, shown, Level.HIGH, f"display:{shown}")


def _several_domains(headers: HeaderReport) -> Iterator[Finding]:
    """One From field with mailboxes on more than one organizational domain. Clients show
    one of them and DMARC cannot judge such a field (RFC 7489 section 6.6.1), so whichever
    is authenticated, another is what the reader may see: high, for each such mailbox."""
    for field in headers.fields:
        if field.name != "From":
            continue
        for mailboxes in (field.mailboxes, field.loose_mailboxes):
            domains = {m.registrable_domain for m in mailboxes if m.registrable_domain}
            if len(domains) < 2:  # noqa: PLR2004
                continue
            for mailbox in mailboxes:
                yield _finding(
                    _I.SENDER_MISMATCH,
                    mailbox.address,
                    Level.HIGH,
                    f"from-domains:{mailbox.address}",
                )


def _misaligned(
    mailboxes: tuple[Mailbox, ...], senders: list[str | None], severity: Level, kind: str
) -> Iterator[Finding]:
    for mailbox in mailboxes:
        if any(s != mailbox.registrable_domain for s in senders):
            yield _finding(
                _I.SENDER_MISMATCH, mailbox.address, severity, f"{kind}:{mailbox.address}"
            )


def _header_findings(headers: HeaderReport) -> Iterator[Finding]:
    if not headers.headers_found:
        return
    yield from _spoofing(headers)
    yield from _several_domains(headers)
    if headers.from_fields > 1:
        yield _finding(_I.SENDER_MISMATCH, "more than one From header", Level.MEDIUM, "from:fields")
    if headers.several_in_one_from:
        yield _finding(
            _I.SENDER_MISMATCH, "more than one address in From", Level.MEDIUM, "from:addresses"
        )
    for name in headers.unreadable:
        yield _finding(_I.SENDER_MISMATCH, f"unreadable {name}", Level.MEDIUM, f"unreadable:{name}")
    yield from _authentication_findings(headers)
    senders = [m.registrable_domain for m in headers.from_mailboxes]
    yield from _misaligned(headers.reply_to, senders, Level.MEDIUM, "reply-to")
    # A bounce address on another domain is common for bulk senders, so weak on its own.
    yield from _misaligned(headers.return_path, senders, Level.LOW, "return-path")
    for imitating in _imitating(headers):
        yield _finding(
            _I.LOOKALIKE_DOMAIN, imitating.address, Level.MEDIUM, f"address:{imitating.address}"
        )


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


# Links from every path ----------------------------------------------------------------


class _Candidates:
    """Every link found, by kind, with the paths that found it, in order."""

    def __init__(self, bases: tuple[str, ...]) -> None:
        self.bases = bases
        self.web: dict[str, list[str]] = {}
        self.other: dict[tuple[LinkKind, str], list[str]] = {}

    def add(self, value: str, source: str) -> None:
        for kind, text in classify(value, self.bases):
            if kind is LinkKind.RELATIVE:
                continue
            sources = (
                self.web.setdefault(text, [])
                if kind is LinkKind.WEB
                else (self.other.setdefault((kind, text), []))
            )
            if source not in sources:
                sources.append(source)

    def add_text(self, text: str, source: str, *, bare_hosts: bool = False) -> None:
        for found in text_urls(text, bare_hosts=bare_hosts):
            if html.unescape(found.url) != found.url:
                continue  # read where character references are decoded (_candidates)
            if found.cut is None:
                self.add(found.url, source)
            elif _reads_differently(found.url, found.cut):
                self.add(found.url, f"{source}, read across a line break")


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


def _reads_differently(joined: str, cut: str) -> bool:
    """Whether a reading across a line break changes anything a check reads. A URL at the
    end of a line followed by a word usually only gains a longer path, which no check reads."""
    kinds = classify(joined), classify(cut)
    if kinds[0] != [(LinkKind.WEB, joined)] or kinds[1] != [(LinkKind.WEB, cut)]:
        return True
    return _signature(parse_url(joined)) != _signature(parse_url(cut))


def _candidates(kind: MessageKind, content: str, scan: LinkScan) -> _Candidates:
    found = _Candidates(scan.bases)
    # A pasted URL may lack a scheme ("bank-login.test/verify"), so its tokens are read too.
    # A URL written with character references is read as HTML reads it, decoded: written
    # as is, it is no URL (&#104;ttps://), or the same one with another path.
    found.add_text(content, "text", bare_hosts=kind is MessageKind.URL)
    decoded = html.unescape(content)
    if decoded != content:
        found.add_text(decoded, "decoded text", bare_hosts=kind is MessageKind.URL)
    for link in scan.links:
        for target in link.targets:
            found.add(target, "link target")
        found.add_text(link.text, "link label")
    for value in scan.attributes:
        found.add(value, "attribute")
    return found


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
        deeper than MAX_REDIRECTS), for the URLs carried in the root at any depth up to
        that. Breadth first, so each URL is found at its shallowest depth."""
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


def _other_link(kind: LinkKind, target: str, sources: list[str]) -> tuple[OtherLink, list[Finding]]:
    findings: list[Finding] = []
    if kind is LinkKind.MAILTO:
        addresses = mailto_addresses(target)
        organizations: list[str | None] = []
        on_company = bool(addresses)
        for address in addresses:
            domain = parse_domain(address.rpartition("@")[2])
            owner, imitated, _ = (
                domain_fact(domain.host, domain.unicode_host, domain.attributable)
                if domain
                else (None, None, "")
            )
            organizations.append(owner.name if owner else None)
            on_company = on_company and owner is not None and not owner.hosts_user_content
            if imitated is not None and imitated[1].is_lookalike:
                findings.append(
                    _finding(_I.LOOKALIKE_DOMAIN, address, Level.MEDIUM, f"address:{address}")
                )
        names = sorted({o for o in organizations if o})
        fact = (
            "an email address on " + ", ".join(f"{n}'s domain" for n in names)
            if names and on_company
            else "an email address the checks do not attribute to a company"
        )
        return (
            OtherLink(
                kind=kind,
                target=target,
                sources=tuple(sources),
                fact=fact,
                addresses=tuple(addresses),
                organizations=tuple(organizations),
                on_company_domain=on_company,
            ),
            findings,
        )
    if kind is LinkKind.SCRIPT:
        findings.append(_finding(_I.SUSPICIOUS_LINK, target, Level.MEDIUM, f"script:{target}"))
    facts = {
        LinkKind.PHONE: "a phone number the message supplies, on no domain",
        LinkKind.SCRIPT: "code or inline content that no domain serves",
        LinkKind.OTHER: "a link that opens an application or protocol, not a web page",
    }
    return OtherLink(kind=kind, target=target, sources=tuple(sources), fact=facts[kind]), findings


def _label_findings(links: tuple[LinkReport, ...]) -> Iterator[Finding]:
    for link in links:
        for target in link.mismatched:  # the label shows a domain the link does not land on
            parsed = parse_url(target)
            key = url_target(parsed) if parsed.valid else target
            yield _finding(_I.SUSPICIOUS_LINK, target, Level.HIGH, f"label:{key}")


def run_checks(kind: MessageKind, content: str) -> CheckReport:
    """Run every check on the message and collect the findings."""
    content = readable_text(content)
    scan = scan_links(content)
    candidates = _candidates(kind, content, scan)
    headers = parse_email_headers(content)
    reports = [parse_url(url) for url in candidates.web]
    carried = _Carried()
    findings: list[Finding] = []
    facts: list[LinkFact] = []
    own: dict[str, tuple[Finding, ...]] = {}

    def findings_of(url: str) -> tuple[Finding, ...]:
        if url not in own:
            own[url] = tuple(url_findings(carried.report(url)))
        return own[url]

    for report, sources in zip(reports, candidates.web.values(), strict=True):
        findings += url_findings(report)
        reached, deeper = carried.walk(report)
        embedded: list[EmbeddedUrl] = []
        for url, destination in reached.items():
            inner = findings_of(url)
            findings += _capped(inner, keep_high=destination)
            embedded.append(embedded_url(carried.report(url), tuple(f.indicator() for f in inner)))
        if deeper:
            findings.append(
                _finding(
                    _I.SUSPICIOUS_LINK, report.url, Level.MEDIUM, f"nested:{url_target(report)}"
                )
            )
            embedded.append(_NESTED_TOO_DEEP)
        facts.append(
            link_fact(
                report,
                tuple(sources),
                tuple(embedded),
                redirect_endpoint=redirect_endpoint(report) is not None,
            )
        )
    others: list[OtherLink] = []
    for (link_kind, target), sources in candidates.other.items():
        other, extra = _other_link(link_kind, target, sources)
        others.append(other)
        findings += extra
    findings += _label_findings(scan.links)
    findings += _header_findings(headers)
    evidence = summarize(
        tuple(facts),
        other_links=tuple(others),
        sender=_sender_fact(headers),
        imitating=_imitating(headers),
    )
    return CheckReport(
        urls=tuple(reports),
        links=scan.links,
        headers=headers,
        evidence=evidence,
        findings=_strongest(findings),
        all_findings=tuple(findings),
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
    ("unverifiable_host", "unverifiable_host"),
)


def _flags(report: UrlReport) -> list[str]:
    flags = [name for name, attribute in _URL_FLAGS if getattr(report, attribute)]
    if report.transitional_host:
        flags.append(
            f"older software reads the host as {_shown(report.transitional_host, _SHOWN_TEXT)}"
        )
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
    others = [
        {"link": _shown(o.target), "kind": o.kind.value, "fact": o.fact}
        for o in evidence.other_links[:detail]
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
            # Every link was checked; true when this report leaves some out for length.
            "truncated": detail < len(report.urls) or detail < len(evidence.other_links),
        },
    }
    if others:
        view["otherLinks"] = others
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
    detail = max(len(report.urls), len(report.evidence.other_links))
    general_limit = len(report.findings)
    while True:
        view = _view(report, detail=detail, general_limit=general_limit)
        rendered = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
        if len(rendered) <= MAX_CHECKS_JSON or (detail == 0 and general_limit == 0):
            return rendered
        if detail > 0:
            detail = max(0, detail - max(1, detail // 4))
        else:
            general_limit = max(0, general_limit - max(1, general_limit // 4))
