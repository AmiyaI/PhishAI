"""The guides check in CI: its own job, its triggers, and its place in the ci-ok gate.

Run: pytest .github/scripts/test_ci_docs_job.py
"""

from __future__ import annotations

import json
import re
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
    assert set(prefixes) == {"amplify.yml", "customHttp.yml", "infra/", "api/", "frontend/public/voiceovers/"}


# Files outside a job's own folder that its tests read. A change to one of them alone must
# run that job, or a weakened file passes CI with the test that would catch it skipped
# (third review: a fixture-only change to api/compatibility/ skipped the backend's checks
# of it). The guides are left out on purpose: the workflows job is never triggered by them
# (above), and the docs job checks them.
READS = {
    "backend": [
        "api/openapi.yaml",  # tests/contract
        "api/release-gates.json",  # tests/unit/test_compatibility_probe.py
        "api/compatibility/progression-1.7.0.json",  # the same
        "api/compatibility/future-records.json",  # the same
        "api/compatibility/stored-schema.json",  # the same, and tests/unit/test_stored_schema.py
        ".github/scripts/compat_probe.py",  # the same, run with real pydantic models
        "infra/function-contract.json",  # tests/contract/test_function_contract.py
        "frontend/public/voiceovers/demo-voice-01.mp3",  # tests/unit/test_demo_audio.py
        "frontend/src/features/check/data/rules.json",  # tests/unit/test_link_checker_parity.py
        "frontend/src/features/check/data/publicSuffixes.json",  # the same
        "infra/README.md",  # tests/unit/test_waitlist_retention.py
        ".github/scripts/release_gates.py",  # tests/unit/test_stored_schema.py
        "api/CHANGELOG.md",  # tests/contract/test_contract.py
    ],
    "frontend": [
        "api/openapi.yaml",
        "backend/src/phishai/data/demo_scenarios.json",
        "backend/tests/fixtures/generated_scenarios.json",
        "backend/tests/fixtures/organizations.json",
    ],
    "workflows": [
        "amplify.yml",
        "customHttp.yml",
        "infra/README.md",
        "api/openapi.yaml",  # test_runbook.py
        "api/release-gates.json",  # test_release_gates.py
        "api/compatibility/progression-1.7.0.json",  # the same
        "api/compatibility/future-records.json",  # the same
        "api/compatibility/stored-schema.json",  # the same
        "frontend/public/voiceovers/demo-voice-01.mp3",  # test_runbook.py
    ],
}


def _triggers(name: str) -> tuple[str, ...]:
    _, own, prefixes = _components()[name]
    return (own, *prefixes)


# How the frontend's sources name something outside frontend/: a relative path that climbs
# out of the folder (in `new URL(...)`, an `import` or a `from`), whole or up to the first
# `${...}`; and a helper called `read` given a path from the repository root.
_RELATIVE = re.compile(r"""(?:new URL\(|from|import\()\s*['"`]((?:\.\./)+[^'"`$]*)""")
_READ_HELPER = re.compile(r"""\bread\(\s*['"]([^'"]+)['"]""")
_FRONTEND_SOURCES = (".ts", ".tsx", ".js", ".mjs", ".cjs")
_NOT_SOURCES = {"node_modules", "dist", "docs", "public", "test-results", "playwright-report", "blob-report"}


def _frontend_reads() -> dict[str, str]:
    """What the frontend's sources open outside frontend/, as paths from the repository root
    (a folder ends with a slash: a path with a variable part names the folder it starts in),
    each with one place that opens it."""
    frontend = REPO_ROOT / "frontend"
    found: dict[str, str] = {}
    for source in sorted(frontend.rglob("*")):
        relative = source.relative_to(frontend)
        if source.suffix not in _FRONTEND_SOURCES or not source.is_file():
            continue
        if any(part in _NOT_SOURCES or part.startswith(".") for part in relative.parts):
            continue
        text = source.read_text()
        where = str(source.relative_to(REPO_ROOT))
        for match in _RELATIVE.finditer(text):
            written = match.group(1)
            target = (source.parent / written).resolve()
            if target == frontend or frontend in target.parents:
                continue
            if target == REPO_ROOT:
                continue  # the root itself: the files are named through the `read` helper or a second URL
            path = str(target.relative_to(REPO_ROOT))
            whole = text[match.end()] in "'\"`"  # the literal ended, so it names one file or folder
            found.setdefault(path if whole and target.is_file() else f"{path}/" if target.is_dir() else path, where)
        if re.search(r"\bfunction read\(|\bconst read\b", text):
            for match in _READ_HELPER.finditer(text):
                path = match.group(1)
                # A helper of the same name that reads something else (a theme by its name) names no path.
                if ("/" in path or "." in path) and not path.startswith("frontend/"):
                    found.setdefault(path, where)
    return found


def test_every_file_the_frontend_s_sources_read_triggers_the_frontend_job() -> None:
    """Read from the frontend's own sources, so a new read outside its folder is covered the
    day it is written: the landing page's figure is derived from the pretext library, the
    library grew, and the change merged without the frontend job that would have failed.
    The forms found are those above; a path put together another way is not seen."""
    reads = _frontend_reads()
    # The scan finds each form it was written for.
    for known in (
        "backend/src/phishai/domain/pretext_library.py",  # read('...')
        "docs/progression.md",  # read('...')
        "backend/src/phishai/domain/progression/rounds.py",  # new URL('../../...')
        "infra/hosting.tf",  # new URL('../../...')
        "SECURITY.md",  # new URL('../../...')
        "backend/tests/fixtures/organizations.json",  # import ... from '../../../...'
        "backend/",  # new URL(`../../backend/${path}`): a folder, its files named by a variable
    ):
        assert known in reads, (known, sorted(reads))
    triggers = _triggers("frontend")
    missing = {path: where for path, where in reads.items() if not (REPO_ROOT / path).exists()}
    assert missing == {}, "a frontend source names a path that is not there"
    uncovered = {}
    for path, where in reads.items():
        if path == "backend/":
            continue  # e2e/support.ts: its callers' folders are held below
        if not any(path.startswith(trigger) for trigger in triggers):
            uncovered[path] = where
    assert uncovered == {}
    # e2e/support.ts reads `backend/${path}` with paths under these two folders, which are triggers whole.
    support = (REPO_ROOT / "frontend" / "e2e" / "support.ts").read_text()
    named = set(re.findall(r"backendJson\(\s*'([^']+)'", support))
    assert named, "e2e/support.ts no longer reads the backend's files this way"
    assert all(any(f"backend/{path}".startswith(trigger) for trigger in triggers) for path in named), named
    # scripts/hosting.ts names these two from the repository root.
    assert {"amplify.yml", "customHttp.yml"} <= set(triggers)


@pytest.mark.parametrize(("job", "path"), [(j, p) for j, paths in READS.items() for p in paths])
def test_a_file_a_job_s_tests_read_triggers_that_job(job: str, path: str) -> None:
    assert (REPO_ROOT / path).exists(), path
    assert any(path.startswith(t) for t in _triggers(job)), f"{path} does not trigger {job}"


def test_all_the_release_gate_s_evidence_triggers_the_jobs_that_test_it() -> None:
    """Every file the compatibility evidence depends on, read from the gate file itself (so a
    new probe or records file is covered the day it is named), and every file under
    api/compatibility/, runs the backend (which builds and checks the records) and the
    workflows suite (which checks the gate)."""
    gates = json.loads((REPO_ROOT / "api" / "release-gates.json").read_text())["gates"]
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "api/compatibility"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    # What the backend's tests read; the workflows suite also tests the gate script itself.
    evidence = {"api/release-gates.json", ".github/scripts/compat_probe.py", *tracked}
    evidence |= {g["probe"] for g in gates if "probe" in g}
    assert "api/compatibility/progression-1.7.0.json" in evidence
    for job, paths in (("backend", evidence), ("workflows", evidence | {".github/scripts/release_gates.py"})):
        uncovered = sorted(p for p in paths if not any(p.startswith(t) for t in _triggers(job)))
        assert uncovered == [], (job, uncovered)


@pytest.mark.parametrize("changed", ["api/compatibility/progression-1.7.0.json", "api/release-gates.json"])
def test_a_change_to_the_compatibility_evidence_alone_runs_the_backend_and_the_workflows_suite(tmp_path: Path, changed: str) -> None:
    result = _detect(tmp_path, changed)
    assert (result["backend"], result["workflows"]) == ("true", "true")


def test_a_change_to_the_probe_alone_runs_the_backend(tmp_path: Path) -> None:
    assert _detect(tmp_path, ".github/scripts/compat_probe.py")["backend"] == "true"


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
