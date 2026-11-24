"""The secret scan in CI: gitleaks over the full history of the commit under test, with a narrow allowlist.

The structural tests read .github/workflows/ci.yml and .gitleaks.toml. The
behavioural tests run the real gitleaks binary named by $GITLEAKS against
throwaway repositories, so they prove the allowlist silences only the values
it names. They skip when $GITLEAKS is unset, except where $GITLEAKS_REQUIRED
is set, as the CI secret scan job does: there a missing binary fails.

Run: GITLEAKS=/path/to/gitleaks pytest .github/scripts/test_secret_scan.py
"""

from __future__ import annotations

import os
import re
import secrets
import string
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / ".gitleaks.toml"
OBSERVABILITY_PATH = "backend/tests/unit/test_observability.py"
OBSERVABILITY_TEST = REPO_ROOT / OBSERVABILITY_PATH
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]


def _ci() -> dict:
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())


def _job() -> dict:
    return _ci()["jobs"]["secrets"]


def _run_script() -> str:
    return "\n".join(str(step.get("run") or "") for step in _job()["steps"])


def test_ci_scans_every_pull_request_and_every_push_to_dev_and_main() -> None:
    # PyYAML reads the bare key `on` as True.
    triggers = _ci()[True]
    assert "pull_request" in triggers
    assert set(triggers["push"]["branches"]) == {"dev", "main"}
    # Not filtered by changed paths: a secret can be added in any file.
    assert "if" not in _job()
    assert "secrets" in _ci()["jobs"]["ci-ok"]["needs"]


def test_ci_scans_the_full_history_with_a_verified_binary() -> None:
    (checkout,) = [s for s in _job()["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["persist-credentials"] is False
    script = _run_script()
    assert "sha256sum -c -" in script and "${GITLEAKS_SHA256}" in script
    assert "https://github.com/gitleaks/gitleaks/releases/download/" in script
    env = _ci()["env"]
    assert len(env["GITLEAKS_SHA256"]) == 64
    assert '"$RUNNER_TEMP/gitleaks" git' in script
    assert "--config .gitleaks.toml" in script
    # Findings are printed without the secret itself.
    assert "--redact" in script
    assert _job()["permissions"] == {"contents": "read"}


def _log_opts() -> str:
    """The git log options the CI scan passes to gitleaks."""
    (scan,) = [str(s["run"]) for s in _job()["steps"] if "gitleaks\" git" in str(s.get("run") or "")]
    (opts,) = re.findall(r'--log-opts="([^"]+)"', scan)
    return opts


def test_ci_scans_the_whole_history_of_the_commit_under_test_and_nothing_else() -> None:
    # Without --log-opts gitleaks runs `git log -p -U0 --full-history --all`
    # (sources/git.go, v8.30.1), and with fetch-depth 0 the checkout holds
    # every branch of the repository: one branch's content would fail every
    # other pull request. With --log-opts gitleaks runs `git log -p -U0`
    # plus exactly these options, so they keep --full-history and the
    # default diff filter and replace --all with HEAD: every commit reachable
    # from the commit under test (for a pull request its merge commit, so
    # the head's and the base's ancestry), from the first commit on.
    opts = _log_opts().split()
    assert opts == ["--full-history", "--diff-filter=tuxdb", "HEAD"]
    assert "--all" not in opts and not any(".." in o or o.startswith(("--since", "--max-count", "-n")) for o in opts)


def test_every_allowlist_is_explained_and_narrowed() -> None:
    config = tomllib.loads(CONFIG.read_text())
    assert config["extend"]["useDefault"] is True
    assert "allowlist" not in config, "use [[allowlists]] entries, each narrowed with condition AND"
    allowlists = config["allowlists"]
    assert allowlists
    for entry in allowlists:
        assert entry.get("description"), entry
        assert entry.get("condition") == "AND", entry
        # Each entry names where (paths) and what (a regex, or the one commit).
        assert entry.get("paths"), entry
        assert entry.get("regexes") or entry.get("commits"), entry
        for path in entry["paths"]:
            assert path.startswith("^"), path
    # Every entry carries its justification as a comment in the file too.
    text = CONFIG.read_text()
    blocks = text.split("[[allowlists]]")[1:]
    assert len(blocks) == len(allowlists)
    preceding = text.split("[[allowlists]]")[:-1]
    for before in preceding:
        assert before.rstrip().splitlines()[-1].lstrip().startswith("#"), before[-200:]


@pytest.fixture
def gitleaks() -> str:
    binary = os.environ.get("GITLEAKS")
    if not binary:
        if os.environ.get("GITLEAKS_REQUIRED"):
            pytest.fail("GITLEAKS_REQUIRED is set but GITLEAKS names no binary.")
        pytest.skip("Set GITLEAKS to a gitleaks binary to run the scan tests.")
    return binary


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    subprocess.run([*GIT, "init", "-q", str(tmp_path)], check=True)
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    subprocess.run([*GIT, "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run([*GIT, "-C", str(tmp_path), "commit", "-q", "-m", "c"], check=True)
    return tmp_path


def _scan(binary: str, repo: Path, log_opts: str | None = None) -> subprocess.CompletedProcess[str]:
    """Scans as CI does: with CI's --log-opts unless told otherwise ("" for gitleaks' default)."""
    opts = _log_opts() if log_opts is None else log_opts
    return subprocess.run(
        [binary, "git", "--config", str(CONFIG), "--redact", "--no-banner", "--exit-code", "1", *([f"--log-opts={opts}"] if opts else []), str(repo)],
        capture_output=True,
        text=True,
    )


def _commit(repo: Path, name: str, text: str | None) -> None:
    """Writes (or, with None, deletes) one file and commits it."""
    path = repo / name
    if text is None:
        subprocess.run([*GIT, "-C", str(repo), "rm", "-q", name], check=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        subprocess.run([*GIT, "-C", str(repo), "add", name], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "-m", name], check=True)


def _git(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def _token() -> str:
    # Built at run time so no token shaped literal is ever committed.
    return "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))


def test_a_planted_token_fails_the_scan(gitleaks: str, tmp_path: Path) -> None:
    result = _scan(gitleaks, _repo(tmp_path, {"app/settings.py": f'TOKEN = "{_token()}"\n'}))
    assert result.returncode == 1, result.stderr


def test_the_allowlisted_dummy_passes_only_where_it_is_allowed(gitleaks: str, tmp_path: Path) -> None:
    # The real file, so the test follows it; its dummy is never repeated here,
    # where the scan would rightly report it.
    dummy = OBSERVABILITY_TEST.read_text()
    allowed = _scan(gitleaks, _repo(tmp_path / "allowed", {OBSERVABILITY_PATH: dummy}))
    assert allowed.returncode == 0, allowed.stderr
    elsewhere = _scan(gitleaks, _repo(tmp_path / "elsewhere", {"backend/src/settings.py": dummy}))
    assert elsewhere.returncode == 1, elsewhere.stderr


def test_a_real_secret_beside_the_dummy_still_fails(gitleaks: str, tmp_path: Path) -> None:
    text = OBSERVABILITY_TEST.read_text() + f'\nTOKEN = "{_token()}"\n'
    result = _scan(gitleaks, _repo(tmp_path, {OBSERVABILITY_PATH: text}))
    assert result.returncode == 1, result.stderr


def test_a_secret_on_another_branch_does_not_fail_this_run(gitleaks: str, tmp_path: Path) -> None:
    # The cause of other pull requests failing: a branch the run does not test.
    repo = _repo(tmp_path, {"README.md": "clean\n"})
    _git(repo, "checkout", "-q", "-b", "elsewhere")
    _commit(repo, "app/settings.py", f'TOKEN = "{_token()}"\n')
    _git(repo, "checkout", "-q", "-")
    assert _scan(gitleaks, repo).returncode == 0
    # gitleaks' own default (--all) would have failed it.
    assert _scan(gitleaks, repo, log_opts="").returncode == 1


def test_a_secret_anywhere_in_the_history_of_the_commit_under_test_fails(gitleaks: str, tmp_path: Path) -> None:
    # Committed, then deleted: still in the history, still found.
    repo = _repo(tmp_path, {"README.md": "clean\n"})
    _commit(repo, "app/settings.py", f'TOKEN = "{_token()}"\n')
    _commit(repo, "app/settings.py", None)
    _commit(repo, "README.md", "still clean\n")
    result = _scan(gitleaks, repo)
    assert result.returncode == 1, result.stderr


def test_a_secret_on_a_branch_merged_into_the_commit_under_test_fails(gitleaks: str, tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"README.md": "clean\n"})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "app/settings.py", f'TOKEN = "{_token()}"\n')
    _commit(repo, "app/settings.py", None)
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "README.md", "main moved on\n")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge feature", "feature")
    result = _scan(gitleaks, repo)
    assert result.returncode == 1, result.stderr
