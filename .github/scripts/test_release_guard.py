"""The site build refuses any commit other than the one the deploy released.

A RELEASE job "starts a new job with the latest change from the specified
branch" (Amplify StartJob API), so when main moves on between the deploy's
apply and the job's start, Amplify would build and publish a commit whose
infrastructure was neither applied nor approved. The deploy writes the applied
commit to the site branch's PHISHAI_RELEASE_COMMIT (infra/hosting.tf) and the
first build command in amplify.yml stops the build when the checked out
commit differs. These tests run that command in a throwaway repository.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _app() -> dict:
    build = yaml.safe_load((REPO_ROOT / "amplify.yml").read_text())
    (app,) = build["applications"]
    return app


def _guard() -> str:
    return _app()["frontend"]["phases"]["preBuild"]["commands"][0]


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Path, str]:
    """A git repository with one commit and the app root, as Amplify checks it out."""
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q", str(tmp_path)], check=True)
    (tmp_path / _app()["appRoot"]).mkdir()
    (tmp_path / _app()["appRoot"] / "package.json").write_text("{}")
    subprocess.run([*git, "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run([*git, "-C", str(tmp_path), "commit", "-q", "-m", "c"], check=True)
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    return tmp_path / _app()["appRoot"], head


def _run_guard(directory: Path, release: str | None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "PHISHAI_RELEASE_COMMIT"}
    if release is not None:
        env["PHISHAI_RELEASE_COMMIT"] = release
    return subprocess.run(["bash", "-c", _guard()], cwd=directory, env=env, capture_output=True, text=True)


def test_the_guard_runs_before_anything_is_installed_or_built() -> None:
    assert "PHISHAI_RELEASE_COMMIT" in _guard()
    assert "git rev-parse HEAD" in _guard()


def test_the_released_commit_builds(checkout: tuple[Path, str]) -> None:
    directory, head = checkout
    assert _run_guard(directory, head).returncode == 0


@pytest.mark.parametrize("release", ["0" * 40, "", None], ids=["another commit", "empty", "unset"])
def test_any_other_commit_fails_the_build(checkout: tuple[Path, str], release: str | None) -> None:
    directory, head = checkout
    result = _run_guard(directory, release)
    assert result.returncode != 0
    assert head in result.stdout + result.stderr
