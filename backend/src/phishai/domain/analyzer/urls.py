"""Pure URL inspection. Nothing here performs DNS lookups or network requests.

`parse_url` is the one place a host is read from a URL, for the analyzer's checks and for
validating generated scenarios alike, and it reads hosts the way a browser does: the WHATWG
URL Standard's parser for the special schemes (tab and newline removed anywhere, backslash
as slash, the host percent decoded, then UTS 46 with the browsers' settings in `uts46`,
then the IPv4 parser). A host written with any character outside ASCII is computed the
same way but never attributed to anyone (`UrlReport.non_ascii`), because a reader cannot
tell it from the ASCII one it resembles; one whose browser host cannot be computed with
certainty is an ambiguity (`unverifiable_host`). tests/fixtures/whatwg_hosts.json holds
the table of hosts this is measured against, produced by Node's `new URL()`.

`parse_domain` reads a bare domain written in an email header (an address's domain, an
Authentication-Results `header.from`) through the same host reader, so a header value can
never take a path the URL checks do not. Every input is read in full and in linear time: a
value that is malformed is reported as unreadable, never an exception, and nothing is cut
short before it is read.
"""

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from functools import cache, lru_cache
from urllib.parse import unquote, unquote_to_bytes

from publicsuffixlist import PublicSuffixList
from pydantic import Field

from phishai.domain.analyzer import uts46
from phishai.domain.models import DomainModel

MAX_HOST_LENGTH = 253  # the longest DNS name (RFC 1035), without the trailing dot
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
_URL = re.compile(r"(?:\bhttps?://|(?<![\w.-])www\.)(?:(?!\]\()[^\s<>\"'`])+", re.IGNORECASE)
_OTHER_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# What may follow a URL token and still be read into it by a browser handed the text: tabs
# and carriage returns with at most one line break (a blank line ends any link), then more
# URL characters.
_GAP = re.compile(r"[\t\r]*\n?[\t\r]*")
_CONTINUATION = re.compile(r"(?:(?!\]\()[^\s<>\"'`])+")
# A token between whitespace, quotes or angle brackets: a URL may lack a scheme.
_TOKEN = re.compile(r"(?<![^\s<>\"'`])[^\s<>\"'`]+")
_HOST_END = re.compile(r"[/?#\\:]")
_HOST_LABEL = re.compile(r"[\w-]+")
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
# More decimal digits than this is above 2**32, so never an IPv4 part. Checked before
# int(), whose conversion of long digit strings is refused (and slow) in Python.
_MAX_DECIMAL_DIGITS = 10
_MAX_PORT = 65535
_IPV4_PARTS = 4
_BYTE = 256
# What the URL Standard strips from both ends of the input (C0 controls and space) and
# removes from anywhere inside it (tab and newline).
_EDGE = "".join(map(chr, range(0x21)))
_TAB_OR_NEWLINE = str.maketrans(dict.fromkeys("\t\n\r"))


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
    # Path, query and fragment as a browser reads them: backslashes are slashes in special
    # schemes, "." and ".." segments (also written %2e) are resolved. Not sent to the model.
    path: str = Field(default="/", exclude=True)
    query: str | None = Field(default=None, exclude=True)
    fragment: str | None = Field(default=None, exclude=True)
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
    # A host whose browser reading cannot be computed with certainty (`uts46`): never
    # attributed to anyone.
    unverifiable_host: bool = False
    # The host older (IDNA 2003, transitional) software reads, when it is another one:
    # americanexpreß.com is xn--americanexpre-ndb.com to a browser, americanexpress.com there.
    transitional_host: str | None = None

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
            "unverifiable_host": self.unverifiable_host,
        }
        return tuple(name for name, present in flags.items() if present)

    @property
    def attributable(self) -> bool:
        """Whether the host can be named as a company's: read with certainty, written in
        ASCII as a person sees it, and leading where it seems to (no ambiguity)."""
        return self.valid and not self.ambiguities and not self.non_ascii


_SURROGATE = re.compile("[\ud800-\udfff]")


def readable_text(text: str) -> str:
    """The text as any UTF-8 reader sees it: a lone surrogate, which no encoder can write and
    so no real message contains, is read as U+FFFD, the replacement character."""
    return _SURROGATE.sub("\ufffd", text)


@dataclass(frozen=True, slots=True)
class TextUrl:
    url: str
    # For a reading joined with what follows it across tabs or one line break, the token
    # as cut, which is a URL of the text too.
    cut: str | None = None

    @property
    def joined(self) -> bool:
        return self.cut is not None


def starts_with_host(text: str, *, ip: bool = True) -> bool:
    """The text starts with a host name ending in a known or reserved suffix, as in a
    scheme-less link ("bank-login.example/verify"); a file name (report.pdf) does not. With
    `ip`, a dotted IPv4 address counts too (192.0.2.7/login). Percent escapes in the host
    are decoded first, as the URL parser decodes them."""
    host = _HOST_END.split(text, maxsplit=1)[0].lower()
    host = unquote(host).rstrip(".") if "%" in host else host.rstrip(".")
    labels = host.split(".")
    if len(labels) < 2 or len(host) > MAX_HOST_LENGTH:  # noqa: PLR2004 - a name and a suffix
        return False
    if not all(_HOST_LABEL.fullmatch(label) for label in labels):
        return False
    if len(labels) == _IPV4_PARTS and all(label.isdecimal() for label in labels):
        return ip and _ipv4(host) is not None
    return has_known_public_suffix(host) or labels[-1] in RESERVED_TLDS


def classify(token: str) -> tuple[str, str] | None:
    """("web", text to parse) for a web URL, ("other", token) for a URL of another scheme,
    or None. A web URL starts with http:// or https://, or has no scheme: "www.", "//host"
    or a host name. "mailto:", "javascript:" and "www.attacker://" are never web URLs."""
    lowered = token.lower()
    if lowered.startswith(("http://", "https://")):
        return "web", token
    if _OTHER_SCHEME.match(token):
        return "other", token
    if token.startswith("//"):
        return ("web", "https:" + token) if starts_with_host(token[2:]) else None
    if lowered.startswith("www.") or starts_with_host(token):
        return "web", token
    return None


def _starts_url(token: str, *, any_host: bool) -> bool:
    """A token that starts a URL: http(s), www., another scheme, //host, or a host name;
    outside a pasted link a host name only with a path (bank-login.example/verify), so
    a bare word such as mx.example.net in a header is not read as a link."""
    if _URL.match(token) or _OTHER_SCHEME.match(token) or token.startswith("//"):
        return True
    cut = token.rstrip(_TRAILING)
    return (any_host or "/" in cut) and starts_with_host(cut, ip=any_host or "/" in cut)


@dataclass(frozen=True, slots=True)
class UrlRun:
    """A URL token in free text and what a browser handed the text would join to it."""

    start: int
    end: int  # after the last character joined
    parts: tuple[str, ...]  # the token, then each joined continuation


def url_runs(text: str, *, tokens: bool = True, any_host: bool = False) -> list[UrlRun]:
    """Every URL token in the text, with the continuations a browser would join to it.

    URL tokens are http(s) and www. URLs wherever they start, and (with `tokens`) every
    token between whitespace, quotes and angle brackets that starts a URL (`_starts_url`;
    with `any_host` a host name without a path counts, as in a pasted link). A browser's
    URL parser removes tabs and newlines anywhere, so `https://bank.example<tab>.evil.test/`
    is the host bank.example.evil.test to it: a token followed by tabs and at most one line
    break and more URL characters is joined with them, up to the first space, blank line or
    next URL. A continuation never starts a URL, so each character is joined by at most one
    run: linear.
    """
    starts = {(m.start(), m.group(0)) for m in _URL.finditer(text)}
    if tokens:
        starts |= {
            (m.start(), m.group(0))
            for m in _TOKEN.finditer(text)
            if _starts_url(m.group(0), any_host=any_host)
        }
    runs: list[UrlRun] = []
    for start, token in sorted(starts):
        parts, end = [token], start + len(token)
        while (gap := _GAP.match(text, end)) is not None and gap.end() > end:
            more = _CONTINUATION.match(text, gap.end())
            if more is None or _URL.search(more.group(0)):
                break
            if tokens and _starts_url(more.group(0), any_host=any_host):
                break
            parts.append(more.group(0))
            end = more.end()
        runs.append(UrlRun(start, end, tuple(parts)))
    return runs


def text_urls(text: str, *, any_host: bool = False) -> list[TextUrl]:
    """Every distinct URL token in the text, in order, each also read joined with its
    continuations (`url_runs`): the token as cut and the joined reading are both URLs of
    the message."""
    found: dict[str, str | None] = {}
    for run in url_runs(text, any_host=any_host):
        if cut := run.parts[0].rstrip(_TRAILING):
            found.setdefault(cut, None)
        if len(run.parts) > 1 and (reading := "".join(run.parts).rstrip(_TRAILING)) and cut:
            found.setdefault(reading, cut)
    return [TextUrl(url, cut) for url, cut in found.items()]


def extract_urls(text: str) -> list[str]:
    """Every distinct http(s) and www. URL token in the text, in order of appearance."""
    runs = url_runs(text, tokens=False)
    return list(dict.fromkeys(cut for run in runs if (cut := run.parts[0].rstrip(_TRAILING))))


@lru_cache(maxsize=8192)
def registrable_domain(host: str) -> str | None:
    """The domain a person registered (eTLD+1), or None for IP literals and bare suffixes."""
    host = host.lower().rstrip(".")
    if not host or len(host) > MAX_HOST_LENGTH or _is_ip_literal(host):
        return None
    suffix = _psl().privatesuffix(host)
    return suffix if isinstance(suffix, str) else None


def has_known_public_suffix(host: str) -> bool:
    """True when the host ends in a suffix on the Public Suffix List, such as com or co.uk."""
    host = host.lower().rstrip(".")
    if not host or len(host) > MAX_HOST_LENGTH:
        return False
    return _psl().publicsuffix(host, accept_unknown=False) is not None


def public_suffix(host: str) -> str | None:
    """The host's public suffix (com, co.uk), or None when it has none on the list."""
    host = host.lower().rstrip(".")
    if not host or len(host) > MAX_HOST_LENGTH:
        return None
    suffix = _psl().publicsuffix(host, accept_unknown=False)
    return suffix if isinstance(suffix, str) else None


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
            if len(part) > _MAX_DECIMAL_DIGITS:
                return None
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
        url=url,
        valid=False,
        error=error,
        backslash=backslash,
        hidden_characters=hidden_characters,
    )


def _is_hidden(ch: str) -> bool:
    # Cs: a lone surrogate, which no real URL contains and no encoder can write out.
    return ch.isspace() or unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zs", "Zl", "Zp"}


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
    unverifiable: bool = False
    transitional: str | None = None


# How IDNA 2003 and transitional UTS 46 read the deviation characters.
_TRANSITIONAL = str.maketrans(
    {"\u00df": "ss", "\u1e9e": "ss", "\u03c2": "\u03c3"} | dict.fromkeys("\u200c\u200d", "")
)
_DEVIATIONS = frozenset("\u00df\u1e9e\u03c2\u200c\u200d")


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
    digits = text.lstrip("0") or "0"  # leading zeros are allowed (URL Standard)
    if not _DECIMAL.fullmatch(text) or len(digits) > len(str(_MAX_PORT)) or int(digits) > _MAX_PORT:
        raise _UnreadableError("invalid port")
    return int(digits)


def _ipv6_serialized(address: ipaddress.IPv6Address) -> str:
    """The URL Standard's IPv6 serializer: lowercase hex pieces, the first longest run of
    two or more zero pieces as "::", and an embedded IPv4 address written in hex too."""
    packed = address.packed
    pieces = [int.from_bytes(packed[i : i + 2]) for i in range(0, 16, 2)]
    best_start, best_length, start = -1, 1, None
    for index, piece in enumerate([*pieces, 1]):
        if piece == 0 and start is None:
            start = index
        elif piece != 0 and start is not None:
            if index - start > best_length:
                best_start, best_length = start, index - start
            start = None
    if best_start < 0:
        return ":".join(f"{p:x}" for p in pieces)
    head = ":".join(f"{p:x}" for p in pieces[:best_start])
    tail = ":".join(f"{p:x}" for p in pieces[best_start + best_length :])
    return f"{head}::{tail}"


def _to_ascii(host: str) -> tuple[str, str, bool]:
    """(ASCII host, Unicode host, an "xn--" label does not decode), as `uts46` reads it."""
    try:
        ascii_host, unicode_host, invalid = uts46.to_ascii(host)
    except uts46.Uts46Error as error:
        raise _UnreadableError("invalid host") from error
    ascii_host, unicode_host = ascii_host.removesuffix("."), unicode_host.removesuffix(".")
    if not _ASCII_HOST.fullmatch(ascii_host):
        raise _UnreadableError("invalid host")
    return ascii_host, unicode_host, invalid


def _transitional(host: str, ascii_host: str) -> str | None:
    """The host IDNA 2003 software reads, when the deviation characters make it another."""
    if not any(ch in _DEVIATIONS for ch in host):
        return None
    try:
        other, _, _ = _to_ascii(host.translate(_TRANSITIONAL))
    except _UnreadableError, uts46.UnverifiableHostError:
        return None
    return other if other != ascii_host else None


def _read_host(text: str) -> _Host:
    """The host as a browser resolves it (the URL Standard's host parser).

    Percent escapes are decoded, then the domain goes through UTS 46 as browsers run it
    (`uts46`: mapping, the IDNA full stops read as ".", nontransitional processing, Bidi and
    joiner rules, A-labels), a trailing "." is dropped, and a host that ends in a number is
    read as an IPv4 address. A host that does not fit a DNS name is refused: no browser can
    connect to it.
    """
    if not text:
        raise _UnreadableError("no host")
    if text.startswith("["):
        if not text.endswith("]") or "%" in text:  # no zone identifier in a URL
            raise _UnreadableError("invalid host")
        try:
            ipv6 = ipaddress.IPv6Address(text[1:-1])
        except ValueError as error:
            raise _UnreadableError("invalid host") from error
        serialized = _ipv6_serialized(ipv6)
        return _Host(serialized, serialized, is_ip=True)
    host = text
    if "%" in host:
        try:
            host = unquote_to_bytes(host).decode("utf-8")
        except UnicodeDecodeError as error:
            raise _UnreadableError("invalid host") from error
    non_ascii = not host.isascii()
    try:
        ascii_host, unicode_host, invalid_punycode = _to_ascii(host)
    except uts46.UnverifiableHostError:
        shown = host.lower()
        return _Host(shown, shown, non_ascii=True, unverifiable=True)
    if not ascii_host:
        raise _UnreadableError("no host")
    if len(ascii_host) > MAX_HOST_LENGTH:
        raise _UnreadableError("invalid host")
    if _ends_in_a_number(ascii_host):
        address = _ipv4(ascii_host)
        if address is None:
            raise _UnreadableError("invalid host")
        return _Host(address, address, is_ip=True, noncanonical_ip=ascii_host != address)
    written = [label for label in host.lower().split(".") if label.isascii()]
    return _Host(
        ascii_host,
        unicode_host,
        punycode=any(label.startswith("xn--") for label in written),
        invalid_punycode=invalid_punycode,
        non_ascii=non_ascii,
        transitional=_transitional(host, ascii_host),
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


_SINGLE_DOT = frozenset({".", "%2e"})
_DOUBLE_DOT = frozenset({"..", ".%2e", "%2e.", "%2e%2e"})


def _path_parts(rest: str, special: bool) -> tuple[str, str | None, str | None]:
    """(path, query, fragment) of what follows the authority, as the URL Standard's path
    parser reads it: in special schemes a backslash is a slash, and "." and ".." segments,
    also percent encoded, are removed with the segment they undo."""
    rest, hashed, fragment = rest.partition("#")
    rest, marked, query = rest.partition("?")
    if special:
        rest = rest.replace("\\", "/")
    parts = rest.split("/")
    if parts and not parts[0]:
        parts = parts[1:]
    segments: list[str] = []
    for index, segment in enumerate(parts):
        last = index == len(parts) - 1
        lowered = segment.lower()
        if lowered in _DOUBLE_DOT:
            if segments:
                segments.pop()
            if last:
                segments.append("")
        elif lowered in _SINGLE_DOT:
            if last:
                segments.append("")
        else:
            segments.append(segment)
    return "/" + "/".join(segments), (query if marked else None), (fragment if hashed else None)


@lru_cache(maxsize=8192)
def parse_domain(text: str) -> UrlReport | None:
    """A bare domain written in a header, read by the URL host reader, or None if it is not.

    Used for every domain an email header names, so the same bounds and the same reading
    apply as for links: a value longer than a DNS name, with a path, port, userinfo,
    escape or hidden character, or an IP address, is not a domain.
    """
    candidate = text.strip(_EDGE)
    if not candidate or len(candidate) > MAX_HOST_LENGTH + 1:
        return None
    if any(ch in "/\\?#@:[]%" for ch in candidate):
        return None
    report = parse_url(candidate)
    if not report.valid or report.ambiguities or report.is_ip_literal:
        return None
    return report


@lru_cache(maxsize=512)
def parse_url(url: str) -> UrlReport:
    """Break a URL into the parts that matter for phishing analysis, as a browser reads it.

    The host is the one a browser would connect to (WHATWG URL Standard), so a URL cannot
    show one host to the checks and lead to another. Forms that people read differently
    from browsers are reported (`ambiguities`), not silently interpreted away.
    """
    candidate = url.strip(_EDGE)
    if not candidate:
        return _invalid(url, "empty")
    # A printable URL hides nothing but a space; otherwise look at each character.
    hidden = " " in candidate or (
        not candidate.isprintable() and any(_is_hidden(ch) for ch in candidate)
    )
    scheme, authority, backslash, after = _authority(candidate.translate(_TAB_OR_NEWLINE))
    special = scheme is None or scheme in _SPECIAL_SCHEMES
    try:
        userinfo, host_text, port_text = _split_authority(authority)
        port = _port(port_text)
        host = _read_host(host_text)
    except _UnreadableError as error:
        return _invalid(candidate, str(error), backslash=backslash, hidden_characters=hidden)

    path, query, fragment = _path_parts(after, special)
    labels = [] if host.is_ip else host.ascii.split(".")
    unicode_labels = host.unicode.split(".")
    scripts: set[str] = set()
    mixed = False
    for label in [] if host.is_ip else unicode_labels:
        label_scripts = _scripts(label)
        mixed = mixed or len(label_scripts) > 1
        scripts |= label_scripts
    if host.unverifiable:
        labels = []
    registrable = None if host.is_ip or host.unverifiable else registrable_domain(host.ascii)
    depth = len(labels) - len(registrable.split(".")) if registrable else 0
    tld = labels[-1] if labels else None
    return UrlReport(
        url=candidate,
        valid=True,
        scheme=scheme,
        path=path,
        query=query,
        fragment=fragment,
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
        unverifiable_host=host.unverifiable,
        transitional_host=host.transitional,
        backslash=backslash,
        hidden_characters=hidden,
    )
