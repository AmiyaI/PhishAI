"""Compare what a link says with where it goes, for pasted HTML and Markdown."""

import re
from html.parser import HTMLParser

from phishai.domain.analyzer.urls import parse_url
from phishai.domain.models import DomainModel

MAX_LINKS = 50
_MARKDOWN_LINK = re.compile(r"\[([^\]\n]{1,500})\]\(\s*([^)\s]+)\s*\)")
_DOMAIN_IN_TEXT = re.compile(r"(?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,}(?:[/:?#]\S*)?")


class LinkReport(DomainModel):
    text: str
    href: str
    text_domain: str | None
    href_domain: str | None
    mismatch: bool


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
    match = _DOMAIN_IN_TEXT.search(text)
    return parse_url(match.group(0)).registrable_domain if match else None


def compare_link_text(content: str) -> list[LinkReport]:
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
    return reports
