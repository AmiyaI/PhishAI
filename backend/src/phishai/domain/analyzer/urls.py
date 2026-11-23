"""Pure URL inspection. Nothing here performs DNS lookups or network requests.

`parse_url` is the one place a host is read from a URL, for the analyzer's checks and for
validating generated scenarios alike, and it reads hosts the way a browser does.
"""

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from encodings import idna
from functools import cache
from urllib.parse import unquote_to_bytes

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

# A URL ends at whitespace, quotes and angle brackets, and before "](", where a Markdown
# link's label ends and its target begins: [https://bank.example](https://evil.test).
_URL = re.compile(r"(?:\b(?:https?|ftp)://|\bwww\.)(?:(?!\]\()[^\s<>\"'`])+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}'\""
_SCHEME = re.compile(r"^([a-z][a-z0-9+.-]*):", re.IGNORECASE)
# Schemes the URL Standard calls special: in them a backslash is a path separator, exactly
# like "/", and the slashes after the scheme may be any mix of the two.
_SPECIAL_SCHEMES = frozenset({"ftp", "file", "http", "https", "ws", "wss"})
_AUTHORITY_END = re.compile(r"[/\\?#]")
_ASCII_HOST = re.compile(r"^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$")
_DECIMAL = re.compile(r"^[0-9]+$")
_HEX = re.compile(r"^0x[0-9a-f]*$", re.IGNORECASE)
_OCTAL = re.compile(r"^0[0-7]+$")
_MAX_PORT = 65535
_IPV4_PARTS = 4
_BYTE = 256
# What the URL Standard strips from both ends of the input (C0 controls and space) and
# removes from anywhere inside it (tab and newline).
_EDGE = "".join(map(chr, range(0x21)))
_TAB_OR_NEWLINE = str.maketrans(dict.fromkeys("\t\n\r"))
# IDNA label separators besides ".": ideographic, fullwidth and halfwidth full stops.
_DOTS = str.maketrans(dict.fromkeys("\u3002\uff0e\uff61", "."))


@cache
def _psl() -> PublicSuffixList:
    return PublicSuffixList()


class UrlReport(DomainModel):
    url: str
    valid: bool
    error: str | None = None
    scheme: str | None = None
    host: str | None = None  # as a browser resolves it: lowercase ASCII, IPs canonical
    unicode_host: str | None = None
    registrable_domain: str | None = None
    tld: str | None = None
    port: int | None = None
    path_and_query: str = ""  # everything after the host and port, as written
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
    # Forms a browser reads differently from the way a person reads them.
    backslash: bool = False  # a path separator to a browser: https://evil.test\@bank.example
    hidden_characters: bool = False  # whitespace, control or invisible characters inside it
    percent_encoded_host: bool = False  # decoded by the browser: https://p%61ypal.example
    noncanonical_ip: bool = False  # an IPv4 address in hex, octal or fewer parts

    @property
    def ambiguities(self) -> tuple[str, ...]:
        """Why the URL may lead somewhere other than where it seems to, if it may."""
        flags = {
            "backslash": self.backslash,
            "userinfo": self.userinfo_present,
            "hidden_characters": self.hidden_characters,
            "percent_encoded_host": self.percent_encoded_host,
            "noncanonical_ip": self.noncanonical_ip,
            "invalid_punycode": self.invalid_punycode,
        }
        return tuple(name for name, present in flags.items() if present)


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


def _ends_in_a_number(host: str) -> bool:
    """The URL Standard's test for a host that must be read as an IPv4 address."""
    labels = host.split(".")
    if labels[-1] == "" and len(labels) > 1:
        labels.pop()
    last = labels[-1]
    return bool(_DECIMAL.fullmatch(last) or _HEX.fullmatch(last))


def _ipv4(host: str) -> str | None:
    """The URL Standard's IPv4 parser: 1 to 4 parts in decimal, octal (0...) or hex (0x...).

    Returns the dotted decimal form, or None when the host is not a valid IPv4 address.
    """
    parts = host.split(".")
    if parts[-1] == "" and len(parts) > 1:
        parts.pop()
    if len(parts) > _IPV4_PARTS:
        return None
    numbers: list[int] = []
    for part in parts:
        if _HEX.fullmatch(part):
            numbers.append(int(part[2:] or "0", 16))
        elif len(part) > 1 and part.startswith("0"):
            if not _OCTAL.fullmatch(part):
                return None
            numbers.append(int(part, 8))
        elif _DECIMAL.fullmatch(part):
            numbers.append(int(part))
        else:
            return None
    if any(n >= _BYTE for n in numbers[:-1]) or numbers[-1] >= _BYTE ** (5 - len(numbers)):
        return None
    value = numbers[-1] + sum(n * _BYTE ** (3 - i) for i, n in enumerate(numbers[:-1]))
    return str(ipaddress.IPv4Address(value))


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return bool(host) and _ends_in_a_number(host) and _ipv4(host) is not None
    return True


def _scripts(label: str) -> set[str]:
    return {unicodedata.name(ch, "UNKNOWN").split()[0] for ch in label if ch.isalpha()}


def _is_domain_like_suffix(label: str) -> bool:
    if label in _LEGACY_TLDS or label in RESERVED_TLDS:
        return True
    is_cctld = len(label) == _CCTLD_LENGTH and label.isascii() and label.isalpha()
    return is_cctld and _psl().publicsuffix(label, accept_unknown=False) == label


def _invalid(
    url: str, error: str, *, backslash: bool = False, hidden_characters: bool = False
) -> UrlReport:
    return UrlReport(
        url=url[:MAX_URL_LENGTH],
        valid=False,
        error=error,
        backslash=backslash,
        hidden_characters=hidden_characters,
    )


def _is_hidden(ch: str) -> bool:
    return ch.isspace() or unicodedata.category(ch) in {"Cc", "Cf", "Zs", "Zl", "Zp"}


class _UnreadableError(ValueError):
    """A host or port a browser would refuse."""


@dataclass(frozen=True, slots=True)
class _Host:
    ascii: str
    unicode: str
    is_ip: bool = False
    noncanonical_ip: bool = False
    punycode: bool = False
    invalid_punycode: bool = False
    non_ascii: bool = False


def _split_authority(authority: str) -> tuple[str | None, str, str]:
    """(userinfo, host, port text). The last "@" ends the userinfo, as in a browser."""
    userinfo, at, hostport = authority.rpartition("@")
    if hostport.startswith("["):
        end = hostport.find("]")
        if end == -1:
            raise _UnreadableError("unparseable")
        rest = hostport[end + 1 :]
        if rest and not rest.startswith(":"):
            raise _UnreadableError("invalid host")
        return (userinfo if at else None), hostport[: end + 1], rest[1:]
    host, colon, port = hostport.rpartition(":")
    if not colon:
        host, port = hostport, ""
    return (userinfo if at else None), host, port


def _port(text: str) -> int | None:
    if not text:
        return None
    if not _DECIMAL.fullmatch(text) or int(text) > _MAX_PORT:
        raise _UnreadableError("invalid port")
    return int(text)


def _domain_label(label: str) -> tuple[str, str, bool, bool, bool]:
    """(A-label, U-label, punycode, invalid punycode, non ASCII) for one host label."""
    if label.isascii():
        if not label.startswith("xn--"):
            return label, label, False, False, False
        try:
            return label, label[4:].encode("ascii").decode("punycode"), True, False, False
        except UnicodeError:
            return label, label, True, True, False
    try:
        mapped = idna.nameprep(label)
        return idna.ToASCII(mapped).decode("ascii"), mapped, False, False, True
    except UnicodeError as error:
        raise _UnreadableError("invalid host") from error


def _read_host(text: str) -> _Host:
    """The host as a browser resolves it (the URL Standard's host parser).

    Percent escapes are decoded, compatibility forms folded and letters lowercased, IDNA
    label separators read as ".", a trailing "." dropped, Unicode labels converted to
    A-labels (IDNA nameprep, the standard library's mapping), and a host that ends in a
    number read as an IPv4 address.
    """
    if not text:
        raise _UnreadableError("no host")
    if text.startswith("["):
        try:
            ipv6 = ipaddress.IPv6Address(text[1:-1])
        except ValueError as error:
            raise _UnreadableError("invalid host") from error
        return _Host(ipv6.compressed, ipv6.compressed, is_ip=True)
    host = text
    if "%" in host:
        try:
            host = unquote_to_bytes(host).decode("utf-8")
        except UnicodeDecodeError as error:
            raise _UnreadableError("invalid host") from error
    host = unicodedata.normalize("NFKC", host).translate(_DOTS).lower()
    if not host or host == ".":
        raise _UnreadableError("no host")
    if _ends_in_a_number(host):
        address = _ipv4(host)
        if address is None:
            raise _UnreadableError("invalid host")
        return _Host(address, address, is_ip=True, noncanonical_ip=host.rstrip(".") != address)
    ascii_labels: list[str] = []
    unicode_labels: list[str] = []
    punycode = invalid_punycode = non_ascii = False
    for label in host.removesuffix(".").split("."):
        a_label, u_label, puny, bad, wide = _domain_label(label)
        ascii_labels.append(a_label)
        unicode_labels.append(u_label)
        punycode, invalid_punycode = punycode or puny, invalid_punycode or bad
        non_ascii = non_ascii or wide
    ascii_host = ".".join(ascii_labels)
    if not _ASCII_HOST.fullmatch(ascii_host):
        raise _UnreadableError("invalid host")
    return _Host(
        ascii_host,
        ".".join(unicode_labels),
        punycode=punycode,
        invalid_punycode=invalid_punycode,
        non_ascii=non_ascii,
    )


def _authority(candidate: str) -> tuple[str | None, str, bool, str]:
    """(scheme, authority, backslash, rest) the way a browser splits them.

    The rest is what follows the authority: path, query and fragment, as written.

    A scheme is read only when it is a special one or is followed by "//"; otherwise the
    text is a bare host and path ("bank-login.example/verify", "localhost:8080").
    """
    match = _SCHEME.match(candidate)
    scheme = match.group(1).lower() if match else None
    rest = candidate[match.end() :] if match else ""
    if scheme in _SPECIAL_SCHEMES or (scheme is not None and rest.startswith("//")):
        special = scheme in _SPECIAL_SCHEMES
        rest = rest.lstrip("/\\") if special else rest[2:]
    else:
        scheme, special = None, True
        rest = candidate.removeprefix("//")
    end = _AUTHORITY_END.search(rest) if special else re.search(r"[/?#]", rest)
    authority = rest[: end.start()] if end else rest
    after = rest[end.start() :] if end else ""
    return scheme, authority, special and "\\" in candidate, after


def parse_url(url: str) -> UrlReport:
    """Break a URL into the parts that matter for phishing analysis, as a browser reads it.

    The host is the one a browser would connect to (WHATWG URL Standard), so a URL cannot
    show one host to the checks and lead to another. Forms that people read differently
    from browsers are reported (`ambiguities`), not silently interpreted away.
    """
    candidate = url.strip(_EDGE)
    if not candidate:
        return _invalid(url, "empty")
    if len(candidate) > MAX_URL_LENGTH:
        return _invalid(url, "too long")
    hidden = any(_is_hidden(ch) for ch in candidate)
    scheme, authority, backslash, after = _authority(candidate.translate(_TAB_OR_NEWLINE))
    try:
        userinfo, host_text, port_text = _split_authority(authority)
        port = _port(port_text)
        host = _read_host(host_text)
    except _UnreadableError as error:
        return _invalid(candidate, str(error), backslash=backslash, hidden_characters=hidden)

    labels = [] if host.is_ip else host.ascii.split(".")
    unicode_labels = host.unicode.split(".")
    scripts: set[str] = set()
    mixed = False
    for label in [] if host.is_ip else unicode_labels:
        label_scripts = _scripts(label)
        mixed = mixed or len(label_scripts) > 1
        scripts |= label_scripts
    registrable = None if host.is_ip else registrable_domain(host.ascii)
    depth = len(labels) - len(registrable.split(".")) if registrable else 0
    tld = labels[-1] if labels else None
    return UrlReport(
        url=candidate,
        valid=True,
        scheme=scheme,
        path_and_query=after,
        host=host.ascii,
        unicode_host=host.unicode,
        registrable_domain=registrable,
        tld=tld,
        port=port,
        uses_https=scheme == "https",
        userinfo_present=userinfo is not None,
        userinfo=userinfo or None,
        is_ip_literal=host.is_ip,
        subdomain_depth=depth,
        excessive_subdomains=depth > EXCESSIVE_SUBDOMAIN_DEPTH,
        embedded_domain=any(_is_domain_like_suffix(lbl) for lbl in labels[:depth][1:]),
        punycode=host.punycode,
        invalid_punycode=host.invalid_punycode,
        non_ascii=host.non_ascii,
        mixed_script=mixed,
        scripts=tuple(sorted(scripts)),
        suspicious_tld=tld in SUSPICIOUS_TLDS,
        percent_encoded_host="%" in host_text,
        noncanonical_ip=host.noncanonical_ip,
        backslash=backslash,
        hidden_characters=hidden,
    )
