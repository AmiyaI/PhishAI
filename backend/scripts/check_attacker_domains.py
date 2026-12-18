"""Look up every attacker domain the generator can construct in registration data.

A scenario should not present a real third party's domain as an attacker's
(phishai.domain.lookalikes). Construction draws every registrable domain from a finite set
(`attacker_registrables`: the brand-free pool, each company's combo and homoglyph names and
the hosting services), so this looks up all of it, not a sample, plus the demo pool's hand
written hosts.

Method, per name:

- RDAP, the registries' registration data service. IANA's bootstrap file
  (https://data.iana.org/rdap/dns.json) names each ending's RDAP server. Only a genuine
  RDAP answer counts (RFC 9083: an application/rdap+json or JSON body): a 200 with the
  domain object for that very name means registered, and a 404 with an RDAP error object
  whose errorCode is 404 means the registry has no such domain. Any other body, such as a
  proxy's HTML error page or a bare 404, is unknown. Every ending construction uses has
  RDAP; the run fails if one loses it.
- Every request, the bootstrap file's included, goes only to public HTTPS: the URL and
  each redirect it gives (at most _MAX_REDIRECTS, followed by this script, never by the
  library) must be https without userinfo or ambiguity, and its host must resolve only to
  public addresses (no loopback, link-local, private, multicast or reserved one). The
  connection then goes to the address that was checked. Any other destination is unknown.
- For an ending without RDAP (only hand written demo hosts can have one): DNS at the
  ending's own authoritative servers, without recursion. NXDOMAIN means no delegation,
  which is weaker evidence: a registered domain without name servers answers the same.
- Anything else (another status, a timeout, a server that keeps refusing) is unknown and
  fails the run, so a broken lookup never passes for a clean result.

Requests to each RDAP server go one at a time, at most one per --interval seconds; a 429
or 5xx answer is retried after a pause, a 429 slows that server down for the rest of the
run, a Retry-After of up to five minutes is waited out, and one whose Retry-After is
longer (a spent quota) is asked nothing more: its names are unknown, so the run fails and
says to rerun later. Each name is looked up once per run.

What a clean run proves: none of these names was registered at the moment of the run.
Anyone can register one afterwards; the docs (docs/architecture.md, attacker domains)
explain why that risk is accepted.

Free: only IANA's bootstrap file, public RDAP and DNS. No AWS call, no paid service.
Run it before each release, from backend/:

    uv run python scripts/check_attacker_domains.py [--interval 1] [--write]

--write adds every registered domain found to src/phishai/data/registered_attacker_domains.txt,
which construction and check_attacker_host then refuse. It exits 1 while a registered or
unknown domain is not on that list, or while a construction ending has no RDAP server.
"""

import argparse
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from phishai.domain.analyzer.urls import UrlReport, parse_url
from phishai.domain.demo import load_demo_pool
from phishai.domain.generation import check_safe_content
from phishai.domain.lookalikes import (
    ATTACKER_TLDS,
    HOSTING_PLATFORMS,
    attacker_registrables,
    organization_of,
    registered_domains,
)
from phishai.domain.models import Verdict

REGISTERED, FREE, UNKNOWN = "registered", "free", "unknown"
RDAP, DNS = "RDAP", "DNS at the ending's servers"
BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
LIST_PATH = Path(str(files("phishai.data").joinpath("registered_attacker_domains.txt")))
_STATUS = re.compile(r"status: ([A-Z]+)")
_USER_AGENT = "phishai-attacker-domain-check/1"
_RETRIES = 4
_MAX_PAUSE = 30.0  # the longest backoff between retries when no Retry-After is given
_QUOTA_PAUSE = 300.0  # a Retry-After longer than this means a spent quota, not a pause
_MAX_INTERVAL = 10.0  # the slowest a server that keeps refusing is paced
_PROGRESS_EVERY = 250

_MAX_REDIRECTS = 3  # redirects followed per request, each one checked like the URL
_MAX_BODY = 1 << 20  # bytes read from an answer; a longer one is unknown
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_RDAP_MEDIA = frozenset({"application/rdap+json", "application/json"})
# The status of an Answer for a request that was not sent, or whose redirect was not
# followed, because the destination is not public HTTPS. Never retried; always unknown.
UNSAFE_DESTINATION = 0


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    content_type: str = ""
    body: bytes = b""
    retry_after: float | None = None  # seconds, from a refusal's Retry-After


@dataclass(frozen=True, slots=True)
class Target:
    """A checked destination: the host for TLS and the Host header, the public address the
    connection goes to, and the request path."""

    host: str
    port: int
    address: str
    path: str


# An HTTP GET returning the answer, or None for a network failure. Injected so the tests
# send nothing.
HttpGet = Callable[[str], Answer | None]
Dig = Callable[[list[str]], str]
# The addresses a host resolves to; raises OSError when it cannot be resolved.
Resolve = Callable[[str, int], list[str]]
# Sends one GET to a checked target: status, headers (lowercase names) and body. Raises
# OSError or http.client.HTTPException on a network failure. Never follows a redirect.
Send = Callable[[Target, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]]


def resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def is_public(address: str) -> bool:
    """Whether an address is on the public internet: not loopback, link-local, private,
    multicast, reserved or unspecified, also when written as an IPv4-mapped IPv6 one."""
    try:
        ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(
            address.split("%", 1)[0]
        )
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    blocked = (
        ip.is_loopback,
        ip.is_link_local,
        ip.is_private,
        ip.is_multicast,
        ip.is_reserved,
        ip.is_unspecified,
    )
    return ip.is_global and not any(blocked)


def https_url(url: str) -> UrlReport | None:
    """The URL as a browser reads it, if it is plain https: a host, no userinfo, nothing
    read differently by people and browsers."""
    report = parse_url(url)
    if not report.valid or report.scheme != "https" or not report.host or report.ambiguities:
        return None
    return report


def public_target(url: str, resolve_host: Resolve = resolve) -> Target | None:
    """Where to connect for a URL, if it is plain https and its host resolves only to
    public addresses; None otherwise. Raises OSError when the host cannot be resolved."""
    report = https_url(url)
    if report is None or report.host is None:
        return None
    port = report.port or 443
    addresses = resolve_host(report.host, port)
    if not addresses or not all(is_public(a) for a in addresses):
        return None
    path = report.path + (f"?{report.query}" if report.query is not None else "")
    return Target(report.host, port, addresses[0], path)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to the checked address, with the certificate verified for the host name, so
    a second resolution cannot lead somewhere else."""

    def __init__(self, target: Target, timeout: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(target.host, target.port, timeout=timeout, context=self._tls)
        self._address = target.address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._tls.wrap_socket(sock, server_hostname=self.host)


def send_https(target: Target, headers: Mapping[str, str]) -> tuple[int, dict[str, str], bytes]:
    connection = _PinnedHTTPSConnection(target, timeout=20)
    try:
        connection.request("GET", target.path, headers=dict(headers))
        response = connection.getresponse()
        body = response.read(_MAX_BODY + 1)
        return response.status, {k.lower(): v for k, v in response.getheaders()}, body
    finally:
        connection.close()


def fetch(
    url: str, accept: str, *, resolve_host: Resolve = resolve, send: Send = send_https
) -> Answer | None:
    """GET a public HTTPS URL, following at most _MAX_REDIRECTS redirects, each checked
    before it is requested. A destination that is not public HTTPS, a redirect without a
    Location and one hop too many are UNSAFE_DESTINATION; a network failure is None."""
    headers = {"Accept": accept, "User-Agent": _USER_AGENT}
    for _hop in range(_MAX_REDIRECTS + 1):
        try:
            target = public_target(url, resolve_host)
            if target is None:
                return Answer(UNSAFE_DESTINATION)
            status, answer_headers, body = send(target, headers)
        except OSError, http.client.HTTPException:
            return None
        if status in _REDIRECT_CODES:
            location = answer_headers.get("location", "")
            if not location:
                return Answer(UNSAFE_DESTINATION)
            url = urljoin(url, location)
            continue
        retry = answer_headers.get("retry-after", "")
        return Answer(
            status,
            answer_headers.get("content-type", ""),
            body,
            float(retry) if retry.isdigit() else None,
        )
    return Answer(UNSAFE_DESTINATION)


def http_get(url: str) -> Answer | None:
    return fetch(url, "application/rdap+json")


def dig(args: list[str]) -> str:
    try:
        result = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
            ["dig", "+time=3", "+tries=2", *args],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ""
    return result.stdout


def load_bootstrap(fetch_json: Callable[[str], object]) -> dict[str, str]:
    """Each ending's RDAP base URL, from IANA's bootstrap file: the first that is plain
    https (https_url). An ending with none has no RDAP here. Where each request then goes
    is checked again when it is made (fetch)."""
    data = fetch_json(BOOTSTRAP_URL)
    servers: dict[str, str] = {}
    for tlds, urls in data["services"]:  # type: ignore[index]
        https = [u for u in urls if isinstance(u, str) and https_url(u) is not None]
        if https:
            base = https[0] if https[0].endswith("/") else f"{https[0]}/"
            servers.update(dict.fromkeys((t.lower() for t in tlds), base))
    return servers


def fetch_json(url: str) -> object:
    answer = fetch(url, "application/json")
    if answer is None or answer.status != 200 or len(answer.body) > _MAX_BODY:  # noqa: PLR2004
        raise SystemExit(f"{url} could not be read from a public HTTPS server; rerun later")
    return json.loads(answer.body)


def classify_dns(dig_output: str) -> str:
    """The status an ending's authoritative server gave: NXDOMAIN is FREE, NOERROR (an
    answer or a referral) REGISTERED, anything else UNKNOWN."""
    match = _STATUS.search(dig_output)
    status = match.group(1) if match else None
    if status == "NOERROR":
        return REGISTERED
    if status == "NXDOMAIN":
        return FREE
    return UNKNOWN


def _rdap_object(answer: Answer) -> dict[str, Any] | None:
    """The answer's JSON object, if it is an RDAP response (RFC 9083) of bounded size."""
    media = answer.content_type.split(";", 1)[0].strip().lower()
    if media not in _RDAP_MEDIA or len(answer.body) > _MAX_BODY:
        return None
    try:
        data = json.loads(answer.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def classify_rdap(answer: Answer | None, name: str) -> str:
    """REGISTERED for the domain object of `name`, FREE for an RDAP not-found error, and
    UNKNOWN for anything else, whatever its status: a 404 without the RDAP error object
    (a proxy's or a web server's) says nothing about the name."""
    data = None if answer is None else _rdap_object(answer)
    if answer is None or data is None:
        return UNKNOWN
    ldh = data.get("ldhName")
    if (
        answer.status == 200  # noqa: PLR2004 (HTTP status)
        and data.get("objectClassName") == "domain"
        and isinstance(ldh, str)
        and ldh.lower().rstrip(".") == name.lower()
    ):
        return REGISTERED
    code = data.get("errorCode")
    if answer.status == 404 and type(code) is int and code == 404:  # noqa: PLR2004
        return FREE
    return UNKNOWN


def _ascii(domain: str) -> str:
    return parse_url(domain).host or domain


@dataclass
class Checker:
    """Looks names up, one request at a time per server, each name once."""

    servers: dict[str, str]
    get: HttpGet = http_get
    run_dig: Dig = dig
    interval: float = 1.0
    sleep: Callable[[float], None] = time.sleep
    cache: dict[str, tuple[str, str]] = field(default_factory=dict)
    pace: dict[str, float] = field(default_factory=dict)  # per server, after a refusal
    exhausted: set[str] = field(default_factory=set)  # servers whose quota ran out
    progress: Callable[[str], object] = field(default=lambda line: sys.stderr.write(f"{line}\n"))
    _tld_ns: dict[str, list[str]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def method(self, domain: str) -> str:
        return RDAP if _ascii(domain).rsplit(".", 1)[-1] in self.servers else DNS

    def _rdap(self, name: str) -> str:
        base = self.servers[name.rsplit(".", 1)[-1]]
        server = urlsplit(base).netloc
        if server in self.exhausted:
            return UNKNOWN
        for attempt in range(_RETRIES):
            answer = self.get(f"{base}domain/{name}")
            self.sleep(self.pace.get(server, self.interval))
            code, retry_after = (answer.status, answer.retry_after) if answer else (None, None)
            if code is not None and code != 429 and code < 500:  # noqa: PLR2004
                return classify_rdap(answer, name)
            if code == 429:  # noqa: PLR2004 (too many requests: slow down for good)
                self.pace[server] = min(2 * self.pace.get(server, self.interval), _MAX_INTERVAL)
                if retry_after is not None and retry_after > _QUOTA_PAUSE:
                    # A quota for the day or longer: ask this server nothing more.
                    self.exhausted.add(server)
            if server in self.exhausted:
                return UNKNOWN
            if attempt + 1 < _RETRIES:
                self.sleep(retry_after or min(2.0 * 2**attempt, _MAX_PAUSE))
        return UNKNOWN

    def _dns(self, name: str) -> str:
        tld = name.rsplit(".", 1)[-1]
        with self._lock:
            if tld not in self._tld_ns:
                out = self.run_dig(["+short", "NS", f"{tld}."])
                self._tld_ns[tld] = [line.strip() for line in out.splitlines() if line.strip()]
        answers = {
            classify_dns(self.run_dig(["+norecurse", "+noall", "+comments", "NS", name, f"@{ns}"]))
            for ns in self._tld_ns[tld][:2]
        }
        self.sleep(self.interval)
        # Both servers asked must agree; no server or any doubt is unknown.
        return answers.pop() if len(answers) == 1 and UNKNOWN not in answers else UNKNOWN

    def lookup(self, domain: str) -> tuple[str, str]:
        if domain not in self.cache:
            name, method = _ascii(domain), self.method(domain)
            status = self._rdap(name) if method == RDAP else self._dns(name)
            self.cache[domain] = (status, method)
        return self.cache[domain]

    def check(self, domains: Iterable[str]) -> dict[str, tuple[str, str]]:
        """Every domain's status and method. One worker per server keeps each server's
        requests sequential and spaced."""
        queues: dict[str, list[str]] = {}
        for domain in sorted(set(domains)):
            tld = _ascii(domain).rsplit(".", 1)[-1]
            server = urlsplit(self.servers[tld]).netloc if tld in self.servers else DNS
            queues.setdefault(server, []).append(domain)

        total = sum(len(names) for names in queues.values())

        def work(names: list[str]) -> None:
            for name in names:
                self.lookup(name)
                done = len(self.cache)
                if done % _PROGRESS_EVERY == 0:
                    self.progress(f"{done} of {total} looked up")

        with ThreadPoolExecutor(max_workers=max(1, len(queues))) as pool:
            list(pool.map(work, queues.values()))
        return {d: self.cache[d] for d in sorted(set(domains))}


def demo_hosts() -> set[str]:
    """The registrable domains of the demo pool's phishing scenarios that no company owns."""
    names = set()
    for scenario in load_demo_pool():
        if scenario.answer is not Verdict.PHISHING:
            continue
        for host in check_safe_content(scenario.content):
            if host.registrable and organization_of(host.registrable) is None:
                names.add(host.registrable)
    return names


def missing_rdap(servers: dict[str, str]) -> list[str]:
    """Endings construction uses whose registry has no RDAP server in the bootstrap file."""
    endings = set(ATTACKER_TLDS) | {p.rsplit(".", 1)[-1] for p in HOSTING_PLATFORMS}
    return sorted(endings - set(servers))


def write_list(found: Iterable[str], path: Path) -> list[str]:
    """Append the domains not on the list yet; return those added."""
    known = registered_domains()
    added = sorted(set(found) - known)
    if added:
        with path.open("a", encoding="utf-8") as handle:
            handle.writelines(f"{domain}\n" for domain in added)
    return added


def main(argv: list[str], checker: Checker | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between "
                        "requests to one RDAP server (default 1)")  # fmt: skip
    parser.add_argument("--write", action="store_true", help="add registered domains to the list")
    args = parser.parse_args(argv)
    if checker is None:
        checker = Checker(load_bootstrap(fetch_json), interval=args.interval)

    groups: dict[str, set[str]] = {}
    for domain, source in attacker_registrables().items():
        groups.setdefault(source, set()).add(domain)
    groups["demo pool"] = demo_hosts()
    statuses = checker.check(set().union(*groups.values()))

    listed = registered_domains()
    out = [
        f"{len(statuses)} distinct registrable domains looked up: every one construction can "
        "produce today (no sampling) and the demo pool's",
    ]
    for name, domains in sorted(groups.items()):
        taken = sorted(d for d in domains if statuses[d][0] == REGISTERED)
        unclear = sorted(d for d in domains if statuses[d][0] == UNKNOWN)
        methods = sorted({statuses[d][1] for d in domains})
        out.append(f"  {name}: {len(domains)} domains ({', '.join(methods)}), "
                   f"{len(taken)} registered, {len(unclear)} unknown")  # fmt: skip
        out += [f"    registered: {d}{' (listed)' if d in listed else ''}" for d in taken]
        out += [f"    unknown: {d}" for d in unclear]
    registered = {d for d, (s, _) in statuses.items() if s == REGISTERED}
    unknown = {d for d, (s, _) in statuses.items() if s == UNKNOWN}
    if args.write:
        out += [f"added to {LIST_PATH.name}: {d}" for d in write_list(registered, LIST_PATH)]
        listed |= registered
    unlisted = (registered | unknown) - listed
    no_rdap = missing_rdap(checker.servers)
    if no_rdap:
        out.append(f"endings construction uses without RDAP: {', '.join(no_rdap)}")
    if checker.exhausted:
        out.append(f"RDAP quota ran out, rerun later: {', '.join(sorted(checker.exhausted))}")
    if unlisted:
        out.append(f"{len(unlisted)} registered or unknown domains are not on the list")
    out.append(
        "A clean run means none of these was registered at this moment, not that it stays "
        "free: anyone can register a name later (docs/architecture.md)."
    )
    sys.stdout.write("\n".join(out) + "\n")
    return 1 if unlisted or no_rdap else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
