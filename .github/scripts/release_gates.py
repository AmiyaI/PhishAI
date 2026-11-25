"""Release gates: a contract version that may reach a branch only once a precondition is met.

Some releases cannot be rolled back safely until an earlier one is live: contract 1.7.0
writes progression records that 1.6.0 refuses, so before 1.7.0 reaches `main` (production)
a 1.6.x compatibility release must be on `main` first (docs/architecture.md, Deploys and
versions). A gate in api/release-gates.json names the branch, the first contract version
it holds back and what must be true first. Until the owner records the release that meets
it (`metBy`: its contract version and its commit on that branch), any change headed to the
branch at that contract version or later fails here with what to do. CI runs this on every
pull request and push (its `ci-ok` gate needs it) and the deploy workflow runs it before it
deploys anything (infra/README.md, Release gates).

A recorded `metBy` is verified, not trusted: its commit must be on the branch already (an
ancestor of the branch's commit given) and carry a contract version below the gate's.

Usage (from the repository root, with the history fetched):

    python3 .github/scripts/release_gates.py --branch main --base <commit of main>

Standard library only, so it runs on a bare runner.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

GATES = Path("api/release-gates.json")
CONTRACT = Path("api/openapi.yaml")
_VERSION = re.compile(r"^info:\n(?:  .*\n)*?  version: ['\"]?(\d+)\.(\d+)\.(\d+)['\"]?$", re.MULTILINE)
_COMMIT = re.compile(r"^[0-9a-f]{40}$")

type Version = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Gate:
    id: str
    branch: str
    from_contract: Version
    requires: str
    met_by: dict[str, str] | None


def parse_version(text: str) -> Version:
    major, minor, patch = (int(p) for p in text.split("."))
    return major, minor, patch


def contract_version(openapi: str) -> Version:
    """The `info.version` of an OpenAPI document, read without a YAML parser."""
    found = _VERSION.search(openapi)
    if found is None:
        raise ValueError("api/openapi.yaml has no info.version")
    return int(found[1]), int(found[2]), int(found[3])


def load_gates(text: str) -> list[Gate]:
    return [
        Gate(
            id=g["id"],
            branch=g["branch"],
            from_contract=parse_version(g["fromContract"]),
            requires=g["requires"],
            met_by=g.get("metBy"),
        )
        for g in json.loads(text)["gates"]
    ]


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def _show(v: Version) -> str:
    return ".".join(str(p) for p in v)


def problems(repo: Path, branch: str, base: str) -> list[str]:
    """What stops the working tree's contract from reaching `branch`, whose commit is
    `base`; empty when nothing does."""
    version = contract_version((repo / CONTRACT).read_text())
    found: list[str] = []
    for gate in load_gates((repo / GATES).read_text()):
        if gate.branch != branch or version < gate.from_contract:
            continue
        held = (
            f"{CONTRACT} is {_show(version)}, and contract {_show(gate.from_contract)} or later"
            f" may reach {branch} only after this is true: {gate.requires}"
        )
        met = gate.met_by
        if met is None:
            found.append(
                f"release gate {gate.id}: {held} Once that release is on {branch}, record it in"
                f" {GATES} as metBy (its contract version and its commit on {branch});"
                " infra/README.md, Release gates."
            )
            continue
        commit, recorded = met.get("commit", ""), met.get("contract", "")
        if not _COMMIT.match(commit):
            found.append(f"release gate {gate.id}: metBy.commit must be a full commit id.")
            continue
        if _git(repo, "merge-base", "--is-ancestor", commit, base).returncode != 0:
            found.append(
                f"release gate {gate.id}: {held} The recorded commit {commit} is not on"
                f" {branch} (not an ancestor of {base}), so the release that meets it is not"
                " live there yet."
            )
            continue
        shown = _git(repo, "show", f"{commit}:{CONTRACT}")
        if shown.returncode != 0:
            found.append(f"release gate {gate.id}: {commit} has no {CONTRACT}.")
            continue
        at_commit = contract_version(shown.stdout)
        if at_commit >= gate.from_contract or _show(at_commit) != recorded:
            found.append(
                f"release gate {gate.id}: the recorded commit {commit} carries contract"
                f" {_show(at_commit)}, not the recorded {recorded or '(none)'} below"
                f" {_show(gate.from_contract)}."
            )
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--branch", required=True, help="the branch the change is headed to")
    parser.add_argument("--base", required=True, help="that branch's commit")
    parser.add_argument("--repo", type=Path, default=Path())
    args = parser.parse_args(argv)
    found = problems(args.repo, args.branch, args.base)
    for problem in found:
        sys.stdout.write(f"::error::{problem}\n")
    if not found:
        sys.stdout.write(f"No release gate holds back {args.branch}.\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
