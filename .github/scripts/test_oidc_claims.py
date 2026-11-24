"""The OIDC claims workflow shows a token's claims, never the token, and can assume nothing.

.github/workflows/oidc-claims.yml lets the first deploy compare the real
subject GitHub issues with what the AWS deploy roles trust (infra/README.md,
First deploy of dev, step oidc-claims) before anything relies on the trust.
These tests pin that it is harmless: no AWS role trusts it, it runs no
action that could see the token, the token is masked and never printed,
and its environment job runs only when dispatched (after the runbook has
created the development environment with its branch rule).
Run: pytest .github/scripts
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ".github/workflows/oidc-claims.yml"
WORKFLOW = yaml.safe_load((REPO_ROOT / WORKFLOW_PATH).read_text())


def _on(workflow: dict[str, Any]) -> dict[str, Any]:
    # YAML 1.1 reads the bare key `on` as the boolean true.
    return workflow.get("on") or workflow[True]


def _scripts() -> list[str]:
    return [step["run"] for job in WORKFLOW["jobs"].values() for step in job["steps"]]


def test_no_deploy_role_trusts_this_workflow() -> None:
    bootstrap = (REPO_ROOT / "infra" / "bootstrap" / "variables.tf").read_text()
    block = bootstrap.split('variable "github_deploy_workflow" {')[1].split("\n}\n")[0]
    assert WORKFLOW_PATH not in block
    iam = (REPO_ROOT / "infra" / "bootstrap" / "iam.tf").read_text()
    assert "oidc-claims" not in iam


def test_it_runs_on_dispatch_and_once_when_it_lands_on_dev() -> None:
    on = _on(WORKFLOW)
    assert set(on) == {"workflow_dispatch", "push"}
    assert on["push"] == {"branches": ["dev"], "paths": [WORKFLOW_PATH]}
    assert WORKFLOW["permissions"] == {}


def test_each_job_may_only_request_a_token_and_runs_no_action() -> None:
    for name, job in WORKFLOW["jobs"].items():
        assert job["permissions"] == {"id-token": "write"}, name
        assert "uses" not in job, name
        assert all("uses" not in step for step in job["steps"]), name


def test_the_environment_job_runs_only_when_dispatched() -> None:
    jobs = WORKFLOW["jobs"]
    assert "environment" not in jobs["without-environment"]
    assert jobs["with-environment"]["environment"] == "development"
    assert jobs["with-environment"]["if"] == "github.event_name == 'workflow_dispatch'"


def test_both_jobs_print_the_same_way() -> None:
    first, second = _scripts()
    assert first == second


def _fake_token(claims: dict[str, Any]) -> str:
    def part(value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2lnbmF0dXJlLW5vdC1hLXJlYWwtb25l"


def test_the_claims_are_printed_and_the_token_never_is() -> None:
    if shutil.which("jq") is None:
        pytest.skip("jq is not installed")
    claims = {
        "sub": "repo:o/r:repository_id:1:ref:refs/heads/dev:workflow_ref:o/r/.github/workflows/oidc-claims.yml@refs/heads/dev",
        "aud": "sts.amazonaws.com",
        "workflow_ref": "o/r/.github/workflows/oidc-claims.yml@refs/heads/dev",
        "secret_looking_claim": "not printed: only the listed claims are",
    }
    token = _fake_token(claims)
    bin_dir = Path(tempfile.mkdtemp())
    try:
        curl = bin_dir / "curl"
        curl.write_text(f"#!/bin/sh\nprintf '%s' '{json.dumps({'value': token})}'\n")
        curl.chmod(0o755)
        env = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request-bearer",
            "ACTIONS_ID_TOKEN_REQUEST_URL": "https://example.invalid/token?api-version=2.0",
        }
        result = subprocess.run(["bash", "-c", _scripts()[0]], env=env, capture_output=True, text=True, check=True)
    finally:
        shutil.rmtree(bin_dir)
    lines = result.stdout.splitlines()
    assert lines[0] == f"::add-mask::{token}"
    rest = "\n".join(lines[1:])
    assert token not in rest and token.split(".")[2] not in rest
    printed = json.loads(rest)
    assert printed["sub"] == claims["sub"] and printed["workflow_ref"] == claims["workflow_ref"]
    assert printed["job_workflow_ref"] == "<absent>"
    assert "secret_looking_claim" not in printed
