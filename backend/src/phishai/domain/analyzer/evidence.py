"""Facts a genuine message would also show, and why none of them may lower a verdict.

The findings in `checks` are warning signs and set a floor under the verdict. Left with
only those, the model has to recognise a genuine message by impression, and in practice it
rated real one-time codes and receipts "suspicious". So code also establishes the facts
that speak for a message, from the same parsers and the same list of companies the
generator is held to (`phishai.domain.organizations`):

- for every link: which organization's true domains serve it ("official"), or why it is
  not official although it is on a true domain: the page is one anyone can publish there
  (a shared file, a form, a site, a payment or chat link, a short link, a profile), or the
  link carries another URL to redirect to;
- whether every link is official, or the message has no link at all;
- for the sender: which organization's true domain the From address uses, and whether
  the pasted Authentication-Results claim spf, dkim and dmarc all pass for exactly that
  domain, with no header disagreeing;
- the other way round, a company's brand inside a domain it does not own
  (chase-account-review.com), which `checks` reports as a medium finding.

These facts are given to the model with the check results, and the instructions say what
each does and does not establish. Code does not use them to bound the verdict from above.
A ceiling symmetrical to the floor ("these facts rule out likely_phishing") would let the
pasted text, which the attacker wrote, lower the verdict, and every one of these facts can
be produced by an attacker or does not imply safety:

- Headers are text. A learner who pastes only the body of an email pastes whatever the
  attacker put at its top, so header-like lines there are parsed as headers; and an
  attacker can add an Authentication-Results header to the mail they send, below the one
  the receiving server writes. A pass in pasted headers is a claim, not a verification.
- A From address at a company's true domain is exactly what spoofing writes; only the
  receiving server's DMARC result vouches for it, and that result is pasted text too.
- The links in pasted text are not always the links in the message: copying a rendered
  email keeps a label that shows https://www.paypal.com and drops the href behind it.
- A true domain hosts anyone's content. The list of such hosts here is necessarily
  incomplete (a company runs hundreds of services), and some attacks run entirely on the
  company's own systems: a real PayPal invoice, sent by PayPal and passing DMARC, whose
  seller note is a fake renewal with a phone number to call.
- No link at all is no reassurance either: gift card fraud, callback scams and MFA
  fatigue messages have none.

So the asymmetry is deliberate. Pasted text may raise the verdict (a finding, a failed
check) but never lower it; positive facts only corroborate a message the model already
finds clean of warning signs, and missing or incomplete positive facts never produce a
finding. A gap in the lists below can therefore only make a link look official to the
model, never move a verdict in code. The parsers keep to the same rule where text could
be added to hide a warning sign: the worst authentication result in any header is the
one reported, alignment is checked against every From address, a second From leaves no
sender to vouch for, and a URL shown as a link's label is not counted as a link.
"""

import re
from urllib.parse import parse_qsl, unquote

from phishai.domain.analyzer.headers import HeaderReport
from phishai.domain.analyzer.links import LinkReport
from phishai.domain.analyzer.urls import UrlReport, parse_url, registrable_domain
from phishai.domain.lookalikes import HOMOGLYPHS
from phishai.domain.models import DomainModel
from phishai.domain.organizations import ORGANIZATIONS, Organization

# Hosts on true domains where anyone can publish a page, with the path prefixes that are
# theirs; an empty tuple means every path. Matched on the host, or on the registrable
# domain when listed as one, ignoring a leading "www.".
SHARED_CONTENT: dict[str, tuple[str, ...]] = {
    # Files, forms and sites anyone can share
    "docs.google.com": (),
    "drive.google.com": (),
    "sites.google.com": (),
    "script.google.com": (),
    "groups.google.com": (),
    "forms.office.com": (),
    "sway.office.com": (),
    "dropboxusercontent.com": (),
    "dropbox.com": ("/s/", "/scl/", "/sh/", "/t/", "/request/"),
    "box.com": ("/s/", "/shared/"),
    # Payment and chat links to any person or business
    "paypal.me": (),
    "cash.app": (),
    "venmo.com": ("/u/", "/code"),
    "wa.me": (),
    # Short links that may lead anywhere
    "lnkd.in": (),
    "youtu.be": (),
    # Profiles, posts and videos by anyone
    "linkedin.com": ("/in/", "/posts/", "/pulse/"),
    "youtube.com": ("/watch", "/shorts/", "/@", "/channel/", "/c/"),
}
# A URL carried in a query or fragment value: the page redirects there.
_CARRIED_URL = re.compile(r"(?:https?:/{0,2}|www\.)[^\s&#]+", re.IGNORECASE)
_SEPARATORS = re.compile(r"[.-]")
_LATIN_FOR = {cyrillic: latin for latin, cyrillic in HOMOGLYPHS.items()}
_BY_DOMAIN: dict[str, Organization] = {d: org for org in ORGANIZATIONS for d in org.domains}


class LinkEvidence(DomainModel):
    url: str
    organization: str | None = None  # the organization whose true domain serves the link
    shared_content: bool = False  # a page on that domain that anyone can publish
    redirects_to: str | None = None  # a URL the link carries, to another organization
    official: bool = False  # on a true domain, the organization's own page, no redirect
    brand_imitated: str | None = None  # a brand in a host its organization does not own


class SenderEvidence(DomainModel):
    address: str
    organization: str | None = None  # the From domain is this organization's true domain
    # The pasted Authentication-Results claim spf, dkim and dmarc pass, dmarc for a domain
    # aligned with From, and no header disagrees. A claim, never proof (module docstring).
    authentication_claims_pass: bool = False


class ImitatingAddress(DomainModel):
    address: str
    brand_imitated: str


class Evidence(DomainModel):
    links: tuple[LinkEvidence, ...]
    no_links: bool
    every_link_official: bool  # at least one link, and every one official
    link_organizations: tuple[str, ...]  # the organizations serving official links
    sender: SenderEvidence | None = None  # the From address, when there is exactly one
    # From and Reply-To addresses on a domain that carries a brand it does not belong to.
    imitating_addresses: tuple[ImitatingAddress, ...] = ()


def _name(org: Organization | None) -> str | None:
    return org.name if org else None


def organization_of(host: str | None) -> Organization | None:
    """The organization whose true domains include the host's registrable domain."""
    registrable = registrable_domain(host) if host else None
    return _BY_DOMAIN.get(registrable) if registrable else None


def brand_imitated(host: str | None, unicode_host: str | None = None) -> Organization | None:
    """An organization whose brand is a word of the host, on a domain it does not own.

    Words are the host's labels split at dots and hyphens, with Cyrillic lookalike
    letters read as the Latin ones they imitate, so paypal-secure.com written with a
    Cyrillic "a" is still PayPal's brand.
    """
    if not host or organization_of(host) is not None:
        return None
    words: set[str] = set()
    for name in filter(None, (host, unicode_host)):
        skeleton = "".join(_LATIN_FOR.get(ch, ch) for ch in name.lower())
        words |= set(_SEPARATORS.split(skeleton))
    return next((org for org in ORGANIZATIONS if org.brand_token in words), None)


def _is_shared(report: UrlReport) -> bool:
    host = (report.host or "").removeprefix("www.")
    path = report.path_and_query.lower() or "/"
    for listed, prefixes in SHARED_CONTENT.items():
        if listed in (host, report.registrable_domain):
            return not prefixes or path.startswith(prefixes)
    return False


def carried_url(report: UrlReport) -> str | None:
    """A URL carried in the query or fragment (a redirect), percent escapes decoded."""
    before, _, fragment = report.path_and_query.partition("#")
    query = before.partition("?")[2]
    values = [v for _, v in parse_qsl(query, keep_blank_values=True)] + [unquote(fragment)]
    for value in values:
        carried = _CARRIED_URL.search(unquote(value))
        if carried:
            return carried.group(0)
    return None


def link_evidence(report: UrlReport) -> LinkEvidence:
    if not report.valid or report.ambiguities or report.is_ip_literal:
        return LinkEvidence(url=report.url)
    imitated = brand_imitated(report.host, report.unicode_host)
    org = organization_of(report.host)
    if org is None:
        return LinkEvidence(url=report.url, brand_imitated=_name(imitated))
    shared, redirect = _is_shared(report), carried_url(report)
    if redirect is not None and organization_of(parse_url(redirect).host) is org:
        redirect = None  # a return address on the same company's domains
    return LinkEvidence(
        url=report.url,
        organization=org.name,
        shared_content=shared,
        redirects_to=redirect,
        official=not shared and redirect is None,
    )


def _authentication_claims_pass(headers: HeaderReport) -> bool:
    passed = headers.spf == headers.dkim == headers.dmarc == "pass"
    aligned = headers.dmarc_domain is not None and not headers.misaligned_dmarc_domains
    single = not headers.multiple_from and not headers.results_disagree
    return passed and aligned and single


def sender_evidence(headers: HeaderReport) -> SenderEvidence | None:
    """The sender's facts. With more than one From there is no one sender to speak for."""
    if len(headers.from_addresses) != 1 or headers.multiple_from:
        return None
    [address] = headers.from_addresses
    return SenderEvidence(
        address=address,
        organization=_name(organization_of(address.rpartition("@")[2])),
        authentication_claims_pass=_authentication_claims_pass(headers),
    )


def _imitating(headers: HeaderReport) -> tuple[ImitatingAddress, ...]:
    addresses = [*headers.from_addresses, headers.reply_to_address]
    found = []
    for address in dict.fromkeys(a for a in addresses if a):
        brand = brand_imitated(address.rpartition("@")[2])
        if brand is not None:
            found.append(ImitatingAddress(address=address, brand_imitated=brand.name))
    return tuple(found)


def _only_a_label(url: str, anchors: tuple[LinkReport, ...]) -> bool:
    """The URL is text shown on a link that goes somewhere else, not a link itself."""
    return any(url in a.text for a in anchors) and all(url != a.href for a in anchors)


def collect_evidence(
    urls: tuple[UrlReport, ...], anchors: tuple[LinkReport, ...], headers: HeaderReport
) -> Evidence:
    """The positive facts for a message whose URLs, links and headers `checks` parsed."""
    links = tuple(link_evidence(u) for u in urls if not _only_a_label(u.url, anchors))
    return Evidence(
        links=links,
        no_links=not links,
        every_link_official=bool(links) and all(link.official for link in links),
        link_organizations=tuple(
            dict.fromkeys(
                link.organization for link in links if link.official and link.organization
            )
        ),
        sender=sender_evidence(headers),
        imitating_addresses=_imitating(headers),
    )
