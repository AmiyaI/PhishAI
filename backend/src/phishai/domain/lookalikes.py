"""The attacker's domain in a phishing scenario, built here and never by the model.

A model asked to invent a lookalike tends to write a one character typo of the true domain
(paypa1.com) or the brand under another ending (paypal.net). Companies register exactly
those defensively, so the "attacker" would be using the company's own domain, and no list
of official domains is complete enough to catch every case (Dropbox alone mails from
dropboxmail.com). So the plan carries the exact sender domain and link host, built from
drawn words (and for some techniques the company's brand token) by templates that always
add a hyphen and a word:

- combo: paypal-secure-login.com
- subdomain: paypal.com.account-notice-verify42.net, a host under a domain the attacker
  registered
- homoglyph: a combo domain with one Latin letter swapped for a Cyrillic one that looks the
  same, so the browser shows an xn-- name
- path: account-notice-verify42.net, with the brand only in the path
- generic: account-notice-verify42.net, with the brand nowhere in the address
- hosted: secure-login.pageloom-sites.app, a site on a (fictional) free website-hosting
  service anyone can publish on
- IP address: a documentation address (RFC 5737) for links

A constructed domain should not be a real third party's. Every registrable domain the
constructor can produce comes from a finite set, small enough to look up in full: a pool of
BRAND_FREE_POOL_SIZE brand-free names (three distinct lure words and a two or three digit
number, the shape of real throwaway phishing domains, never a short dictionary pair such as
login-help.com, which is very often registered), for each company COMBO_POOL_SIZE combo and
up to HOMOGLYPH_POOL_SIZE homoglyph names, and the six hosting services. Each pool is drawn
once from a fixed seed (`attacker_registrables` lists them all) and only under endings
whose registry answers RDAP, so every name can be checked against registration data.
scripts/check_attacker_domains.py looks every one of them up, with the demo pool's hosts,
before each release, and any registered one goes into data/registered_attacker_domains.txt,
which construction and check_attacker_host refuse. That is a check at one moment, not a
guarantee: anyone can register a name afterwards (docs/architecture.md, residual risk).

The techniques are drawn with weights that follow the research rather than the textbook:
only about one phishing domain in eleven contains the brand it imitates (Interisle,
Phishing Landscape 2025: 8.9 percent), subdomain providers such as free hosts and site
builders carry about one attack in eight (13 percent), and most attacker domains are
unrelated or generic-looking. The brand-carrying templates get about a fifth of the draws,
above the measured rate so the lookalike lesson stays in the mix without dominating it.
Mail in the brand-free techniques comes from a brand-free domain too.

Validation then requires every host in the scenario to be exactly one of the planned ones
(phishai.domain.generation), so a generated phishing scenario cannot name a domain that
belongs to the company it imitates. The curated demo pool's lookalikes are written by hand
and held to the same structural rule (check_attacker_host).

The message analyzer reads hosts with the same rules, so generator and analyzer agree on
what a lookalike is. `organization_of` is the one lookup from a host to the organization
whose true domain serves it, and `imitation` the one brand matcher: it names the brand an
unowned host imitates and the structure it uses (`Imitation`). Only these structures
count as imitation: the brand joined to added words with a hyphen (the combo template),
the brand, or one of the company's true domains, in front of an unrelated registrable
domain (the subdomain template), the brand spelled with lookalike letters of another
script (homoglyph) or with digits for letters (paypa1). The brand alone under another public suffix
(amazon.co.uk, google.de, box.net) is a different case: companies run hundreds of
regional and defensive domains no list can hold, so it is reported as possibly the
company's regional site, not verified, and never as a lookalike.
"""

import ipaddress
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache, lru_cache
from importlib.resources import files
from random import Random
from types import MappingProxyType

from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.models import ScenarioType
from phishai.domain.organizations import ORGANIZATIONS, Organization


class Technique(StrEnum):
    COMBO = "combo"
    SUBDOMAIN = "subdomain"
    PATH = "path"
    IP_ADDRESS = "ip_address"
    HOMOGLYPH = "homoglyph"
    GENERIC = "generic"
    HOSTED = "hosted"

    @property
    def carries_brand(self) -> bool:
        """The attacker's host itself carries the company's brand: a lookalike domain."""
        return self in _BRAND_TECHNIQUES


_T = Technique
_BRAND_TECHNIQUES = frozenset({_T.COMBO, _T.SUBDOMAIN, _T.HOMOGLYPH})
# Relative weights per channel (module docstring). A caller names a website out loud, so
# the techniques that only work on screen (an IP address, a lookalike letter) are not
# offered for calls.
_ON_SCREEN: Mapping[Technique, int] = MappingProxyType(
    {
        _T.COMBO: 10,
        _T.SUBDOMAIN: 8,
        _T.HOMOGLYPH: 2,
        _T.PATH: 10,
        _T.GENERIC: 52,
        _T.HOSTED: 15,
        _T.IP_ADDRESS: 3,
    }
)
TECHNIQUE_WEIGHTS: Mapping[ScenarioType, Mapping[Technique, int]] = MappingProxyType(
    {
        ScenarioType.EMAIL: _ON_SCREEN,
        ScenarioType.WEB: _ON_SCREEN,
        ScenarioType.VOICE: MappingProxyType(
            {_T.COMBO: 12, _T.SUBDOMAIN: 8, _T.PATH: 10, _T.GENERIC: 55, _T.HOSTED: 15}
        ),
    }
)
# When lookalike_domain is a learner's target, the brand templates weigh this much more:
# about two plans in five carry the brand instead of one in five, so the lesson the learner
# needs comes up more often while most attacker domains still look like real ones.
BRAND_TARGET_BOOST = 3
CHANNEL_TECHNIQUES: Mapping[ScenarioType, tuple[Technique, ...]] = MappingProxyType(
    {channel: tuple(weights) for channel, weights in TECHNIQUE_WEIGHTS.items()}
)

LURE_WORDS: tuple[str, ...] = (
    "secure", "verify", "account", "support", "billing", "login", "help", "alerts",
    "center", "review", "service", "update", "member", "rewards", "portal", "access",
    "notice", "protect", "claim", "safety", "refund", "online", "auth", "check", "desk",
    "team", "resolve", "confirm", "status", "pay",
)  # fmt: skip
# Endings an attacker domain is built under: common in phishing, and each registry answers
# RDAP (IANA's bootstrap file) for every name the check asks about, so it reads registration
# data rather than only DNS; it fails if one of them loses its RDAP service. Not used: .co,
# which has no RDAP; .top, whose RDAP refuses after a few lookups; and .info, .support and
# .live, whose registry's RDAP allows too few lookups a day for a full check.
ATTACKER_TLDS: tuple[str, ...] = (
    "com", "net", "online", "site", "help", "xyz", "app",
)  # fmt: skip
# A brand-free attacker domain: this many distinct lure words, the last followed by a
# number of NUMBER_DIGITS digits (account-notice-verify42.com).
BRAND_FREE_WORDS = 3
NUMBER_DIGITS = (2, 3)
_NUMBERS = tuple(str(n) for n in range(10, 1000))
# The finite sets construction draws from (module docstring). About nine plans in ten use a
# brand-free domain, so its pool is large enough that repeats stay uncommon, and small
# enough that a full check stays within the registries' daily RDAP quotas; the
# brand-carrying names are a fifth of plans spread over 52 companies, so a dozen each is
# plenty. Changing a size, the seed, the words or the endings changes the names: run the
# check again (tests/unit/test_lookalikes.py pins a fingerprint of the set to catch that).
BRAND_FREE_POOL_SIZE = 2000
COMBO_POOL_SIZE = 12
HOMOGLYPH_POOL_SIZE = 6
_POOL_SEED = "phishai-attacker-domains-1"
# Fictional free website-hosting services: a registrable domain the attacker publishes a
# site under, so the address is the hosting service's, not the company's. Coined names, not
# dictionary pairs, and unregistered when last checked (scripts/check_attacker_domains.py).
HOSTING_PLATFORMS: tuple[str, ...] = (
    "pageloom-sites.app", "webquarry-host.net", "siteorchard-free.com",
    "formnest-share.app", "buildwisp-pages.site", "hostmeadow-web.online",
)  # fmt: skip
# How many draws construction makes before giving up on avoiding a registered domain.
_DRAW_ATTEMPTS = 20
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
_BY_DOMAIN: dict[str, Organization] = {d: org for org in ORGANIZATIONS for d in org.domains}
# The domains of the hosts companies keep a purpose on (Organization.services): never an
# attacker's either, though they are not listed as the company's own (icloud.com mailboxes
# are anyone's, so a sender there proves nothing; www.icloud.com is still Apple's).
_SERVICE_DOMAINS = frozenset(
    d for org in ORGANIZATIONS for s in org.services if (d := registrable_domain(s.host))
)
_LATIN_FOR = {cyrillic: latin for latin, cyrillic in HOMOGLYPHS.items()}
# Digits written for the letters they resemble (paypa1, g00gle, 4mazon).
_DIGIT_FOR: dict[str, frozenset[str]] = {
    "0": frozenset("o"),
    "1": frozenset("li"),
    "3": frozenset("e"),
    "4": frozenset("a"),
    "5": frozenset("s"),
    "7": frozenset("t"),
    "8": frozenset("b"),
}


@cache
def registered_domains() -> frozenset[str]:
    """Registrable domains the DNS check found registered: never used as an attacker's."""
    text = files("phishai.data").joinpath("registered_attacker_domains.txt").read_text()
    lines = (line.split("#", 1)[0].strip().lower() for line in text.splitlines())
    return frozenset(line for line in lines if line)


class Imitation(StrEnum):
    """How a host that no organization owns carries an organization's brand."""

    COMBO = "combo"  # paypal-secure-login.com
    SUBDOMAIN = "subdomain"  # paypal.com.secure-login.net, paypal.login.example
    HOMOGLYPH = "homoglyph"  # paypal-help.com with a Cyrillic letter for a Latin one
    DIGITS = "digits"  # paypa1.com
    OTHER_SUFFIX = "other_suffix"  # amazon.co.uk: possibly regional, not a lookalike

    @property
    def is_lookalike(self) -> bool:
        return self is not Imitation.OTHER_SUFFIX


@lru_cache(maxsize=8192)
def organization_of(host: str | None) -> Organization | None:
    """The organization whose true domains include the host's registrable domain."""
    registrable = registrable_domain(host) if host else None
    return _BY_DOMAIN.get(registrable) if registrable else None


def _skeleton(text: str) -> str:
    return "".join(_LATIN_FOR.get(ch, ch) for ch in text.lower())


def _digits_for(word: str, brand: str) -> bool:
    """The word is the brand with at least one letter written as a digit."""
    if len(word) != len(brand) or word == brand:
        return False
    return all(w == b or b in _DIGIT_FOR.get(w, ()) for w, b in zip(word, brand, strict=True))


def _structure(
    org: Organization, labels: list[str], skeletons: list[str], own: int
) -> Imitation | None:
    """How these host labels carry the brand. `own` is how many labels, from the right,
    make up the registrable domain; the leftmost of those is the registered name."""
    brand = org.brand_token
    name, skeleton = labels[-own], skeletons[-own]
    words, skeleton_words = name.split("-"), skeleton.split("-")
    if skeleton != name and (skeleton == brand or brand in skeleton_words):
        return Imitation.HOMOGLYPH
    if "-" in name and brand in words:
        return Imitation.COMBO
    if any(_digits_for(word, brand) for word in words):
        return Imitation.DIGITS
    in_front = [w for label in skeletons[:-own] for w in label.split("-")]
    front = "." + ".".join(skeletons[:-own]) + "."
    if brand in in_front or any(f".{domain}." in front for domain in org.domains):
        return Imitation.SUBDOMAIN
    if name == brand:
        return Imitation.OTHER_SUFFIX
    return None


@lru_cache(maxsize=8192)
def imitation(
    host: str | None, unicode_host: str | None = None
) -> tuple[Organization, Imitation] | None:
    """The organization whose brand an unowned host carries, and the structure it uses.

    Hosts are as `parse_url` reads them (ASCII, lowercase); the Unicode form, when given,
    is read with Cyrillic lookalike letters taken as the Latin ones they imitate. A host
    an organization truly uses, an IP address or a host without a registrable domain
    imitates nothing. When several brands match, the strongest structure wins.
    """
    registrable = registrable_domain(host) if host else None
    if host is None or registrable is None or organization_of(host) is not None:
        return None
    labels = host.split(".")
    shown = (unicode_host or host).lower().split(".")
    skeletons = [_skeleton(label) for label in shown] if len(shown) == len(labels) else labels
    own = len(registrable.split("."))
    found = [
        (org, structure)
        for org in ORGANIZATIONS
        if (structure := _structure(org, labels, skeletons, own)) is not None
    ]
    order = list(Imitation)
    return min(found, key=lambda match: order.index(match[1])) if found else None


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
    registrable domain that no organization truly uses, whose name joins words with a
    hyphen (a bare name such as paypal.net or gmail.com is exactly what a company or a mail
    provider owns) and that the DNS check has not found registered. Code built lookalikes
    (below) and the curated demo pool's hand written ones (phishai.domain.demo) are both
    held to this.
    """
    registrable = registrable_domain(host)
    if registrable is None:  # an IP address
        if not any(ipaddress.ip_address(host) in n for n in DOCUMENTATION_IPV4):
            raise ValueError(f"{host} is not a documentation address")
        return
    label = registrable.split(".")[0]
    if (
        organization_of(registrable) is not None
        or registrable in _SERVICE_DOMAINS
        or "-" not in label
    ):
        raise ValueError(f"{host} could belong to {org.name} or another real company")
    if registrable in registered_domains():
        raise ValueError(f"{registrable} is registered to someone (registered_attacker_domains)")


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


def technique_weights(channel: ScenarioType, *, favour_brand: bool = False) -> dict[Technique, int]:
    """The channel's technique weights; with favour_brand, the brand-carrying ones weigh
    BRAND_TARGET_BOOST times as much, for a learner who keeps missing lookalike domains."""
    boost = BRAND_TARGET_BOOST if favour_brand else 1
    return {t: w * (boost if t.carries_brand else 1) for t, w in TECHNIQUE_WEIGHTS[channel].items()}


def draw_technique(channel: ScenarioType, rng: Random, *, favour_brand: bool = False) -> Technique:
    weights = technique_weights(channel, favour_brand=favour_brand)
    return rng.choices(tuple(weights), weights=tuple(weights.values()))[0]


def _pool_rng(name: str) -> Random:
    # A string seed is hashed with SHA-512, so the pools are the same in every process.
    return Random(f"{_POOL_SEED}:{name}")  # noqa: S311 (a fixed, reproducible set)


def _distinct(make: Callable[[], str], size: int) -> tuple[str, ...]:
    names: dict[str, None] = {}
    while len(names) < size:
        names[make()] = None
    return tuple(names)


def _two_words(rng: Random) -> tuple[str, str]:
    # Two choices rather than rng.sample, which never ends with an RNG that always returns
    # the same number (as test doubles do).
    word = rng.choice(LURE_WORDS)
    return word, rng.choice([w for w in LURE_WORDS if w != word])


@cache
def brand_free_pool() -> tuple[str, ...]:
    """Every brand-free registrable domain construction can use (module docstring)."""
    rng = _pool_rng("brand-free")

    def make() -> str:
        words: list[str] = []
        for _ in range(BRAND_FREE_WORDS):
            words.append(rng.choice([w for w in LURE_WORDS if w not in words]))
        return f"{'-'.join(words)}{rng.choice(_NUMBERS)}.{rng.choice(ATTACKER_TLDS)}"

    return _distinct(make, BRAND_FREE_POOL_SIZE)


@cache
def combo_pool(org: Organization) -> tuple[str, ...]:
    """The brand joined to two lure words: every combo domain construction can use for it."""
    rng = _pool_rng(f"combo:{org.id}")

    def make() -> str:
        word, other = _two_words(rng)
        return f"{org.brand_token}-{word}-{other}.{rng.choice(ATTACKER_TLDS)}"

    return _distinct(make, COMBO_POOL_SIZE)


@cache
def homoglyph_pool(org: Organization) -> tuple[str, ...]:
    """Combo domains with one brand letter in Cyrillic, written in Unicode: every homoglyph
    domain construction can use for it. Empty when no brand letter has a lookalike."""
    rng = _pool_rng(f"homoglyph:{org.id}")
    token = org.brand_token
    if not any(ch in HOMOGLYPHS for ch in token):
        return ()

    def make() -> str:
        swapped = _homoglyph(token, rng)
        if swapped is None:  # pragma: no cover (the token has a letter to swap)
            raise AssertionError(token)
        word, other = _two_words(rng)
        return f"{swapped[0]}-{word}-{other}.{rng.choice(ATTACKER_TLDS)}"

    return _distinct(make, HOMOGLYPH_POOL_SIZE)


def attacker_registrables() -> dict[str, str]:
    """Every registrable domain construction can produce, as a browser resolves it (ASCII),
    with the set it comes from: what the release check looks up."""
    found = dict.fromkeys(brand_free_pool(), "brand-free")
    for org in ORGANIZATIONS:
        found.update(dict.fromkeys(combo_pool(org), "combo"))
        found.update(dict.fromkeys((_host(h) for h in homoglyph_pool(org)), "homoglyph"))
    found.update(dict.fromkeys(HOSTING_PLATFORMS, "hosting service"))
    return found


@cache
def drawable_registrables(org: Organization) -> frozenset[str]:
    """Every registrable domain draw_lookalike can give an attacker of this company, as a
    browser resolves it (ASCII): what a stored scenario's attacker hosts are checked
    against when it is judged again (phishai.domain.generation.check_stored_scenario)."""
    return frozenset(
        (
            *brand_free_pool(),
            *combo_pool(org),
            *(_host(h) for h in homoglyph_pool(org)),
            *HOSTING_PLATFORMS,
        )
    )


def brand_free_domain(rng: Random) -> str:
    """A registrable domain with no brand in it, from the brand-free pool, such as
    account-notice-verify42.com (module docstring)."""
    return rng.choice(brand_free_pool())


def _registrables(lookalike: Lookalike) -> set[str]:
    return {r for h in lookalike.hosts if (r := registrable_domain(h)) is not None}


def draw_lookalike(
    org: Organization,
    channel: ScenarioType,
    rng: Random,
    *,
    technique: Technique | None = None,
    favour_brand: bool = False,
) -> Lookalike:
    """Build the attacker's sender domain and link host for a phishing plan, with the given
    technique or one drawn by the channel's weights (favour_brand: technique_weights).
    Draws again (a bounded number of times) when a domain is on the registered list."""
    for _ in range(_DRAW_ATTEMPTS):
        drawn = technique or draw_technique(channel, rng, favour_brand=favour_brand)
        lookalike = _construct(org, channel, rng, drawn)
        if not _registrables(lookalike) & registered_domains():
            return _check(org, lookalike)
    raise ValueError(f"no unregistered attacker domain for {org.name} in {_DRAW_ATTEMPTS} draws")


def _construct(  # noqa: PLR0911 (one return per template)
    org: Organization, channel: ScenarioType, rng: Random, technique: Technique
) -> Lookalike:
    word, other = _two_words(rng)
    token = org.brand_token
    combo = rng.choice(combo_pool(org))
    unrelated = brand_free_domain(rng)
    spoofed = homoglyph_pool(org)
    if technique is _T.HOMOGLYPH and not spoofed:
        technique = _T.COMBO
    if technique not in TECHNIQUE_WEIGHTS[channel]:
        raise ValueError(f"{technique} is not used for {channel}")
    match technique:
        case _T.SUBDOMAIN:
            host = f"{org.primary_domain}.{unrelated}"
            return Lookalike(
                technique,
                host,
                host,
                f"{host}: {org.primary_domain} written as the start of a host on "
                f"{unrelated}, a domain the attacker registered",
            )
        case _T.PATH:
            return Lookalike(
                technique,
                unrelated,
                unrelated,
                f"{unrelated}, a domain unrelated to {org.name}, with {org.name} only in "
                f"the path, such as https://{unrelated}/{token}/signin",
            )
        case _T.GENERIC:
            return Lookalike(
                technique,
                unrelated,
                unrelated,
                f"{unrelated}, a generic-looking domain unrelated to {org.name} that does "
                "not contain its name anywhere",
            )
        case _T.HOSTED:
            platform = rng.choice(HOSTING_PLATFORMS)
            host = f"{word}-{other}.{platform}"
            return Lookalike(
                technique,
                unrelated,
                host,
                f"{host} for every link: a site published on {platform}, a free "
                f"website-hosting service anyone can use, unrelated to {org.name}; and "
                f"{unrelated}, a domain unrelated to {org.name}, for mail",
            )
        case _T.IP_ADDRESS:
            address = _documentation_address(rng)
            return Lookalike(
                technique,
                unrelated,
                address,
                f"the bare IP address {address} for every link instead of a domain, and "
                f"{unrelated}, a domain unrelated to {org.name}, for mail",
            )
        case _T.HOMOGLYPH:
            host = rng.choice(spoofed)
            return Lookalike(
                technique,
                host,
                host,
                f"{host}: {_skeleton(host)} with one Latin letter replaced by a Cyrillic "
                f"letter that looks the same (a browser shows it as {_host(host)})",
            )
        case _:
            return Lookalike(_T.COMBO, combo, combo, f"{combo}: the brand joined to added words")
