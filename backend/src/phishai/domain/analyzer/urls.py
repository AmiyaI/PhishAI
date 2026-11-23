"""Pure URL inspection. Nothing here performs DNS lookups or network requests."""

import ipaddress
import re
import unicodedata
from functools import cache
from urllib.parse import urlsplit

from publicsuffixlist import PublicSuffixList

from phishai.domain.models import DomainModel

MAX_URL_LENGTH = 2048
MAX_URLS = 50
EXCESSIVE_SUBDOMAIN_DEPTH = 3

# TLDs over-represented in phishing according to public abuse reports
# (Spamhaus "most abused TLDs", Interisle phishing landscape studies).
SUSPICIOUS_TLDS = frozenset(
    {
        "bid",
        "buzz",
        "cam",
        "cf",
        "click",
        "country",
        "cyou",
        "date",
        "ga",
        "gq",
        "icu",
        "loan",
        "lol",
        "men",
        "ml",
        "monster",
        "mov",
        "quest",
        "rest",
        "review",
        "sbs",
        "support",
        "tk",
        "top",
        "work",
        "xyz",
        "zip",
    }
)
# Suffixes that make a subdomain label read like a complete domain ("brand.com.evil.test").
_LEGACY_TLDS = frozenset({"com", "net", "org", "edu", "gov", "mil", "int", "info", "biz"})
RESERVED_TLDS = frozenset({"example", "test", "invalid", "localhost"})
_CCTLD_LENGTH = 2

_URL = re.compile(r"(?:\b(?:https?|ftp)://|\bwww\.)[^\s<>\"'`]+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}'\""
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_HOST = re.compile(r"^[\w.-]+$")
_NUMERIC_HOST = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}$", re.IGNORECASE)


@cache
def _psl() -> PublicSuffixList:
    return PublicSuffixList()


class UrlReport(DomainModel):
    url: str
    valid: bool
    error: str | None = None
    scheme: str | None = None
    host: str | None = None
    unicode_host: str | None = None
    registrable_domain: str | None = None
    tld: str | None = None
    port: int | None = None
    uses_https: bool = False
    userinfo_present: bool = False
    userinfo: str | None = None
    is_ip_literal: bool = False
    subdomain_depth: int = 0
    excessive_subdomains: bool = False
    embedded_domain: bool = False
    punycode: bool = False
    invalid_punycode: bool = False
    non_ascii: bool = False
    mixed_script: bool = False
    scripts: tuple[str, ...] = ()
    suspicious_tld: bool = False


def extract_urls(text: str) -> list[str]:
    """Distinct http(s), ftp and www. URLs in order of appearance, at most MAX_URLS."""
    urls: list[str] = []
    for match in _URL.finditer(text):
        url = match.group(0).rstrip(_TRAILING)
        if url not in urls:
            urls.append(url)
            if len(urls) == MAX_URLS:
                break
    return urls


def registrable_domain(host: str) -> str | None:
    """The domain a person registered (eTLD+1), or None for IP literals and bare suffixes."""
    host = host.lower().rstrip(".")
    if _is_ip_literal(host):
        return None
    suffix = _psl().privatesuffix(host)
    return suffix if isinstance(suffix, str) else None


def has_known_public_suffix(host: str) -> bool:
    """True when the host ends in a suffix on the Public Suffix List, such as com or co.uk."""
    return _psl().publicsuffix(host.lower().rstrip("."), accept_unknown=False) is not None


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return bool(_NUMERIC_HOST.fullmatch(host))
    return True


def _scripts(label: str) -> set[str]:
    return {unicodedata.name(ch, "UNKNOWN").split()[0] for ch in label if ch.isalpha()}


def _is_domain_like_suffix(label: str) -> bool:
    if label in _LEGACY_TLDS or label in RESERVED_TLDS:
        return True
    is_cctld = len(label) == _CCTLD_LENGTH and label.isascii() and label.isalpha()
    return is_cctld and _psl().publicsuffix(label, accept_unknown=False) == label


def _invalid(url: str, error: str) -> UrlReport:
    return UrlReport(url=url[:MAX_URL_LENGTH], valid=False, error=error)


def parse_url(url: str) -> UrlReport:
    """Break a URL into the parts that matter for phishing analysis."""
    candidate = url.strip()
    if not candidate:
        return _invalid(url, "empty")
    if len(candidate) > MAX_URL_LENGTH:
        return _invalid(url, "too long")
    has_scheme = bool(_SCHEME.match(candidate))
    try:
        parts = urlsplit(candidate if has_scheme else f"//{candidate}")
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return _invalid(url, "unparseable")
    if not hostname:
        return _invalid(url, "no host")
    hostname = hostname.rstrip(".")
    is_ip = _is_ip_literal(hostname)
    if not is_ip and not _HOST.fullmatch(hostname):
        return _invalid(url, "invalid host")

    ascii_labels: list[str] = []
    unicode_labels: list[str] = []
    punycode = invalid_punycode = non_ascii = mixed = False
    scripts: set[str] = set()
    for label in [] if is_ip else hostname.split("."):
        decoded = label
        if label.startswith("xn--"):
            punycode = True
            try:
                decoded = label[4:].encode("ascii").decode("punycode")
            except UnicodeError:
                invalid_punycode = True
            ascii_labels.append(label)
        elif not label.isascii():
            non_ascii = True
            ascii_labels.append("xn--" + label.encode("punycode").decode("ascii"))
        else:
            ascii_labels.append(label)
        unicode_labels.append(decoded)
        label_scripts = _scripts(decoded)
        mixed = mixed or len(label_scripts) > 1
        scripts |= label_scripts

    host = hostname if is_ip else ".".join(ascii_labels)
    registrable = None if is_ip else registrable_domain(host)
    depth = len(ascii_labels) - len(registrable.split(".")) if registrable else 0
    subdomain_labels = ascii_labels[:depth]
    tld = None if is_ip else ascii_labels[-1]
    scheme = parts.scheme.lower() if has_scheme else None
    return UrlReport(
        url=candidate,
        valid=True,
        scheme=scheme,
        host=host,
        unicode_host=hostname if is_ip else ".".join(unicode_labels),
        registrable_domain=registrable,
        tld=tld,
        port=port,
        uses_https=scheme == "https",
        userinfo_present=parts.username is not None,
        userinfo=parts.netloc.rpartition("@")[0] or None,
        is_ip_literal=is_ip,
        subdomain_depth=depth,
        excessive_subdomains=depth > EXCESSIVE_SUBDOMAIN_DEPTH,
        embedded_domain=any(_is_domain_like_suffix(lbl) for lbl in subdomain_labels[1:]),
        punycode=punycode,
        invalid_punycode=invalid_punycode,
        non_ascii=non_ascii,
        mixed_script=mixed,
        scripts=tuple(sorted(scripts)),
        suspicious_tld=tld in SUSPICIOUS_TLDS,
    )
