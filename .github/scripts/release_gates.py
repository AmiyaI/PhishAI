"""Release gates: a contract version that may reach a branch only once a precondition is met.

A rollback hands the records a release stored to the release before it, so a release that
stores something new may reach `main` (production) only when the release it would roll
back to reads every record it stores and writes it back whole (docs/architecture.md,
Stored records). A gate in api/release-gates.json names the branch, the first contract
version it holds back (`fromContract`) and what must be true (`requires`); CI runs this on
every pull request and push (its `ci-ok` gate needs it) and the deploy workflow runs it
before it deploys anything (infra/README.md, Release gates).

A gate with a probe (`probe`: a records file, or a directory of them, api/compatibility/)
is checked by what the release a rollback returns to does, not by its version label: that
release's own backend, with its locked dependencies, must read every record of the change
under test, knowing every field the change can store (two steps: a release that stores
something new reaches the branch only after one that knows it), and write it back whole
(.github/scripts/compat_probe.py). The dependencies are installed as the Lambda package's
are (backend/scripts/build_lambda.sh): exported from the release's own uv.lock, hash
checked, binary wheels only, into a fresh environment; the release's own source is put on
the path, never built.
That release is the branch's commit before the change (`--base` for a pull request; its
first parent when `--base` is the change itself, as in the deploy run), and also `metBy`
when the owner records one: the release prod serves, when that is not the branch's
previous commit (after a rollback, or a deploy that did not finish). When no release of
the backend has reached the branch yet there is nothing to roll back to, and the change's
own backend must pass instead, so that it is a release a later one can roll back to. What
this cannot see is which release is deployed and serving: the operator confirms that
(infra/README.md, Release gates).

A gate without a probe, or one that names an exact compatibility version
(`compatibilityContract`), is met only by a recorded `metBy` below `fromContract` that is
on the branch, carries that version and passes the probe, as before.

Usage (from the repository root, with the history fetched):

    python3 .github/scripts/release_gates.py --branch main --base <commit of main>

Standard library only, so it runs on a bare runner.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

GATES = Path("api/release-gates.json")
CONTRACT = Path("api/openapi.yaml")
PROBE = Path(".github/scripts/compat_probe.py")
PROBE_SECONDS = 600  # each step: installing the release's locked dependencies, then the probe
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
    compatibility_contract: Version | None = None  # the exact version that meets it
    probe: Path | None = None  # stored records (a file, or a directory of them) kept whole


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
            compatibility_contract=parse_version(g["compatibilityContract"]) if "compatibilityContract" in g else None,
            probe=Path(g["probe"]) if "probe" in g else None,
        )
        for g in json.loads(text)["gates"]
    ]


def records_files(repo: Path, probe: Path) -> list[Path]:
    """The records files a probe names: the file, or every JSON file in the directory."""
    path = repo / probe
    return sorted(path.glob("*.json")) if path.is_dir() else [path]


# The Python environment of a release's own backend (its locked runtime dependencies), as
# the command that runs a script in it.
type PythonIn = Callable[[Path], list[str]]


class ProbeSetupError(Exception):
    """The release's environment could not be set up: the gate fails closed."""


def _setup(command: list[str], cwd: Path) -> None:
    ran = subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd, timeout=PROBE_SECONDS)
    if ran.returncode != 0:
        last = (ran.stderr.strip().splitlines() or [""])[-1]
        raise ProbeSetupError(f"{' '.join(command[:3])} failed (exit {ran.returncode}): {last}")


def release_python(backend: Path) -> list[str]:
    """A fresh environment holding the release's locked runtime dependencies (no dev group,
    not the project itself: the probe imports it from source), installed as the Lambda
    package's are: exported from its uv.lock, hash checked, binary wheels only, no
    dependency resolution. The Python is the one its pyproject.toml requires."""
    work = backend.parent
    requirements = work / "probe-requirements.txt"
    environment = work / "probe-environment"
    requires = tomllib.loads((backend / "pyproject.toml").read_text())["project"]["requires-python"]
    _setup(
        [
            "uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--format", "requirements.txt",
            "--project", str(backend), "--output-file", str(requirements), "--quiet",
        ],
        work,
    )
    _setup(["uv", "venv", "--quiet", "--no-project", "--python", requires, str(environment)], work)
    python = environment / "bin" / "python"
    _setup(
        [
            "uv", "pip", "install", "--quiet", "--python", str(python), "--require-hashes",
            "--no-deps", "--only-binary", ":all:", "--requirement", str(requirements),
        ],
        work,
    )
    return [str(python), "-I"]


def run_probe(repo: Path, commit: str, records: Sequence[Path], python_in: PythonIn = release_python) -> list[str]:
    """What the compatibility probe found running the commit's own backend against the
    records files (empty when every record is read and written back whole)."""
    archive = _git_bytes(repo, "archive", "--format=tar", commit, "backend")
    if archive is None:
        return [f"{commit} has no backend/ to probe."]
    if not records:
        return ["the probe names no records files."]
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(tmp, filter="data")
        backend = Path(tmp) / "backend"
        files = [str((repo / r).resolve()) for r in records]
        try:
            command = [*python_in(backend), str((repo / PROBE).resolve()), "--src", str(backend / "src"), *files]
            ran = subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp, timeout=PROBE_SECONDS)
        except FileNotFoundError as error:
            return [f"the compatibility probe needs {error.filename or 'uv'}, which is not installed."]
        except subprocess.TimeoutExpired:
            return [f"the compatibility probe did not finish in {PROBE_SECONDS} s."]
        except ProbeSetupError as error:
            return [f"the compatibility probe could not set up {commit}'s backend: {error}"]
    if ran.returncode == 0:
        return []
    lines = ran.stdout.strip().splitlines() or [f"exit {ran.returncode}: " + (ran.stderr.strip().splitlines() or [""])[-1]]
    return [f"the compatibility probe failed against {commit}: {line}" for line in lines]


def _git_bytes(repo: Path, *args: str) -> bytes | None:
    ran = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    return ran.stdout if ran.returncode == 0 else None


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def _commit(repo: Path, revision: str) -> str | None:
    ran = _git(repo, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
    return ran.stdout.strip() if ran.returncode == 0 else None


def previous_release(repo: Path, base: str) -> str | None:
    """The branch's commit before the change under test (HEAD): `base` itself for a pull
    request, whose base is the branch; its first parent when `base` is the change, as in
    the deploy run of a push; None when the branch had no commit before it."""
    head, at = _commit(repo, "HEAD"), _commit(repo, base)
    if at is None or at != head:
        return at
    return _commit(repo, f"{at}^1")


def _has_backend(repo: Path, commit: str | None) -> bool:
    return commit is not None and _git(repo, "cat-file", "-e", f"{commit}:backend").returncode == 0


def _show(v: Version) -> str:
    return ".".join(str(p) for p in v)


def _recorded(repo: Path, gate: Gate, base: str, held: str) -> tuple[str | None, list[str]]:
    """The recorded `metBy` commit, once it is verified as far as history can verify it,
    or what is wrong with the record."""
    met = gate.met_by or {}
    commit, recorded = met.get("commit", ""), met.get("contract", "")
    if not _COMMIT.match(commit):
        return None, [f"release gate {gate.id}: metBy.commit must be a full commit id."]
    if _git(repo, "merge-base", "--is-ancestor", commit, base).returncode != 0:
        return None, [
            f"release gate {gate.id}: {held} The recorded commit {commit} is not on"
            f" {gate.branch} (not an ancestor of {base}), so the release that meets it is not"
            " live there yet."
        ]
    shown = _git(repo, "show", f"{commit}:{CONTRACT}")
    if shown.returncode != 0:
        return None, [f"release gate {gate.id}: {commit} has no {CONTRACT}."]
    at_commit = contract_version(shown.stdout)
    exact = gate.compatibility_contract
    # A probe gate's record is the release prod serves, at any version: the probe is the
    # evidence. Any other record is a release below the gate's first version.
    below = (gate.probe is not None and exact is None) or at_commit < gate.from_contract
    if not below or _show(at_commit) != recorded:
        return None, [
            f"release gate {gate.id}: the recorded commit {commit} carries contract"
            f" {_show(at_commit)}, not the recorded {recorded or '(none)'}"
            + ("." if gate.probe is not None and exact is None else f" below {_show(gate.from_contract)}.")
        ]
    if exact is not None and at_commit != exact:
        return None, [
            f"release gate {gate.id}: the recorded commit {commit} carries contract"
            f" {_show(at_commit)}, not the compatibility release {_show(exact)} the gate"
            " waits for."
        ]
    return commit, []


def _probe_gate(repo: Path, gate: Gate, base: str, held: str, python_in: PythonIn) -> list[str]:
    """A probe gate: the releases a rollback can return to keep every record whole."""
    assert gate.probe is not None
    files = records_files(repo, gate.probe)
    previous = previous_release(repo, base)
    targets: list[str] = []
    found: list[str] = []
    if gate.met_by is not None:
        commit, found = _recorded(repo, gate, base, held)
        if commit is None:
            return found
        targets.append(commit)
    if _has_backend(repo, previous):
        assert previous is not None
        targets.insert(0, previous)
    elif not targets:
        # No release of the backend is on the branch: there is nothing to roll back to, and
        # this change is what the next one rolls back to, so it must keep the records itself.
        targets.append("HEAD")
    for commit in dict.fromkeys(targets):
        found += [f"release gate {gate.id}: {held} {p}" for p in run_probe(repo, commit, files, python_in)]
    return found


def problems(repo: Path, branch: str, base: str, python_in: PythonIn = release_python) -> list[str]:
    """What stops the working tree's contract from reaching `branch`, whose commit is
    `base`; empty when nothing does. `python_in` is how the probe runs a release's own
    backend."""
    version = contract_version((repo / CONTRACT).read_text())
    found: list[str] = []
    for gate in load_gates((repo / GATES).read_text()):
        if gate.branch != branch or version < gate.from_contract:
            continue
        held = (
            f"{CONTRACT} is {_show(version)}, and contract {_show(gate.from_contract)} or later"
            f" may reach {branch} only after this is true: {gate.requires}"
        )
        if gate.probe is not None and gate.compatibility_contract is None:
            found += _probe_gate(repo, gate, base, held, python_in)
            continue
        if gate.met_by is None:
            found.append(
                f"release gate {gate.id}: {held} Once that release is on {branch}, record it in"
                f" {GATES} as metBy (its contract version and its commit on {branch});"
                " infra/README.md, Release gates."
            )
            continue
        commit, wrong = _recorded(repo, gate, base, held)
        found += wrong
        if commit is not None and gate.probe is not None:
            found += [
                f"release gate {gate.id}: {p}"
                for p in run_probe(repo, commit, records_files(repo, gate.probe), python_in)
            ]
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
