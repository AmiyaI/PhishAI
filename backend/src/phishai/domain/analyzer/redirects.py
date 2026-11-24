"""URLs carried inside other URLs, and where a known redirect endpoint sends the browser.

A URL in another URL's query or fragment proves nothing by itself (a search for a URL, a
return address after sign in). A redirect endpoint is different: following it lands on the
URL it carries, but only on the one in its documented redirect parameter
(`REDIRECT_ENDPOINTS`); any other parameter of the same endpoint (`ref=`, `sa=`) is data it
never navigates to. So every carried URL is found and checked, and each says whether it is
a declared destination.
"""

from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote

from phishai.domain.analyzer.urls import UrlReport, parse_url, starts_with_host

# Browsers stop following redirects after 20 (Chromium's and Firefox's limit), so a URL
# nested deeper than that in declared destinations is never reached; the checks read every
# URL carried to that depth and report that there is more (checks).
MAX_REDIRECTS = 20
# Endpoints that send the browser on to a URL they carry: (registrable domain, path, the
# query parameters holding the target, or None when the target follows the path).
REDIRECT_ENDPOINTS: tuple[tuple[str, str, frozenset[str] | None], ...] = (
    ("google.com", "/url", frozenset({"q", "url"})),
    ("google.com", "/amp/s/", None),
    ("facebook.com", "/l.php", frozenset({"u"})),
    ("instagram.com", "/", frozenset({"u"})),  # l.instagram.com/?u=
    ("linkedin.com", "/redir/redirect", frozenset({"url"})),
    ("youtube.com", "/redirect", frozenset({"q"})),
)


@dataclass(frozen=True, slots=True)
class Carried:
    url: str
    destination: bool  # the declared redirect target of a known endpoint


def redirect_endpoint(report: UrlReport) -> tuple[str, str, frozenset[str] | None] | None:
    if not report.valid:
        return None
    for registrable, path, parameters in REDIRECT_ENDPOINTS:
        if report.registrable_domain != registrable:
            continue
        if (parameters is None and report.path.startswith(path)) or report.path == path:
            return registrable, path, parameters
    return None


def _as_url(value: str, *, destination: bool) -> str | None:
    """The web URL a carried value names, if it names one.

    "http(s)://", "//" or "www." always do; a bare host does when a path follows it or it
    is a declared destination, and its suffix is a known or reserved one.
    """
    value = value.strip()
    lowered = value.lower()
    if lowered.startswith(("http://", "https://")):
        return value
    if value.startswith("//"):
        return "https:" + value
    if lowered.startswith("www."):
        return "https://" + value
    if not ("/" in value or destination) or not starts_with_host(value):
        return None
    return "https://" + value


def _readings(value: str) -> list[str]:
    """The value as written and decoded once more (a double encoded target)."""
    readings = [value]
    if "%" in value:
        readings.append(unquote(value))
    return readings


def carried_urls(report: UrlReport) -> list[Carried]:
    """Every URL carried in the query or fragment, or after a path-form endpoint."""
    if not report.valid:
        return []
    endpoint = redirect_endpoint(report)
    values: list[tuple[str, bool]] = []
    if endpoint is not None and endpoint[2] is None:
        values.append(("https://" + report.path.removeprefix(endpoint[1]), True))
    declared = endpoint[2] if endpoint is not None and endpoint[2] is not None else frozenset()
    for part in (report.query, report.fragment):
        if part:
            for name, value in parse_qsl(part, keep_blank_values=True):
                values.append((value, name in declared))
    if report.fragment and "=" not in report.fragment:
        values.append((unquote(report.fragment), False))
    found: dict[str, bool] = {}
    for value, destination in values:
        for reading in _readings(value):
            url = _as_url(reading, destination=destination)
            if url is not None:
                found[url] = found.get(url, False) or destination
    return [Carried(url, destination) for url, destination in found.items()]


def final_domains(report: UrlReport) -> frozenset[str | None]:
    """The registrable domains a browser lands on: the declared destinations of a known
    endpoint, followed through further endpoints, or else the URL's own domain."""
    domains: set[str | None] = set()
    seen = {report.url}
    stack = [(report, 0)]
    while stack:
        current, hops = stack.pop()
        destinations = [
            inner
            for carried in carried_urls(current)
            if carried.destination and (inner := parse_url(carried.url)).valid
        ]
        if not destinations:
            domains.add(current.registrable_domain)
        elif hops == MAX_REDIRECTS:
            domains.add(None)  # a browser gives up here: it lands nowhere known
            continue
        for inner in destinations:
            if inner.url not in seen:
                seen.add(inner.url)
                stack.append((inner, hops + 1))
    return frozenset(domains)
