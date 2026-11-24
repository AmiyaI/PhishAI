"""Links in pasted HTML and Markdown: what each says, every place it goes, and what kind of
target each is.

The HTML parser decodes character references in attribute values, so an href written as
`&#104;ttps://...` is read as the browser reads it. Every attribute occurrence is read: a
browser follows the first of two `href` attributes, a reader of the source may see the
other, and both are targets of the link. A new `<a>` closes an open one, as in a browser.

Only http and https targets are web URLs (`classify`): `mailto:` names email addresses,
`tel:` and `sms:` a phone number, `javascript:`, `vbscript:` and `data:` run code or show
content no domain serves, and other schemes open an application. A relative target goes
nowhere outside the page, unless a `<base href>` says where it resolves.

A link's label is compared with where the link lands (`redirects.final_domains`): for a
known redirect endpoint, its declared destination. Every domain the label shows is compared
with every place the link lands, so text added to a label or a second target can only add a
mismatch. Every pattern here is linear in the length of the content.
"""

import bisect
import html
import re
from dataclasses import dataclass
from enum import StrEnum
from html.parser import HTMLParser
from urllib.parse import parse_qsl, unquote, urljoin

from phishai.domain.analyzer.redirects import final_domains
from phishai.domain.analyzer.urls import (
    RESERVED_TLDS,
    has_known_public_suffix,
    parse_domain,
    parse_url,
    registrable_domain,
    starts_with_host,
)
from phishai.domain.models import DomainModel

# A Markdown link: [label](target "optional title"). The label holds no bracket, so each
# "[" is scanned only up to the next bracket and the search is linear.
_MARKDOWN_LINK = re.compile(r'\[([^\[\]\n]*)\]\(\s*<?([^)\s\[<>]*)>?(?:\s+"[^"\n]*")?\s*\)')
# A domain shown in a label, optionally after a scheme. It may only start where a run of
# host characters starts, so a search is linear in the label's length.
_DOMAIN_IN_TEXT = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,63}(?![\w-])", re.IGNORECASE
)
_SCHEME = re.compile(r"([a-z][a-z0-9+.-]*):", re.IGNORECASE)
_EDGE = "".join(map(chr, range(0x21)))
_TAB_OR_NEWLINE = str.maketrans(dict.fromkeys("\t\n\r"))

# Attributes whose value is a URL a page loads or navigates to.
_URL_ATTRIBUTES = frozenset(
    {
        "href", "src", "action", "formaction", "xlink:href", "background", "poster",
        "cite", "data", "longdesc", "srcset", "ping",
    }
)  # fmt: skip
_LINK_TAGS = frozenset({"a", "area"})
_REFRESH_URL = re.compile(r"url\s*=\s*['\"]?([^'\"]*)", re.IGNORECASE)


class LinkKind(StrEnum):
    WEB = "web"
    MAILTO = "mailto"
    PHONE = "phone"
    SCRIPT = "script"
    OTHER = "other"  # another scheme: an application, a file, a non-web protocol
    RELATIVE = "relative"  # no scheme and no host: stays on the page that shows it


_SCHEME_KINDS = {
    "http": LinkKind.WEB,
    "https": LinkKind.WEB,
    "mailto": LinkKind.MAILTO,
    **dict.fromkeys(("tel", "sms", "mms", "callto", "facetime", "facetime-audio"), LinkKind.PHONE),
    **dict.fromkeys(("javascript", "vbscript", "data"), LinkKind.SCRIPT),
}


def classify(value: str, bases: tuple[str, ...] = ()) -> list[tuple[LinkKind, str]]:
    """What a link target is, as (kind, the text to read it from).

    The scheme is read as the URL Standard reads it (leading controls and spaces dropped,
    tabs and newlines removed). A web URL keeps its text as written, so the URL parser sees
    any hidden character in it. A relative target is resolved against every base URL.
    """
    text = value.strip(_EDGE).translate(_TAB_OR_NEWLINE)
    if not text:
        return []
    kind: LinkKind | None = None
    if text.lower().startswith("www.") or text[:2] in ("//", "\\\\", "/\\", "\\/"):
        kind = LinkKind.WEB
    elif match := _SCHEME.match(text):
        kind = _SCHEME_KINDS.get(match.group(1).lower())
        # "evil.example:8080/x" is a host and port to a reader, another scheme to no one.
        if kind is None and not starts_with_host(text):
            kind = LinkKind.OTHER
    if kind is None and starts_with_host(text):
        kind = LinkKind.WEB
    if kind is LinkKind.WEB:
        return [(kind, "https:" + text if text[:1] in "/\\" else value)]
    if kind is not None:
        return [(kind, text)]
    resolved = [urljoin(base, text) for base in bases]
    found: list[tuple[LinkKind, str]] = [
        (k, t) for url in resolved for k, t in classify(url) if k is not LinkKind.RELATIVE
    ]
    return found or [(LinkKind.RELATIVE, text)]


def mailto_addresses(text: str) -> list[str]:
    """Every address a mailto: URL names (RFC 6068): before "?" and in to, cc and bcc."""
    rest = text.split(":", 1)[1] if ":" in text else text
    path, _, query = rest.partition("?")
    values = [path] + [v for k, v in parse_qsl(query) if k.lower() in ("to", "cc", "bcc")]
    addresses = [a.strip().lower() for v in values for a in unquote(v).split(",")]
    return [a for a in dict.fromkeys(addresses) if "@" in a]


def address_domain(address: str) -> str | None:
    """The registrable domain of an address, read by the shared host reader."""
    report = parse_domain(address.rpartition("@")[2])
    return report.registrable_domain if report else None


class LinkReport(DomainModel):
    text: str
    href: str  # the first target, the one a browser follows
    targets: tuple[str, ...]  # every target written for the link, in order
    text_domain: str | None  # the first domain the label shows, for display
    text_domains: tuple[str, ...] = ()  # every domain the label shows
    href_domain: str | None
    mismatch: bool
    mismatched: tuple[str, ...] = ()  # the targets that land off a domain the label shows


@dataclass(frozen=True, slots=True)
class LinkScan:
    links: tuple[LinkReport, ...]  # HTML anchors, then Markdown links
    attributes: tuple[str, ...]  # every URL valued attribute of every tag, in order
    bases: tuple[str, ...]  # every <base href>


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, tuple[str, ...]]] = []
        self.attributes: list[str] = []
        self.bases: list[str] = []
        self._open: tuple[str, ...] | None = None
        self._text: list[str] = []

    def _close(self) -> None:
        if self._open is not None:
            self.links.append((" ".join("".join(self._text).split()), self._open))
            self._open = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = [(name, value) for name, value in attrs if value is not None]
        for name, value in values:
            if name in _URL_ATTRIBUTES and not (tag in _LINK_TAGS and name == "href"):
                parts = value.split(",") if name in ("srcset", "ping") else [value]
                self.attributes += [p.strip().split(" ")[0] for p in parts if p.strip()]
        if tag == "meta" and any(v.lower() == "refresh" for n, v in values if n == "http-equiv"):
            for name, value in values:
                if name == "content" and (url := _REFRESH_URL.search(value)):
                    self.attributes.append(url.group(1))
        if tag == "base":
            self.bases += [value for name, value in values if name == "href"]
        if tag in _LINK_TAGS:
            targets = tuple(value for name, value in values if name in ("href", "xlink:href"))
            if targets:
                self._close()  # a new anchor ends an open one
                self._open, self._text = targets, []
                if tag == "area":  # a void element: its alt text is its label
                    self._text = [value for name, value in values if name == "alt"]
                    self._close()

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._close()

    def close(self) -> None:
        super().close()
        self._close()


def _label_domains(text: str) -> list[str]:
    """The registrable domain of every domain the label shows.

    A word only reads as a domain when it ends in a public suffix or a reserved name
    (RFC 2606), so a file name such as contract-v3.pdf is not taken for one. A label with
    percent escapes is read as written and decoded.
    """
    found: list[str] = []
    readings = [text, unquote(text)] if "%" in text else [text]
    for match in (m for reading in readings for m in _DOMAIN_IN_TEXT.finditer(reading)):
        report = parse_url(match.group(0))
        host = report.host or ""
        named = has_known_public_suffix(host) or host.rpartition(".")[2] in RESERVED_TLDS
        if named and report.registrable_domain and report.registrable_domain not in found:
            found.append(report.registrable_domain)
    return found


def landing_domains(target: str, bases: tuple[str, ...] = ()) -> frozenset[str | None]:
    """The domains a target lands on; empty for one that goes to no domain (tel:, #top)."""
    domains: set[str | None] = set()
    for kind, text in classify(target, bases):
        if kind is LinkKind.WEB:
            report = parse_url(text)
            domains |= final_domains(report) if report.valid else {None}
        elif kind is LinkKind.MAILTO:
            domains |= {address_domain(a) for a in mailto_addresses(text)}
    return frozenset(domains)


def _report(text: str, targets: tuple[str, ...], bases: tuple[str, ...]) -> LinkReport:
    shown = _label_domains(text)
    mismatched = tuple(
        target
        for target in dict.fromkeys(targets)
        if any(d != landed for d in shown for landed in landing_domains(target, bases))
    )
    first = classify(targets[0], bases)
    href_domain = None
    if first and first[0][0] is LinkKind.WEB:
        href_domain = parse_url(first[0][1]).registrable_domain
    elif first and first[0][0] is LinkKind.MAILTO:
        addresses = mailto_addresses(first[0][1])
        href_domain = registrable_domain(addresses[0].rpartition("@")[2]) if addresses else None
    return LinkReport(
        text=text,
        href=targets[0],
        targets=targets,
        text_domain=shown[0] if shown else None,
        text_domains=tuple(shown),
        href_domain=href_domain,
        mismatch=bool(mismatched),
        mismatched=mismatched,
    )


_ANCHOR_START = re.compile(r"<a(?=[\s/>])", re.IGNORECASE)
_ANCHOR_END = re.compile(r"</a\s*>", re.IGNORECASE)
_HREF = re.compile(
    r"""(?<![\w:-])(?:xlink:)?href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.IGNORECASE
)
_TAG = re.compile(r"<[^<>]*>")


def _loose_anchors(content: str) -> list[tuple[str, tuple[str, ...]]]:
    """Anchors found without parsing the page: every `<a ...>` with its href values and
    the text up to the next `</a>` or `<a`. The HTML parser's reading depends on the markup
    around an anchor (text added before it, such as an unclosed `<b`, can make it part of
    another tag); this reading does not, so an anchor the parser stops seeing is still
    read. Linear: each anchor's tag and label end at precomputed positions."""
    starts = [m.start() for m in _ANCHOR_START.finditer(content)]
    ends = [m.start() for m in _ANCHOR_END.finditer(content)]
    closes = [i for i, ch in enumerate(content) if ch == ">"] if starts else []
    anchors: list[tuple[str, tuple[str, ...]]] = []
    for index, start in enumerate(starts):
        close_at = bisect.bisect_left(closes, start)
        if close_at == len(closes):
            break
        tag_end = closes[close_at] + 1
        targets = tuple(
            html.unescape(next(g for g in m.groups() if g is not None))
            for m in _HREF.finditer(content, start, tag_end)
        )
        if not targets:
            continue
        label_end = len(content)
        end_at = bisect.bisect_left(ends, tag_end)
        if end_at < len(ends):
            label_end = ends[end_at]
        if index + 1 < len(starts):
            label_end = min(label_end, starts[index + 1])
        label = html.unescape(_TAG.sub(" ", content[tag_end:label_end]))
        anchors.append((" ".join(label.split()), targets))
    return anchors


def scan_links(content: str) -> LinkScan:
    """Every link with the domains its label shows and every target it has, as the HTML
    parser reads the page and as `_loose_anchors` reads it."""
    parser = _Parser()
    parser.feed(content)
    parser.close()
    bases = tuple(parser.bases)
    # CommonMark decodes character references in a link's text and destination.
    markdown = [
        (html.unescape(m.group(1)).strip(), (html.unescape(m.group(2)),))
        for m in _MARKDOWN_LINK.finditer(content)
        if m.group(2)
    ]
    pairs = list(dict.fromkeys([*parser.links, *_loose_anchors(content), *markdown]))
    return LinkScan(
        links=tuple(_report(text, targets, bases) for text, targets in pairs),
        attributes=tuple(parser.attributes),
        bases=bases,
    )


def compare_link_text(content: str) -> list[LinkReport]:
    """The links of `scan_links`, as a list."""
    return list(scan_links(content).links)
