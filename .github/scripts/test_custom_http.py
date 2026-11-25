"""customHttp.yml is rendered for the environment of the branch being built.

One Amplify app serves every environment from its own git branch
(infra/environments.json), and customHttp.yml is a file of the commit being
built, so it cannot name one environment's API. The committed file holds
production's values and amplify.yml runs infra/hosting/render-custom-http.sh
before anything is built, which rewrites connect-src, media-src and
X-Robots-Tag from the branch's build environment (infra/hosting.tf). These
tests run that command as amplify.yml has it, in a throwaway repository.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path("infra/hosting/render-custom-http.sh")
ENVIRONMENTS = json.loads((REPO_ROOT / "infra" / "environments.json").read_text())["environments"]
PROD = {"VITE_API_URL": "https://api.phishai.co", "VITE_AWS_REGION": "us-east-1", "PHISHAI_ROBOTS_TAG": ENVIRONMENTS["prod"]["robotsTag"]}
DEV = {"VITE_API_URL": "https://api-dev.phishai.co", "VITE_AWS_REGION": "us-east-1", "PHISHAI_ROBOTS_TAG": ENVIRONMENTS["dev"]["robotsTag"]}


def _commands() -> list[str]:
    (app,) = yaml.safe_load((REPO_ROOT / "amplify.yml").read_text())["applications"]
    return app["frontend"]["phases"]["preBuild"]["commands"]


def _render_command() -> str:
    return _commands()[1]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A git repository with customHttp.yml and the renderer, checked out at the app root as Amplify builds."""
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q", str(tmp_path)], check=True)
    shutil.copy(REPO_ROOT / "customHttp.yml", tmp_path / "customHttp.yml")
    (tmp_path / SCRIPT).parent.mkdir(parents=True)
    shutil.copy(REPO_ROOT / SCRIPT, tmp_path / SCRIPT)
    (tmp_path / "frontend").mkdir()
    subprocess.run([*git, "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run([*git, "-C", str(tmp_path), "commit", "-q", "-m", "c"], check=True)
    return tmp_path


def _render(root: Path, values: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"VITE_API_URL", "VITE_AWS_REGION", "PHISHAI_ROBOTS_TAG", "VITE_COGNITO_OAUTH_DOMAIN"}}
    env.update(values)
    return subprocess.run(["bash", "-c", _render_command()], cwd=root / "frontend", env=env, capture_output=True, text=True)


def _headers(text: str) -> dict[str, str]:
    (app,) = yaml.safe_load(text)["applications"]
    (rule,) = [r for r in app["customHeaders"] if r["pattern"] == "**/*"]
    return {h["key"]: h["value"] for h in rule["headers"]}


def _csp(text: str) -> dict[str, list[str]]:
    policy = _headers(text)["Content-Security-Policy"]
    return {d.split()[0]: d.split()[1:] for d in (p.strip() for p in policy.split(";")) if d}


def test_the_renderer_runs_right_after_the_release_guard_and_before_anything_is_installed() -> None:
    commands = _commands()
    assert "PHISHAI_RELEASE_COMMIT" in commands[0]
    assert str(SCRIPT) in commands[1]
    assert commands.index("pnpm install --frozen-lockfile") > 1


def test_the_committed_file_holds_production_s_values(checkout: Path) -> None:
    result = _render(checkout, PROD)
    assert result.returncode == 0, result.stderr
    assert (checkout / "customHttp.yml").read_bytes() == (REPO_ROOT / "customHttp.yml").read_bytes()


def test_dev_gets_its_api_and_noindex_and_nothing_else_changes(checkout: Path) -> None:
    result = _render(checkout, DEV)
    assert result.returncode == 0, result.stderr
    rendered = (checkout / "customHttp.yml").read_text()
    committed = (REPO_ROOT / "customHttp.yml").read_text()
    assert _csp(rendered)["connect-src"] == ["https://api-dev.phishai.co", "https://cognito-idp.us-east-1.amazonaws.com"]
    assert _headers(rendered)["X-Robots-Tag"] == "noindex, nofollow"
    changed = [(a, b) for a, b in zip(committed.splitlines(), rendered.splitlines(), strict=True) if a != b]
    assert len(changed) == 2, changed
    assert {k: v for k, v in _headers(rendered).items() if k not in {"Content-Security-Policy", "X-Robots-Tag"}} == {
        k: v for k, v in _headers(committed).items() if k not in {"Content-Security-Policy", "X-Robots-Tag"}
    }
    assert {k: v for k, v in _csp(rendered).items() if k != "connect-src"} == {k: v for k, v in _csp(committed).items() if k != "connect-src"}


OAUTH_DOMAIN = "phishai-dev-signin.auth.us-east-1.amazoncognito.com"


def test_social_sign_in_adds_only_the_cognito_domain_to_connect_src(checkout: Path) -> None:
    result = _render(checkout, {**DEV, "VITE_COGNITO_OAUTH_DOMAIN": OAUTH_DOMAIN})
    assert result.returncode == 0, result.stderr
    rendered = (checkout / "customHttp.yml").read_text()
    committed = (REPO_ROOT / "customHttp.yml").read_text()
    assert _csp(rendered)["connect-src"] == ["https://api-dev.phishai.co", "https://cognito-idp.us-east-1.amazonaws.com", f"https://{OAUTH_DOMAIN}"]
    # Nothing else: form-action stays 'self', and no script, frame or image source is added.
    assert {k: v for k, v in _csp(rendered).items() if k != "connect-src"} == {k: v for k, v in _csp(committed).items() if k != "connect-src"}


@pytest.mark.parametrize(
    "value",
    [
        "phishai-dev-signin.auth.us-west-2.amazoncognito.com",
        "auth.example.com",
        "https://phishai-dev-signin.auth.us-east-1.amazoncognito.com",
        "phishai-dev-signin.auth.us-east-1.amazoncognito.com; script-src *",
        "*.auth.us-east-1.amazoncognito.com",
        "-x.auth.us-east-1.amazoncognito.com",
    ],
)
def test_a_malformed_cognito_domain_fails_the_build_and_changes_nothing(checkout: Path, value: str) -> None:
    result = _render(checkout, {**DEV, "VITE_COGNITO_OAUTH_DOMAIN": value})
    assert result.returncode != 0
    assert "VITE_COGNITO_OAUTH_DOMAIN" in result.stderr
    assert (checkout / "customHttp.yml").read_bytes() == (REPO_ROOT / "customHttp.yml").read_bytes()


def test_only_a_preview_is_marked_noindex() -> None:
    assert _headers((REPO_ROOT / "customHttp.yml").read_text())["X-Robots-Tag"] == "all"
    noindex = {name for name, e in ENVIRONMENTS.items() if "noindex" in e["robotsTag"]}
    assert noindex == {"dev"}


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("VITE_API_URL", ""),
        ("VITE_API_URL", "http://api-dev.phishai.co"),
        ("VITE_API_URL", "https://api-dev.phishai.co/"),
        ("VITE_API_URL", "https://*.phishai.co"),
        ("VITE_API_URL", "https://api-dev.phishai.co; script-src *"),
        ("VITE_API_URL", "https://api-dev.phishai.co#x"),
        ("VITE_AWS_REGION", ""),
        ("VITE_AWS_REGION", "us-east-1;"),
        ("PHISHAI_ROBOTS_TAG", ""),
        ("PHISHAI_ROBOTS_TAG", "index"),
    ],
)
def test_a_missing_or_malformed_value_fails_the_build_and_changes_nothing(checkout: Path, variable: str, value: str) -> None:
    result = _render(checkout, {**DEV, variable: value})
    assert result.returncode != 0
    assert variable in result.stderr
    assert (checkout / "customHttp.yml").read_bytes() == (REPO_ROOT / "customHttp.yml").read_bytes()


@pytest.mark.parametrize(
    "edit",
    [
        lambda t: re.sub(r"(?m)^ *connect-src .*\n", "", t),
        lambda t: re.sub(r"(?m)^( *connect-src .*\n)", r"\1\1", t),
        lambda t: re.sub(r"(?m)^ *- \{ key: X-Robots-Tag.*\n", "", t),
        lambda t: t.replace("media-src 'self' https://*.s3.us-east-1.amazonaws.com;", "media-src 'self' https://*.s3.us-east-1.amazonaws.com"),
    ],
    ids=["connect-src missing", "connect-src repeated", "robots missing", "media-src reshaped"],
)
def test_a_file_the_renderer_cannot_rewrite_exactly_fails_the_build(checkout: Path, edit) -> None:  # noqa: ANN001
    path = checkout / "customHttp.yml"
    path.write_text(edit(path.read_text()))
    before = path.read_bytes()
    result = _render(checkout, DEV)
    assert result.returncode != 0
    assert "exactly one line" in result.stderr
    assert path.read_bytes() == before
