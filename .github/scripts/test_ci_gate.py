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
    # A re-run of one shard uploads the same name into the same run again.
    assert step["with"]["overwrite"] is True


def test_each_shard_writes_its_own_listing_into_its_artifact_after_the_tests() -> None:
    names = [s.get("name") for s in _ci()["jobs"]["frontend-e2e"]["steps"]]
    assert names.index("End-to-end tests") < names.index("List this shard") < names.index("Upload blob report")
    step = _step("frontend-e2e", "List this shard")
    assert step["if"] == "${{ !cancelled() }}"
    assert step["env"] == {
        "E2E_SHARD": _step("frontend-e2e", "End-to-end tests")["env"]["E2E_SHARD"],
        "PLAYWRIGHT_JSON_OUTPUT_NAME": "${{ github.workspace }}/frontend/blob-report/listed.json",
    }
    assert step["run"].startswith("pnpm exec playwright test --list --reporter=json")


def test_the_report_job_checks_every_shard_and_the_skips_and_fails_with_any_shard() -> None:
    job = _ci()["jobs"]["frontend-e2e-report"]
    assert job["needs"] == ["changes", "frontend-e2e"]
    assert job["if"] == "${{ !cancelled() && needs.changes.outputs.frontend == 'true' }}"
    download = _step("frontend-e2e-report", "Download the shard reports")["with"]
    # One folder per shard, so each receipt stays with its report.
    assert download == {"pattern": "playwright-blob-*", "path": "${{ runner.temp }}/shards"}
    names = [s.get("name") for s in job["steps"]]
    check = "Check every shard reported and every listed test ran or skipped as expected"
    assert names.index("Merge each shard's report alone") < names.index("Merge the shard reports") < names.index(check)
    assert names.index("List the suite") < names.index(check) < names.index("Upload Playwright report")
    coverage = _step("frontend-e2e-report", check)["run"]
    words = coverage.split()
    assert (REPO_ROOT / "frontend" / words[1]).resolve() == REPO_ROOT / ".github" / "scripts" / "check_e2e_coverage.py"
    assert words[2] == "check"
    assert words[words.index("--shards") + 1] == '"$RUNNER_TEMP/shards"'
    expected_skips = words[words.index("--expected-skips") + 1]
    assert (REPO_ROOT / "frontend" / expected_skips).is_file()
    upload = _step("frontend-e2e-report", "Upload Playwright report")
    assert upload["if"] == "${{ !cancelled() }}"
    assert upload["with"]["overwrite"] is True
    shards = _step("frontend-e2e-report", "Require every shard to pass")
    assert shards["if"] == "${{ !cancelled() }}"
    assert shards["env"] == {"SHARDS": "${{ needs.frontend-e2e.result }}"}
    for result, code in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)):
        run = subprocess.run(["bash", "-c", shards["run"]], env={**os.environ, "SHARDS": result}, capture_output=True, text=True)
        assert run.returncode == code, result


def test_every_job_has_a_time_limit_and_a_shard_fits_in_fifteen_minutes() -> None:
    jobs = _ci()["jobs"]
    assert all("timeout-minutes" in job for job in jobs.values())
    # Measured: 4.0 to 6.0 minutes a shard, about 1.5 of them setup (runs
    # 45738089798 and 45739133211, 954 tests over 4 shards). 15 leaves room for
    # a retry or a slow runner. A shard that needs longer means the suite
    # outgrew the split: add a shard rather than raise this ceiling.
    assert jobs["frontend-e2e"]["timeout-minutes"] <= 15


def test_the_browser_install_is_bounded_retried_once_and_still_fails_the_shard() -> None:
    """A hung download is stopped and tried once more; when the browsers cannot be
    installed the step, and so the shard and ci-ok, still fail."""
    step = _step("frontend-e2e", "Install Playwright browsers")
    assert "continue-on-error" not in step
    # The only commands allowed to fail are the clean up between attempts.
    forgiven = [line.strip() for line in step["run"].splitlines() if "|| true" in line]
    assert forgiven == [
        "sudo pkill -KILL -x apt-get || true",
        "sudo pkill -KILL -x dpkg || true",
        "sudo timeout -k 5 30 env DEBIAN_FRONTEND=noninteractive dpkg --configure -a || true",
        'echo "http://archive.ubuntu.com/ubuntu/" | sudo tee /etc/apt/apt-mirrors.txt > /dev/null || true',
    ]
    assert step["run"].rstrip().endswith("exit 1")
    attempt = re.search(r"timeout -k (\d+) (\d+) pnpm exec playwright install --with-deps chromium firefox webkit", step["run"])
    assert attempt is not None
    kill_after, limit = int(attempt.group(1)), int(attempt.group(2))
    attempts = len(re.search(r"for attempt in ([\d ]+); do", step["run"]).group(1).split())
    assert attempts == 2
    # The step's own limit covers every attempt, and the job's covers the step.
    assert attempts * (limit + kill_after) <= step["timeout-minutes"] * 60
    assert step["timeout-minutes"] < _ci()["jobs"]["frontend-e2e"]["timeout-minutes"]


@pytest.mark.parametrize(("statuses", "code", "said"), [
    ([0], 0, ""),
    ([124, 0], 0, "attempt 1 did not finish"),
    ([1, 0], 0, "attempt 1 failed with status 1"),
    ([124, 124], 1, "could not be installed in two attempts"),
    ([1, 137], 1, "could not be installed in two attempts"),
])
def test_the_browser_install_script_retries_once_and_reports(tmp_path: Path, statuses: list[int], code: int, said: str) -> None:
    """The step's script with `timeout` replaced by one that exits as told, attempt by attempt."""
    step = _step("frontend-e2e", "Install Playwright browsers")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    plan = tmp_path / "plan"
    plan.write_text("\n".join(map(str, statuses)) + "\n")
    fake = bin_dir / "timeout"
    fake.write_text(textwrap.dedent(f"""\
        #!/bin/bash
        status=$(head -n 1 "{plan}")
        tail -n +2 "{plan}" > "{plan}.next" && mv "{plan}.next" "{plan}"
        exit "$status"
        """))
    fake.chmod(0o755)
    # The clean up between attempts runs under sudo on the runner: here it is recorded, not run.
    cleaned = tmp_path / "cleaned"
    sudo = bin_dir / "sudo"
    sudo.write_text(f'#!/bin/bash\necho "$*" >> "{cleaned}"\n')
    sudo.chmod(0o755)
    pgrep = bin_dir / "pgrep"
    pgrep.write_text("#!/bin/bash\nexit 1\n")  # nothing of that name is running
    pgrep.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    run = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True)
    assert run.returncode == code, run.stdout + run.stderr
    assert said in run.stdout
    # After each attempt that did not install the browsers, apt is ended and dpkg settled.
    failed_attempts = sum(1 for status in statuses if status != 0)
    done = cleaned.read_text().splitlines() if cleaned.exists() else []
    # Only before another attempt: once after a failed first attempt, never after the second.
    between = 1 if statuses[0] != 0 else 0
    assert failed_attempts >= between
    assert done == [
        "pkill -KILL -x apt-get",
        "pkill -KILL -x dpkg",
        "timeout -k 5 30 env DEBIAN_FRONTEND=noninteractive dpkg --configure -a",
        "tee /etc/apt/apt-mirrors.txt",
    ] * between
    # Never a third attempt.
    assert len(plan.read_text().split()) == max(0, len(statuses) - 2) or run.returncode == 0
