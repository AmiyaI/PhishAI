"""The guides check in CI: its own job, its triggers, and its place in the ci-ok gate.

Run: pytest .github/scripts/test_ci_docs_job.py
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml

import check_workflows

REPO_ROOT = Path(__file__).resolve().parents[2]
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]


def _ci() -> dict:
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())


def _step(job: str, name: str) -> dict:
    (step,) = [s for s in _ci()["jobs"][job]["steps"] if s.get("name") == name]
    return step


def _components() -> dict[str, tuple[str, str, list[str]]]:
    """name -> (marker, own folder, trigger prefixes), from the detect step's COMPONENTS list."""
    script = _step("changes", "Detect changed components")["run"]
    block = script.split("<<'COMPONENTS'\n", 1)[1].split("COMPONENTS", 1)[0]
    found = {}
    for line in block.splitlines():
        if line.strip():
            name, marker, own, prefixes = line.strip().split("|")
            found[name] = (marker, own, prefixes.split())
    return found


def test_the_guides_check_is_its_own_job_behind_the_detect_job() -> None:
    job = _ci()["jobs"]["docs"]
    assert job["needs"] == "changes"
    assert job["if"] == "needs.changes.outputs.docs == 'true'"
    assert _ci()["jobs"]["changes"]["outputs"]["docs"] == "${{ steps.detect.outputs.docs }}"
    runs = "\n".join(str(s.get("run") or "") for s in job["steps"])
    assert ".github/scripts/check_docs.py" in runs
    assert ".github/scripts/test_check_docs.py" in runs


def test_ci_ok_waits_for_the_guides_job_and_the_real_workflow_passes_the_gate_check() -> None:
    assert "docs" in _ci()["jobs"]["ci-ok"]["needs"]
    assert check_workflows._gate_problems(_ci(), "ci.yml") == []


def test_the_workflows_job_is_not_triggered_by_the_guides() -> None:
    _, _, prefixes = _components()["workflows"]
    assert set(prefixes) == {"amplify.yml", "customHttp.yml", "infra/"}


def test_the_guides_check_is_triggered_by_everything_the_guides_name() -> None:
    marker, own, prefixes = _components()["docs"]
    assert marker == own == ".github/scripts/check_docs.py"
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    triggers = (own, *prefixes)

    def covered(path: str) -> bool:
        return any(path.startswith(prefix) for prefix in triggers)

    # Every Markdown file is link checked, and these files are named by the guides.
    uncovered = [p for p in tracked if (p.endswith(".md") or p in {"LICENSE", ".gitignore", ".gitleaks.toml"}) and not covered(p)]
    assert uncovered == []
    # Every folder the commands and paths in the guides name.
    for path in ("backend/x", "frontend/x", "infra/x", "api/x", "docs/x", ".github/workflows/ci.yml", ".github/scripts/test_check_docs.py", "amplify.yml", "customHttp.yml"):
        assert covered(path), path


def _detect(tmp_path: Path, changed: str) -> dict[str, str]:
    """Run the detect step's script in a repository where `changed` is the only change."""
    script = _step("changes", "Detect changed components")["run"]
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> str:
        return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    markers = [
        "backend/uv.lock",
        "frontend/pnpm-lock.yaml",
        "infra/versions.tf",
        "api/openapi.yaml",
        ".github/workflows/ci.yml",
        ".github/scripts/check_docs.py",
        "README.md",
        "LICENSE",
        ".gitignore",
        ".gitleaks.toml",
    ]
    for name in markers:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("a\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    base = git("rev-parse", "HEAD")
    target = repo / changed
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("b\n")
    git("add", "-A")
    git("commit", "-q", "-m", "change")
    head = git("rev-parse", "HEAD")
    output = tmp_path / "out"
    env = {
        **os.environ,
        "EVENT_NAME": "pull_request",
        "PR_BASE_SHA": base,
        "PR_HEAD_SHA": head,
        "PUSH_BEFORE": "",
        "PUSH_AFTER": "",
        "GITHUB_OUTPUT": str(output),
    }
    subprocess.run(["bash", "-c", script], cwd=repo, env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


@pytest.mark.parametrize("changed", ["LICENSE", ".gitignore", ".gitleaks.toml", "README.md", "docs/a.md", ".claude/agents/r.md"])
def test_a_change_to_a_file_the_guides_rely_on_runs_only_the_guides_check(tmp_path: Path, changed: str) -> None:
    result = _detect(tmp_path, changed)
    assert result["docs"] == "true"
    assert {k: v for k, v in result.items() if k != "docs"} == {k: "false" for k in result if k != "docs"}


def test_a_frontend_change_runs_the_guides_check_but_not_the_workflow_suite(tmp_path: Path) -> None:
    result = _detect(tmp_path, "frontend/src/a.ts")
    assert (result["docs"], result["frontend"], result["workflows"]) == ("true", "true", "false")


def test_a_change_nothing_names_runs_no_guides_check(tmp_path: Path) -> None:
    assert _detect(tmp_path, "notes.txt")["docs"] == "false"


def _gate(results: str) -> int:
    script = _step("ci-ok", "Require every needed job to pass or skip")["run"]
    env = {**os.environ, "RESULTS": results}
    return subprocess.run(["bash", "-c", textwrap.dedent(script)], env=env, capture_output=True, text=True).returncode


@pytest.mark.parametrize("results", ["success skipped skipped", "skipped skipped skipped", "success success success"])
def test_ci_ok_passes_a_skipped_guides_job(results: str) -> None:
    assert _gate(results) == 0


@pytest.mark.parametrize("results", ["success failure skipped", "skipped cancelled success", "failure"])
def test_ci_ok_fails_when_any_job_failed_or_was_cancelled(results: str) -> None:
    assert _gate(results) == 1
