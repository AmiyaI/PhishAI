"""The secret scan in CI: gitleaks over the full history, with a narrow allowlist.

The structural tests read .github/workflows/ci.yml and .gitleaks.toml. The
behavioural tests run the real gitleaks binary named by $GITLEAKS against
throwaway repositories, so they prove the allowlist silences only the values
it names. They skip when $GITLEAKS is unset, except where $GITLEAKS_REQUIRED
is set, as the CI secret scan job does: there a missing binary fails.

Run: GITLEAKS=/path/to/gitleaks pytest .github/scripts/test_secret_scan.py
"""

from __future__ import annotations

import os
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
    # `gitleaks git` walks `git log` of everything reachable; --log-opts would narrow it.
    assert '"$RUNNER_TEMP/gitleaks" git' in script
    assert "--log-opts" not in script
    assert "--config .gitleaks.toml" in script
    # Findings are printed without the secret itself.
    assert "--redact" in script
    assert _job()["permissions"] == {"contents": "read"}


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


def _scan(binary: str, repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [binary, "git", "--config", str(CONFIG), "--redact", "--no-banner", "--exit-code", "1", str(repo)],
        capture_output=True,
        text=True,
    )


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
