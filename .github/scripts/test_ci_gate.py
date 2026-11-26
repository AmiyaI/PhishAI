"""The ci-ok gate and the sharded frontend end to end jobs in ci.yml.

ci-ok is the one required check. It must fail when any job failed or was
cancelled, and also when a job that should have run was skipped: one that
always runs, or one whose component Detect changes selected. The frontend's
end to end suite runs as a shard matrix plus a report job, and together they
must run every Playwright test, once.

Run: pytest .github/scripts/test_ci_gate.py
"""

from __future__ import annotations

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SELECTED_STEP = "Require every selected job to have run and passed"
LINE = re.compile(r"^(?P<job>\S+) (?P<selector>always|\$\{\{ needs\.changes\.outputs\.(?P<component>\w+) \}\}) \$\{\{ needs\.(?P<needed>\S+)\.result \}\}$")
COMPONENT_IF = re.compile(r"needs\.changes\.outputs\.(\w+) == 'true'")


def _ci() -> dict:
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())


def _step(job: str, name: str) -> dict:
    (step,) = [s for s in _ci()["jobs"][job]["steps"] if s.get("name") == name]
    return step


def _gate_lines() -> list[re.Match[str]]:
    lines = [line for line in _step("ci-ok", SELECTED_STEP)["env"]["JOBS"].splitlines() if line.strip()]
    matches = [LINE.match(line) for line in lines]
    assert all(matches), f"a JOBS line is not 'job selector result': {lines}"
    return [m for m in matches if m]


def test_the_gate_lists_every_other_job_once_with_the_condition_it_runs_under() -> None:
    jobs = _ci()["jobs"]
    lines = _gate_lines()
    assert sorted(m["job"] for m in lines) == sorted(job for job in jobs if job != "ci-ok")
    for m in lines:
        job = jobs[m["job"]]
        assert m["needed"] == m["job"]
        components = COMPONENT_IF.findall(str(job.get("if") or ""))
        if m["selector"] == "always":
            assert "if" not in job, f"{m['job']} has a condition, so the gate must read its component"
        else:
            assert components == [m["component"]], f"{m['job']} runs on {components}, the gate reads {m['component']}"
            assert m["component"] in jobs["changes"]["outputs"]


def _gate(lines: str) -> subprocess.CompletedProcess[str]:
    script = _step("ci-ok", SELECTED_STEP)["run"]
    env = {**os.environ, "JOBS": textwrap.dedent(lines)}
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)


@pytest.mark.parametrize(
    "lines",
    [
        "changes always success\nfrontend true success\nfrontend-e2e true success\nsecrets always success\n",
        # Detect changes left the frontend out: its jobs skip.
        "changes always success\nfrontend false skipped\nfrontend-e2e false skipped\nfrontend-e2e-report false skipped\n",
        # Selected or not, a job that ran and passed passes.
        "backend false success\n",
    ],
)
def test_the_gate_passes_jobs_that_ran_or_were_left_out(lines: str) -> None:
    assert _gate(lines).returncode == 0


@pytest.mark.parametrize(
    "lines",
    [
        # The frontend changed but the shards skipped (a wrong condition, a matrix that never started).
        "changes always success\nfrontend true success\nfrontend-e2e true skipped\nfrontend-e2e-report true success\n",
        "frontend-e2e-report true skipped\n",
        # A job with no condition never skips.
        "secrets always skipped\n",
        "frontend true failure\n",
        "frontend-e2e true cancelled\n",
        "frontend false failure\n",
        # Detect changes failed, so there is no selection to read.
        "changes always failure\napi  skipped\n",
        "api  success\n",
    ],
)
def test_the_gate_fails_a_job_that_failed_or_skipped_while_selected(lines: str) -> None:
    result = _gate(lines)
    assert result.returncode == 1
    assert "::error::" in result.stdout


def test_ci_ok_needs_every_frontend_job() -> None:
    assert {"frontend", "frontend-e2e", "frontend-e2e-report"} <= set(_ci()["jobs"]["ci-ok"]["needs"])


def test_the_shards_are_numbered_one_to_the_matrix_size_and_run_the_documented_command() -> None:
    job = _ci()["jobs"]["frontend-e2e"]
    shards = job["strategy"]["matrix"]["shard"]
    assert shards == list(range(1, len(shards) + 1))
    assert set(job["strategy"]["matrix"]) == {"shard"}
    assert job["strategy"]["fail-fast"] is False
    step = _step("frontend-e2e", "End-to-end tests")
    assert step["run"] == "pnpm test:e2e"
    assert step["env"] == {"E2E_SHARD": "${{ matrix.shard }}/${{ strategy.job-total }}"}


def test_each_shard_uploads_its_blob_report_even_when_it_failed() -> None:
    step = _step("frontend-e2e", "Upload blob report")
    assert step["if"] == "${{ !cancelled() }}"
    assert step["with"]["name"] == "playwright-blob-${{ matrix.shard }}"
    assert step["with"]["path"] == "${{ github.workspace }}/frontend/blob-report/"


def test_the_report_job_merges_every_shard_checks_coverage_and_fails_with_any_shard() -> None:
    job = _ci()["jobs"]["frontend-e2e-report"]
    assert job["needs"] == ["changes", "frontend-e2e"]
    assert job["if"] == "${{ !cancelled() && needs.changes.outputs.frontend == 'true' }}"
    download = _step("frontend-e2e-report", "Download the shard reports")["with"]
    assert (download["pattern"], download["merge-multiple"]) == ("playwright-blob-*", True)
    names = [s.get("name") for s in job["steps"]]
    assert names.index("Merge the shard reports") < names.index("Upload Playwright report")
    assert names.index("List the suite") < names.index("Require every listed test to have run once")
    coverage = _step("frontend-e2e-report", "Require every listed test to have run once")["run"]
    assert "check_e2e_coverage.py" in coverage
    assert (REPO_ROOT / "frontend" / coverage.split()[1]).resolve() == REPO_ROOT / ".github" / "scripts" / "check_e2e_coverage.py"
    shards = _step("frontend-e2e-report", "Require every shard to pass")
    assert shards["if"] == "${{ !cancelled() }}"
    assert shards["env"] == {"SHARDS": "${{ needs.frontend-e2e.result }}"}
    for result, code in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)):
        run = subprocess.run(["bash", "-c", shards["run"]], env={**os.environ, "SHARDS": result}, capture_output=True, text=True)
        assert run.returncode == code, result


def test_every_job_has_a_time_limit_and_a_shard_fits_in_ten_minutes() -> None:
    jobs = _ci()["jobs"]
    assert all("timeout-minutes" in job for job in jobs.values())
    # A shard that needs longer means the suite outgrew the split: add a shard
    # rather than raise this limit.
    assert jobs["frontend-e2e"]["timeout-minutes"] <= 10
