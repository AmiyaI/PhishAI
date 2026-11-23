"""The attacker's domain in a phishing scenario, built here and never by the model.

A model asked to invent a lookalike tends to write a one character typo of the true domain
(paypa1.com) or the brand under another ending (paypal.net). Companies register exactly
those defensively, so the "attacker" would be using the company's own domain, and no list
of official domains is complete enough to catch every case (Dropbox alone mails from
dropboxmail.com). So the plan carries the exact sender domain and link host, built from the
company's brand token and drawn words by templates that always add a hyphen and a word:

- combo: paypal-secure-login.com
- subdomain: paypal.com.secure-login.net, a host under a domain the attacker registered
- path: secure-login.net, with the brand only in the path
- IP address: a documentation address (RFC 5737) for links, mail from a combo domain
- homoglyph: a combo domain with one Latin letter swapped for a Cyrillic one that looks the
  same, so the browser shows an xn-- name

Validation then requires every host in the scenario to be exactly one of the planned ones
(phishai.domain.generation), so a generated phishing scenario cannot name a domain that
belongs to the company it imitates. The curated demo pool's lookalikes are written by hand
and held to the same structural rule (check_attacker_host).
"""

import ipaddress
from dataclasses import dataclass
from enum import StrEnum
from random import Random

from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.models import ScenarioType
from phishai.domain.organizations import ORGANIZATIONS, Organization


class Technique(StrEnum):
    COMBO = "combo"
    SUBDOMAIN = "subdomain"
    PATH = "path"
    IP_ADDRESS = "ip_address"
    HOMOGLYPH = "homoglyph"


_T = Technique
# A caller names a website out loud, so the techniques that only work on screen (an IP
# address, a lookalike letter) are not offered for calls.
CHANNEL_TECHNIQUES: dict[ScenarioType, tuple[Technique, ...]] = {
    ScenarioType.EMAIL: tuple(Technique),
    ScenarioType.WEB: tuple(Technique),
    ScenarioType.VOICE: (_T.COMBO, _T.SUBDOMAIN, _T.PATH),
}

LURE_WORDS: tuple[str, ...] = (
    "secure", "verify", "account", "support", "billing", "login", "help", "alerts",
    "center", "review", "service", "update", "member", "rewards", "portal", "access",
    "notice", "protect", "claim", "safety", "refund", "online", "auth", "check", "desk",
    "team", "resolve", "confirm", "status", "pay",
)  # fmt: skip
ATTACKER_TLDS: tuple[str, ...] = (
    "com", "net", "info", "co", "online", "support", "help", "xyz", "top", "site", "live",
    "app",
)  # fmt: skip
# Cyrillic letters that render like these Latin ones in most fonts.
HOMOGLYPHS: dict[str, str] = {
    latin: chr(cyrillic)
    for latin, cyrillic in (
        ("a", 0x0430),
        ("c", 0x0441),
        ("e", 0x0435),
        ("i", 0x0456),
        ("j", 0x0458),
        ("o", 0x043E),
        ("p", 0x0440),
        ("s", 0x0455),
        ("x", 0x0445),
        ("y", 0x0443),
    )
}
# RFC 5737 documentation networks, which route nowhere.
DOCUMENTATION_IPV4 = tuple(
    ipaddress.IPv4Network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
)
_TRUE_DOMAINS = frozenset(d for org in ORGANIZATIONS for d in org.domains)


@dataclass(frozen=True, slots=True)
class Lookalike:
    """The attacker's hosts, exactly as the scenario must write them."""

    technique: Technique
    sender_domain: str  # the domain of every email address in the scenario
    link_host: str  # the host of every link, address bar and website named
    description: str  # how it imitates the company, for the prompt

    @property
    def hosts(self) -> frozenset[str]:
        """The planned hosts as a browser resolves them (ASCII, lowercase)."""
        return frozenset(_host(h) for h in (self.sender_domain, self.link_host))


def _host(name: str) -> str:
    host = parse_url(name).host
    if host is None:
        raise ValueError(f"planned host {name!r} is not a valid host")
    return host


def check_attacker_host(org: Organization, host: str) -> None:
    """Refuse an attacker host that could be the company's own domain, or anyone's.

    The host (as a browser resolves it) must be a documentation IP address, or sit on a
    registrable domain that no organization truly uses and whose name joins words with a
    hyphen: a bare name (paypal.net, gmail.com) is exactly what a company or a mail
    provider owns. Code built lookalikes (below) and the curated demo pool's hand written
    ones (phishai.domain.demo) are both held to this.
    """
    registrable = registrable_domain(host)
    if registrable is None:  # an IP address
        if not any(ipaddress.ip_address(host) in n for n in DOCUMENTATION_IPV4):
            raise ValueError(f"{host} is not a documentation address")
        return
    label = registrable.split(".")[0]
    if registrable in _TRUE_DOMAINS or "-" not in label:
        raise ValueError(f"{host} could belong to {org.name} or another real company")


def _check(org: Organization, lookalike: Lookalike) -> Lookalike:
    """Refuse a construction that could be the company's own domain."""
    for host in lookalike.hosts:
        check_attacker_host(org, host)
    return lookalike


def _homoglyph(token: str, rng: Random) -> tuple[str, str] | None:
    """The token with one letter swapped for its Cyrillic lookalike, and that letter."""
    positions = [i for i, ch in enumerate(token) if ch in HOMOGLYPHS]
    if not positions:
        return None
    at = rng.choice(positions)
    return token[:at] + HOMOGLYPHS[token[at]] + token[at + 1 :], token[at]


def _documentation_address(rng: Random) -> str:
    network = rng.choice(DOCUMENTATION_IPV4)
    return str(network[rng.randint(1, 254)])


def draw_lookalike(org: Organization, channel: ScenarioType, rng: Random) -> Lookalike:
    """Build the attacker's sender domain and link host for a phishing plan."""
    technique = rng.choice(CHANNEL_TECHNIQUES[channel])
    # Two choices rather than rng.sample, which never ends with an RNG that always returns
    # the same number (as test doubles do).
    word = rng.choice(LURE_WORDS)
    other = rng.choice([w for w in LURE_WORDS if w != word])
    tld = rng.choice(ATTACKER_TLDS)
    token = org.brand_token
    combo = f"{token}-{word}-{other}.{tld}"
    unrelated = f"{word}-{other}.{tld}"
    swapped = _homoglyph(token, rng) if technique is _T.HOMOGLYPH else None
    if technique is _T.HOMOGLYPH and swapped is None:
        technique = _T.COMBO
    match technique:
        case _T.SUBDOMAIN:
            host = f"{org.primary_domain}.{unrelated}"
            lookalike = Lookalike(
                technique,
                host,
                host,
                f"{host}: {org.primary_domain} written as the start of a host on "
                f"{unrelated}, a domain the attacker registered",
            )
        case _T.PATH:
            lookalike = Lookalike(
                technique,
                unrelated,
                unrelated,
                f"{unrelated}, a domain unrelated to {org.name}, with {org.name} only in "
                f"the path, such as https://{unrelated}/{token}/signin",
            )
        case _T.IP_ADDRESS:
            address = _documentation_address(rng)
            lookalike = Lookalike(
                technique,
                combo,
                address,
                f"the bare IP address {address} for every link instead of a domain, and "
                f"{combo} for mail",
            )
        case _T.HOMOGLYPH if swapped is not None:
            spoofed, letter = swapped
            host = f"{spoofed}-{word}-{other}.{tld}"
            lookalike = Lookalike(
                technique,
                host,
                host,
                f"{host}: {token}-{word}-{other}.{tld} with the Latin '{letter}' replaced by "
                f"a Cyrillic letter that looks the same (a browser shows it as {_host(host)})",
            )
        case _:
            lookalike = Lookalike(
                _T.COMBO, combo, combo, f"{combo}: the brand joined to added words"
            )
    return _check(org, lookalike)
