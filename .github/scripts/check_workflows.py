"""Path checks on the GitHub Actions workflows that actionlint and zizmor do not make.

A `run` step runs in its job's default working directory, while the artifact
actions resolve a relative `path` against the workspace root. Mixing the two is
how a downloaded file ends up somewhere the next step never looks, and only a
real deploy would notice. So, for every workflow under .github/workflows:

1. Every `path` given to actions/upload-artifact or actions/download-artifact
   is absolute: it starts with `${{ github.workspace }}/` or
   `${{ runner.temp }}/`.
2. A `run` step after a download refers to the downloaded directory through
   the same absolute root (`$GITHUB_WORKSPACE/...` or `$RUNNER_TEMP/...`), or
   by a relative path that resolves to it from the step's working directory.
   A relative path that names the directory but resolves elsewhere is an
   error.
3. Every `working-directory` (workflow, job and step) is a directory in the
   repository, and every file named by `cache-dependency-path`,
   `cache-dependency-glob` or `package_json_file` exists.
4. A workflow's `ci-ok` job, the one required status check, needs every
   other job in the workflow and runs with `if: always()`. A job missing from
   its `needs` can fail without blocking a merge; without `always()` a failed
   job makes the gate skip, and a skipped required check counts as passing.

Run from the repository root: python .github/scripts/check_workflows.py
"""

from __future__ import annotations

import posixpath
import re
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ARTIFACT_ACTIONS = ("actions/upload-artifact@", "actions/download-artifact@")
# Expression root in a `with:` value -> how a shell step names the same place.
ABSOLUTE_ROOTS = {
    "${{ github.workspace }}": "$GITHUB_WORKSPACE",
    "${{ runner.temp }}": "$RUNNER_TEMP",
}
FILE_INPUTS = ("cache-dependency-path", "cache-dependency-glob", "package_json_file")
GATE_JOB = "ci-ok"
WORKSPACE = "$GITHUB_WORKSPACE"


@dataclass(frozen=True)
class Download:
    """A directory a download step fills, as a shell names it."""

    shell_path: str  # e.g. $RUNNER_TEMP/reviewed-plan

    @property
    def name(self) -> str:
        return posixpath.basename(self.shell_path.rstrip("/"))


def _steps(job: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    steps = job.get("steps") or []
    return [s for s in steps if isinstance(s, Mapping)]


def _working_directory(workflow: Mapping[str, Any], job: Mapping[str, Any], step: Mapping[str, Any]) -> str:
    for source in (step, (job.get("defaults") or {}).get("run") or {}, (workflow.get("defaults") or {}).get("run") or {}):
        value = source.get("working-directory")
        if value:
            return str(value)
    return "."


def _absolute_shell_path(value: str) -> str | None:
    """`${{ runner.temp }}/x` -> `$RUNNER_TEMP/x`; None when not absolute."""
    for expression, variable in ABSOLUTE_ROOTS.items():
        if value.startswith(expression + "/"):
            return variable + value[len(expression) :]
    return None


def _artifact_paths(step: Mapping[str, Any]) -> list[str]:
    raw = (step.get("with") or {}).get("path")
    if raw is None:
        return []
    return [line.strip() for line in str(raw).splitlines() if line.strip() and not line.strip().startswith("!")]


def _path_tokens(script: str) -> Iterator[str]:
    """Words in a shell script that look like paths (contain a slash)."""
    for token in re.split(r"""[\s'"`;|&<>()=]+""", script):
        if "/" in token and "://" not in token:
            yield token


def _resolves_to(token: str, working_directory: str, target: str) -> bool:
    """Whether a path token, read from the step's directory, names `target` or a file in it."""
    token = token.replace("${RUNNER_TEMP}", "$RUNNER_TEMP").replace("${GITHUB_WORKSPACE}", "$GITHUB_WORKSPACE")
    if token.startswith("$"):
        resolved = posixpath.normpath(token)
    else:
        resolved = posixpath.normpath(posixpath.join(WORKSPACE, working_directory, token))
    return resolved == target or resolved.startswith(target + "/")


def _gate_problems(workflow: Mapping[str, Any], name: str) -> list[str]:
    jobs = workflow.get("jobs") or {}
    gate = jobs.get(GATE_JOB)
    if not isinstance(gate, Mapping):
        return []
    where = f"{name}: job {GATE_JOB}"
    needs = gate.get("needs") or []
    needed = {needs} if isinstance(needs, str) else set(needs)
    found = [
        f"{where}: needs does not list {job_id!r}, so its result never gates a merge"
        for job_id in jobs
        if job_id != GATE_JOB and job_id not in needed
    ]
    if "always()" not in str(gate.get("if") or ""):
        found.append(f"{where}: runs only when every needed job succeeded; it needs if: always() so a failure fails it")
    return found


def problems_in(workflow: Mapping[str, Any], name: str, repo_root: Path) -> list[str]:
    found: list[str] = _gate_problems(workflow, name)
    for directory in [((workflow.get("defaults") or {}).get("run") or {}).get("working-directory")]:
        if directory and not (repo_root / str(directory)).is_dir():
            found.append(f"{name}: defaults.run.working-directory {directory!r} is not a directory in the repository")

    for job_id, job in (workflow.get("jobs") or {}).items():
        if not isinstance(job, Mapping):
            continue
        where = f"{name}: job {job_id}"
        default_directory = ((job.get("defaults") or {}).get("run") or {}).get("working-directory")
        if default_directory and not (repo_root / str(default_directory)).is_dir():
            found.append(f"{where}: defaults.run.working-directory {default_directory!r} is not a directory in the repository")

        downloads: list[Download] = []
        for index, step in enumerate(_steps(job), start=1):
            label = f"{where}, step {index} ({step.get('name') or step.get('uses') or 'run'})"
            uses = str(step.get("uses") or "")
            directory = step.get("working-directory")
            if directory and "${{" not in str(directory) and not (repo_root / str(directory)).is_dir():
                found.append(f"{label}: working-directory {directory!r} is not a directory in the repository")

            for key in FILE_INPUTS:
                value = (step.get("with") or {}).get(key)
                if value and "${{" not in str(value):
                    for entry in str(value).split():
                        if not any(c in entry for c in "*?[") and not (repo_root / entry).exists():
                            found.append(f"{label}: {key} {entry!r} does not exist")

            if uses.startswith(ARTIFACT_ACTIONS):
                for path in _artifact_paths(step):
                    shell_path = _absolute_shell_path(path)
                    if shell_path is None:
                        found.append(
                            f"{label}: artifact path {path!r} is relative; the artifact actions resolve it against the "
                            "workspace root, not the job's working directory. Start it with ${{ github.workspace }}/ "
                            "or ${{ runner.temp }}/."
                        )
                    elif uses.startswith("actions/download-artifact@"):
                        downloads.append(Download(shell_path=posixpath.normpath(shell_path)))

            script = step.get("run")
            if script and downloads:
                working_directory = _working_directory(workflow, job, step)
                for token in _path_tokens(str(script)):
                    for download in downloads:
                        names_it = re.search(rf"(^|/){re.escape(download.name)}(/|$)", token)
                        if names_it and not _resolves_to(token, working_directory, download.shell_path):
                            found.append(
                                f"{label}: {token!r} names the downloaded {download.name!r} directory but, from "
                                f"working directory {working_directory!r}, does not resolve to {download.shell_path}"
                            )
    return found


def load(path: Path) -> Mapping[str, Any]:
    document = yaml.safe_load(path.read_text())
    if not isinstance(document, Mapping):
        raise ValueError(f"{path} is not a workflow")
    return document


def main(repo_root: Path) -> int:
    workflows = sorted((repo_root / ".github" / "workflows").glob("*.y*ml"))
    if not workflows:
        print("no workflows found", file=sys.stderr)
        return 1
    found = [p for w in workflows for p in problems_in(load(w), w.relative_to(repo_root).as_posix(), repo_root)]
    for problem in found:
        print(f"::error::{problem}")
    print(f"checked {len(workflows)} workflows: {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
