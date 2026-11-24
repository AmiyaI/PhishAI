"""Look up the attacker domains the generator can construct in public DNS.

A scenario must never present a real third party's domain as an attacker's
(phishai.domain.lookalikes). This draws a large seeded sample of every technique's output
for every company and channel, adds the fictional hosting services and the demo pool's
hand written hosts, and asks public DNS about each registrable domain. A name that
resolves (status NOERROR) is registered to someone; NXDOMAIN means no delegation, which
almost always means unregistered (a registered domain with no name servers also answers
NXDOMAIN, which this check cannot see). Anything else (SERVFAIL, a timeout) is reported as
unknown and fails the run, so a broken resolver never passes for a clean result.

Free: only DNS queries through `dig` (the system resolver). No AWS call, no paid service.
Run it before each release and fix what it reports:

    uv run python scripts/check_attacker_domains.py [--per-cell 10] [--seed 0] [--write]

--write adds every registered domain found to src/phishai/data/registered_attacker_domains.txt,
which construction and check_attacker_host then refuse. It exits 1 while a registered or
unknown domain is not on that list.
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
from pathlib import Path
from random import Random

from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.demo import load_demo_pool
from phishai.domain.generation import check_safe_content
from phishai.domain.lookalikes import (
    HOSTING_PLATFORMS,
    TECHNIQUE_WEIGHTS,
    Technique,
    draw_lookalike,
    organization_of,
    registered_domains,
)
from phishai.domain.models import Verdict
from phishai.domain.organizations import ORGANIZATIONS

REGISTERED, FREE, UNKNOWN = "registered", "free", "unknown"
_STATUS = re.compile(r"status: ([A-Z]+)")
LIST_PATH = Path(str(files("phishai.data").joinpath("registered_attacker_domains.txt")))

Lookup = Callable[[str], str]


def constructed(per_cell: int, seed: int) -> dict[str, set[Technique]]:
    """Every registrable domain in `per_cell` draws per company, channel and technique,
    with the techniques that produced it."""
    rng = Random(seed)  # noqa: S311 (a seeded sample makes a run reproducible)
    found: dict[str, set[Technique]] = {}
    for org in ORGANIZATIONS:
        for channel, weights in TECHNIQUE_WEIGHTS.items():
            for technique in weights:
                for _ in range(per_cell):
                    lookalike = draw_lookalike(org, channel, rng, technique=technique)
                    for host in lookalike.hosts:
                        registrable = registrable_domain(host)
                        if registrable is not None:
                            found.setdefault(registrable, set()).add(lookalike.technique)
    return found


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


def dig(domain: str) -> str:
    """The DNS status of a name server query for the domain: REGISTERED, FREE or UNKNOWN."""
    ascii_name = parse_url(domain).host or domain
    try:
        result = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
            ["dig", "+noall", "+comments", "+time=3", "+tries=2", "NS", ascii_name],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return UNKNOWN
    return classify(result.stdout)


def classify(dig_output: str) -> str:
    match = _STATUS.search(dig_output)
    status = match.group(1) if match else None
    if status == "NOERROR":
        return REGISTERED
    if status == "NXDOMAIN":
        return FREE
    return UNKNOWN


def check(domains: Iterable[str], lookup: Lookup = dig, workers: int = 24) -> dict[str, str]:
    names = sorted(set(domains))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip(names, pool.map(lookup, names), strict=True))


def write_list(found: Iterable[str], path: Path) -> list[str]:
    """Append the domains not on the list yet; return those added."""
    known = registered_domains()
    added = sorted(set(found) - known)
    if added:
        with path.open("a", encoding="utf-8") as handle:
            handle.writelines(f"{domain}\n" for domain in added)
    return added


def main(argv: list[str], lookup: Lookup = dig) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--per-cell", type=int, default=10, help="draws per company, channel "
                        "and technique (default 10)")  # fmt: skip
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--write", action="store_true", help="add registered domains to the list")
    args = parser.parse_args(argv)

    sample = constructed(args.per_cell, args.seed)
    groups: dict[str, set[str]] = {}
    for domain, techniques in sample.items():
        for technique in techniques:
            groups.setdefault(technique.value, set()).add(domain)
    groups["hosting service"] = set(HOSTING_PLATFORMS)
    groups["demo pool"] = demo_hosts()
    statuses = check(set().union(*groups.values()), lookup)

    listed = registered_domains()
    out = [f"{len(statuses)} distinct registrable domains looked up"]
    for name, domains in sorted(groups.items()):
        taken = sorted(d for d in domains if statuses[d] == REGISTERED)
        unclear = sorted(d for d in domains if statuses[d] == UNKNOWN)
        out.append(f"  {name}: {len(domains)} domains, {len(taken)} registered, "
                   f"{len(unclear)} unknown")  # fmt: skip
        out += [f"    registered: {d}{' (listed)' if d in listed else ''}" for d in taken]
        out += [f"    unknown: {d}" for d in unclear]
    registered = {d for d, s in statuses.items() if s == REGISTERED}
    unknown = {d for d, s in statuses.items() if s == UNKNOWN}
    if args.write:
        out += [f"added to {LIST_PATH.name}: {d}" for d in write_list(registered, LIST_PATH)]
        listed |= registered
    unlisted = (registered | unknown) - listed
    if unlisted:
        out.append(f"{len(unlisted)} registered or unknown domains are not on the list")
    sys.stdout.write("\n".join(out) + "\n")
    return 1 if unlisted else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
