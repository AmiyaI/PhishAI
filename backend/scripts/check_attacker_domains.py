"""Look up every attacker domain the generator can construct in registration data.

A scenario should not present a real third party's domain as an attacker's
(phishai.domain.lookalikes). Construction draws every registrable domain from a finite set
(`attacker_registrables`: the brand-free pool, each company's combo and homoglyph names and
the hosting services), so this looks up all of it, not a sample, plus the demo pool's hand
written hosts.

Method, per name:

- RDAP, the registries' registration data service. IANA's bootstrap file
  (https://data.iana.org/rdap/dns.json) names each ending's RDAP server. 200 means
  registered, 404 means the registry has no such domain. Every ending construction uses
  has RDAP; the run fails if one loses it.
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
import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from phishai.domain.analyzer.urls import parse_url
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

# An HTTP GET returning the status code and, for a refusal, the Retry-After seconds; None
# for a network failure. Injected so the tests send nothing.
HttpGet = Callable[[str], tuple[int, float | None] | None]
Dig = Callable[[list[str]], str]


def http_get(url: str) -> tuple[int, float | None] | None:
    request = urllib.request.Request(  # noqa: S310 (https URLs from IANA's bootstrap)
        url, headers={"Accept": "application/rdap+json", "User-Agent": _USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            return response.status, None
    except urllib.error.HTTPError as error:
        retry = error.headers.get("Retry-After", "") if error.headers else ""
        return error.code, float(retry) if retry.isdigit() else None
    except urllib.error.URLError, TimeoutError, OSError:
        return None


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
    """Each ending's RDAP base URL (https only), from IANA's bootstrap file."""
    data = fetch_json(BOOTSTRAP_URL)
    servers: dict[str, str] = {}
    for tlds, urls in data["services"]:  # type: ignore[index]
        https = [u for u in urls if u.startswith("https://")]
        if https:
            base = https[0] if https[0].endswith("/") else f"{https[0]}/"
            servers.update(dict.fromkeys((t.lower() for t in tlds), base))
    return servers


def fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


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


def classify_rdap(code: int | None) -> str:
    if code == 200:  # noqa: PLR2004 (HTTP status)
        return REGISTERED
    if code == 404:  # noqa: PLR2004 (HTTP status)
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
            code, retry_after = answer if answer else (None, None)
            if code is not None and code != 429 and code < 500:  # noqa: PLR2004
                return classify_rdap(code)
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
