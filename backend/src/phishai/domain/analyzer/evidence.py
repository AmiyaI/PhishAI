"""Plain facts about each link and the sender, and the one summary that can speak for a message.

The findings in `checks` are warning signs and set a floor under the verdict. Left with
only those, the model has to recognise a genuine message by impression, and in practice it
rated real one-time codes and receipts "suspicious". So code also states facts, from the
same parsers and the same list of companies the generator is held to
(`phishai.domain.organizations`, looked up through `lookalikes.organization_of`):

- for every URL found by any path (raw text, decoded HTML anchor targets and labels,
  Markdown targets and labels, URLs carried in another URL's query): whose domain it is on.
  For a company whose domains host what its users publish (`hosts_user_content`: files,
  forms, repositories, profiles, listings, payment links, meeting links, tenants), the fact
  is only "on <company>'s domain, which also hosts content from its users", because the
  page may be anyone's; for the rest it is "on <company>'s domain". No route list decides
  which pages are the company's own: such a list can never be complete, so the attribute
  is per company, and "when in doubt, it hosts user content".
- the brand of a company in a host it does not own, with the structure used
  (`lookalikes.imitation`). A structure the generator uses (brand joined to words, brand in
  front of an unrelated domain, lookalike letters, digits for letters) is a lookalike and
  `checks` reports it as a medium finding. The bare brand under another public suffix
  (amazon.co.uk) is only "possibly a regional site of <company>, not verified": companies
  own too many regional domains to list, so it is never a finding.
- a URL inside another URL's query proves nothing by itself (a search for a URL, a return
  address after sign in). It is reported as "contains another URL in its query" with that
  URL's own facts and findings; `checks` says at what severity.
- a host written with characters outside ASCII is never said to be on anyone's domain, even
  when a browser maps it to a company's (urls says why); nor is one that is ambiguous.
- links that are not web pages (`OtherLink`): a mailto: address with the facts of its
  domain, a phone number (tel:, sms:), code or inline content (javascript:, data:), or an
  application's scheme.
- the one positive summary, `every_link_on_company_domain`: true only when every web URL
  from every path, every URL carried inside one, and every other link is on the domain of a
  company that does not host its users' content (a mailto: address on such a domain is; a
  phone number, code or an application link is on no domain). It is a statement about all
  links, so a message without any is vacuously true (`no_links` says so): that way text
  added to a message can only make it false, never true (checks: monotonicity). Nothing is
  left unread, so no cap can make it true either.
- the sender: the company whose domain the single From address uses, with the same wording.

None of this lowers a verdict in code: there is no ceiling symmetrical to the floor, and
the instructions say what each fact does not establish. Every fact here is about text the
sender wrote: a From address on a true domain is what spoofing writes; the links in pasted
text are not always the links in the message (copying a rendered email keeps a label and
drops the href); a real company's service can deliver an attacker's words (a real PayPal
invoice whose seller note is a fake renewal with a phone number to call); and gift card,
callback and MFA fatigue messages have no link at all.

Authentication-Results are not positive evidence either. They are attacker writable text
(an upstream sender can prepend any, and a pasted body starts wherever the sender wanted),
and a passing, aligned claim was among the facts that kept the real-service PayPal invoice
scam at "suspicious". The evaluation without it showed it was not needed to avoid false
alarms: 11 of 12 genuine tuning samples and 8 of 9 genuine held out samples were rated
likely_legitimate, and neither remaining false alarm involved authentication (a password
reset read as a credential request, a click tracking link). So a pass is never summarised
for the model; only failures, misalignment and unreadable results are, as findings
(`checks`).
"""

from functools import lru_cache

from phishai.domain.analysis import AnalysisIndicator
from phishai.domain.analyzer.links import LinkKind
from phishai.domain.analyzer.urls import UrlReport
from phishai.domain.lookalikes import Imitation, imitation, organization_of
from phishai.domain.models import DomainModel
from phishai.domain.organizations import Organization

_IMITATION_FACT = {
    Imitation.COMBO: "{name}'s brand joined to other words, on a domain {name} does not use",
    Imitation.SUBDOMAIN: "{name}'s brand in front of a domain {name} does not use",
    Imitation.HOMOGLYPH: "{name}'s brand spelled with letters of another script",
    Imitation.DIGITS: "{name}'s brand with digits written for letters",
    Imitation.OTHER_SUFFIX: "possibly a regional site of {name}, not verified",
}


class EmbeddedUrl(DomainModel):
    """A URL carried in another URL's query or fragment, with its own check results."""

    url: str
    organization: str | None = None
    hosts_user_content: bool = False
    fact: str
    findings: tuple[AnalysisIndicator, ...] = ()  # at their own severity


class LinkFact(DomainModel):
    url: str
    sources: tuple[str, ...]  # text, link target, link label
    organization: str | None = None  # the company whose domain serves it
    hosts_user_content: bool = False  # that company's domains also host its users' pages
    imitated: str | None = None  # a company whose brand the host carries, not its own
    imitation: Imitation | None = None
    fact: str
    redirect_endpoint: bool = False  # a known endpoint that sends the browser on
    embedded: tuple[EmbeddedUrl, ...] = ()  # contains another URL in its query


class OtherLink(DomainModel):
    """A link that is not a web page."""

    kind: LinkKind
    target: str  # as written
    sources: tuple[str, ...]
    fact: str
    # For mailto:, each address with the company whose domain it uses.
    addresses: tuple[str, ...] = ()
    organizations: tuple[str | None, ...] = ()
    on_company_domain: bool = False  # every address on a company domain without user content


class SenderFact(DomainModel):
    address: str
    organization: str | None = None
    hosts_user_content: bool = False
    fact: str


class ImitatingAddress(DomainModel):
    address: str
    brand_imitated: str
    imitation: Imitation


class Evidence(DomainModel):
    links: tuple[LinkFact, ...]
    other_links: tuple[OtherLink, ...] = ()
    no_links: bool
    every_link_on_company_domain: bool  # see the module docstring for when
    companies: tuple[str, ...]  # the companies whose domains serve the links
    sender: SenderFact | None = None  # the From address, when there is exactly one
    # From, Reply-To, Sender and Return-Path addresses with a lookalike of a brand.
    imitating_addresses: tuple[ImitatingAddress, ...] = ()


_NOT_ASCII = (
    "written with characters outside ASCII, so a reader cannot tell it from another host; "
    "the checks attribute it to no company"
)


@lru_cache(maxsize=8192)
def domain_fact(
    host: str | None, unicode_host: str | None, attributable: bool = True
) -> tuple[Organization | None, tuple[Organization, Imitation] | None, str]:
    """(owner, imitation, plain fact) for a host as the shared parser read it. A host that
    is not `attributable` (urls.UrlReport.attributable) is never given an owner."""
    if host is None:
        return None, None, "not a readable address"
    owner = organization_of(host)
    if not attributable:
        imitated = imitation(host, unicode_host) if owner is None else None
        return None, imitated, _NOT_ASCII
    if owner is not None:
        suffix = ", which also hosts content from its users" if owner.hosts_user_content else ""
        return owner, None, f"on {owner.name}'s domain{suffix}"
    imitated = imitation(host, unicode_host)
    if imitated is not None:
        org, structure = imitated
        return None, imitated, _IMITATION_FACT[structure].format(name=org.name)
    return None, None, "on a domain the checks have no facts about"


def url_fact(
    report: UrlReport,
) -> tuple[Organization | None, tuple[Organization, Imitation] | None, str]:
    if not report.valid:
        return None, None, "not a readable address"
    if report.is_ip_literal:
        return None, None, "an IP address instead of a domain"
    if report.ambiguities:
        return None, None, "written so that a person and a browser read different hosts"
    return domain_fact(report.host, report.unicode_host, report.attributable)


def link_fact(
    report: UrlReport,
    sources: tuple[str, ...],
    embedded: tuple[EmbeddedUrl, ...] = (),
    *,
    redirect_endpoint: bool = False,
) -> LinkFact:
    owner, imitated, fact = url_fact(report)
    return LinkFact(
        url=report.url,
        sources=sources,
        organization=owner.name if owner else None,
        hosts_user_content=owner.hosts_user_content if owner else False,
        imitated=imitated[0].name if imitated else None,
        imitation=imitated[1] if imitated else None,
        fact=fact,
        redirect_endpoint=redirect_endpoint,
        embedded=embedded,
    )


def embedded_url(report: UrlReport, findings: tuple[AnalysisIndicator, ...]) -> EmbeddedUrl:
    owner, _, fact = url_fact(report)
    return EmbeddedUrl(
        url=report.url,
        organization=owner.name if owner else None,
        hosts_user_content=owner.hosts_user_content if owner else False,
        fact=fact,
        findings=findings,
    )


def _on_company_domain(organization: str | None, hosts_user_content: bool) -> bool:
    return organization is not None and not hosts_user_content


def summarize(
    links: tuple[LinkFact, ...],
    *,
    other_links: tuple[OtherLink, ...] = (),
    sender: SenderFact | None,
    imitating: tuple[ImitatingAddress, ...],
) -> Evidence:
    """The facts and the summary. Every web URL of every path must be in `links`, with
    every URL carried inside it in `embedded`, and every other link in `other_links`."""
    every = all(
        _on_company_domain(link.organization, link.hosts_user_content)
        and all(_on_company_domain(e.organization, e.hosts_user_content) for e in link.embedded)
        for link in links
    ) and all(other.on_company_domain for other in other_links)
    return Evidence(
        links=links,
        other_links=other_links,
        no_links=not links and not other_links,
        every_link_on_company_domain=every,
        companies=tuple(dict.fromkeys(link.organization for link in links if link.organization)),
        sender=sender,
        imitating_addresses=imitating,
    )
