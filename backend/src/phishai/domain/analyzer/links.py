"""Compare what a link says with where it goes, for pasted HTML and Markdown.

The HTML parser decodes character references in attribute values, so an href written as
`&#104;ttps://...` is read as the browser reads it. Every pattern here is bounded, so no
input of the accepted size makes them super linear.
"""

import re
from dataclasses import dataclass
from html.parser import HTMLParser

from phishai.domain.analyzer.urls import (
    MAX_URL_LENGTH,
    RESERVED_TLDS,
    has_known_public_suffix,
    parse_url,
)
from phishai.domain.models import DomainModel

MAX_LINKS = 50
# Label up to 500 characters, target up to a URL's length. The target stops at "[" too,
# so a run of "[a](" cannot make each opening bracket scan the rest of the text.
_MARKDOWN_LINK = re.compile(
    r"\[([^\]\n]{1,500})\]\(\s*([^)\s\[]{1," + str(MAX_URL_LENGTH) + r"})\s*\)"
)
# A domain shown in a label, optionally after a scheme. It may only start where a run of
# host characters starts, and its labels and their number are bounded, so a search is
# linear in the label's length.
_DOMAIN_IN_TEXT = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:[\w-]{1,63}\.){1,16}[^\W\d_]{2,63}(?![\w-])", re.IGNORECASE
)


class LinkReport(DomainModel):
    text: str
    href: str
    text_domain: str | None
    href_domain: str | None
    mismatch: bool


@dataclass(frozen=True, slots=True)
class LinkScan:
    links: tuple[LinkReport, ...]  # HTML anchors, then Markdown links, at most MAX_LINKS
    truncated: bool  # the content holds more links than were read


class _AnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a" or self._href is not None:
            return
        href = dict(attrs).get("href")
        if href:
            self._href = href
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((" ".join("".join(self._text).split()), self._href))
            self._href = None


def _domain_of_text(text: str) -> str | None:
    """The registrable domain of the first domain the label shows.

    A word only reads as a domain when it ends in a public suffix or a reserved name
    (RFC 2606), so a file name such as contract-v3.pdf is not taken for one.
    """
    for match in _DOMAIN_IN_TEXT.finditer(text):
        report = parse_url(match.group(0))
        host = report.host or ""
        if has_known_public_suffix(host) or host.rpartition(".")[2] in RESERVED_TLDS:
            return report.registrable_domain
    return None


def scan_links(content: str) -> LinkScan:
    """Each link with the domain its label shows and the domain its target really uses."""
    parser = _AnchorParser()
    parser.feed(content)
    parser.close()
    markdown = [(m.group(1).strip(), m.group(2)) for m in _MARKDOWN_LINK.finditer(content)]
    pairs = parser.links + markdown
    reports: list[LinkReport] = []
    for text, href in pairs[:MAX_LINKS]:
        text_domain = _domain_of_text(text)
        href_domain = parse_url(href).registrable_domain
        reports.append(
            LinkReport(
                text=text,
                href=href,
                text_domain=text_domain,
                href_domain=href_domain,
                mismatch=text_domain is not None and text_domain != href_domain,
            )
        )
    return LinkScan(tuple(reports), truncated=len(pairs) > MAX_LINKS)


def compare_link_text(content: str) -> list[LinkReport]:
    """The links of `scan_links`, as a list."""
    return list(scan_links(content).links)
