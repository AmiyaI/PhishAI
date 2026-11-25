"""The deploy workflow deploys each environment with that environment's roles only.

One workflow serves every environment in infra/environments.json, so the
reviewed plan check and the site release guard exist once. These tests pin
what keeps the environments apart in it: which branches deploy, how the
config job picks the environment, that the plan and the apply use the
environment's state key, variables file and roles, that only the jobs that
assume a role can request an OIDC token, and that the apply runs in the
environment's GitHub environment (which the apply role's trust requires).
Run: pytest .github/scripts
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY = REPO_ROOT / ".github" / "workflows" / "deploy.yml"
ENVIRONMENTS = json.loads((REPO_ROOT / "infra" / "environments.json").read_text())["environments"]


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(DEPLOY.read_text())


def _on(workflow: dict[str, Any]) -> dict[str, Any]:
    # YAML 1.1 reads the bare key `on` as the boolean true.
    return workflow.get("on") or workflow[True]


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in job.get("steps") or [] if isinstance(s, dict)]


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    (step,) = [s for s in _steps(job) if s.get("name") == name]
    return step


def test_push_deploys_exactly_the_environments_branches() -> None:
    branches = _on(_workflow())["push"]["branches"]
    assert sorted(branches) == sorted(e["gitBranch"] for e in ENVIRONMENTS.values())


def test_each_branch_has_its_own_concurrency_group_that_never_cancels() -> None:
    concurrency = _workflow()["concurrency"]
    assert concurrency == {"group": "deploy-${{ github.ref_name }}", "cancel-in-progress": False}


def test_only_the_jobs_that_assume_a_role_may_request_an_oidc_token() -> None:
    jobs = _workflow()["jobs"]
    with_token = {name for name, job in jobs.items() if (job.get("permissions") or {}).get("id-token") == "write"}
    assert with_token == {"plan", "apply"}
    assert _workflow()["permissions"] == {}
    for name in with_token:
        (assume,) = [s for s in _steps(jobs[name]) if str(s.get("uses", "")).startswith("aws-actions/configure-aws-credentials@")]
        assert assume["with"]["role-to-assume"] == "${{ env.ROLE_ARN }}"


@pytest.mark.parametrize(("job", "output"), [("plan", "plan_role_arn"), ("apply", "apply_role_arn")])
def test_plan_and_apply_use_the_environment_s_own_role(job: str, output: str) -> None:
    env = _workflow()["jobs"][job]["env"]
    assert env["ROLE_ARN"] == f"${{{{ needs.config.outputs.{output} }}}}"
    assert env["ENVIRONMENT"] == "${{ needs.config.outputs.environment }}"
    assert "config" in _workflow()["jobs"][job]["needs"]


@pytest.mark.parametrize("job", ["plan", "apply"])
def test_plan_and_apply_use_the_environment_s_state_and_variables(job: str) -> None:
    steps = _workflow()["jobs"][job]["steps"]
    script = "\n".join(str(s.get("run", "")) for s in steps)
    assert 'terraform init -lockfile=readonly -backend-config="backend/$ENVIRONMENT.s3.tfbackend"' in script
    plans = re.findall(r"terraform plan [^\n]*", script)
    assert plans and all('-var-file="environments/$ENVIRONMENT.tfvars"' in p for p in plans), plans
    for name in ENVIRONMENTS:
        assert (REPO_ROOT / "infra" / "backend" / f"{name}.s3.tfbackend").is_file()
        assert (REPO_ROOT / "infra" / "environments" / f"{name}.tfvars").is_file()


def test_the_apply_runs_in_the_environment_s_github_environment() -> None:
    apply = _workflow()["jobs"]["apply"]
    assert apply["environment"] == "${{ needs.config.outputs.github_environment }}"
    assert apply["needs"] == ["config", "build", "plan"]
    assert apply["if"] == "needs.config.outputs.environment != ''"


def test_the_apply_still_requires_the_reviewed_plan_and_releases_through_the_guard() -> None:
    apply = _workflow()["jobs"]["apply"]
    names = [s.get("name") for s in _steps(apply)]
    assert names.index("Require the plan that was reviewed") < names.index("Apply") < names.index("Build and publish the site")
    assert 'diff -u "$RUNNER_TEMP/reviewed-plan/plan-changes.json" plan-changes.json' in _step(apply, "Require the plan that was reviewed")["run"]
    release = _step(apply, "Build and publish the site")["run"]
    assert "terraform output -raw site_branch_name" in release
    assert '"$branch" != "$GITHUB_REF_NAME"' in release
    assert "--job-type RELEASE" in release


@pytest.mark.parametrize("job", ["plan", "apply"])
def test_both_jobs_refuse_to_deploy_while_bedrock_invocation_logging_is_on(job: str) -> None:
    step = _step(_workflow()["jobs"][job], "Require Bedrock model invocation logging to be off")
    assert "get-model-invocation-logging-configuration" in step["run"]


def test_the_basic_auth_secret_reaches_only_dev_s_jobs() -> None:
    text = DEPLOY.read_text()
    uses = re.findall(r"secrets\.SITE_BASIC_AUTH_PASSWORD_DEV", text)
    assert len(uses) == 2
    for job in ("plan", "apply"):
        assert _workflow()["jobs"][job]["env"]["TF_VAR_site_basic_auth_password"] == (
            "${{ needs.config.outputs.environment == 'dev' && secrets.SITE_BASIC_AUTH_PASSWORD_DEV || '' }}"
        )


# Each social sign-in credential and its source: a repository variable or
# secret per environment (APPLE_TEAM_ID is the Apple Developer account's, the
# same for both). infra/README.md, Social sign-in, names them for the owner.
SOCIAL_SIGN_IN_INPUTS = {
    "TF_VAR_google_client_id": ("vars", "GOOGLE_CLIENT_ID"),
    "TF_VAR_google_client_secret": ("secrets", "GOOGLE_CLIENT_SECRET"),
    "TF_VAR_apple_services_id": ("vars", "APPLE_SERVICES_ID"),
    "TF_VAR_apple_key_id": ("vars", "APPLE_KEY_ID"),
    "TF_VAR_apple_private_key": ("secrets", "APPLE_PRIVATE_KEY"),
}


@pytest.mark.parametrize("job", ["plan", "apply"])
def test_social_sign_in_credentials_reach_only_their_environment_s_jobs(job: str) -> None:
    env = _workflow()["jobs"][job]["env"]
    for name, (kind, base) in SOCIAL_SIGN_IN_INPUTS.items():
        assert env[name] == (
            f"${{{{ needs.config.outputs.environment == 'dev' && {kind}.{base}_DEV"
            f" || needs.config.outputs.environment == 'prod' && {kind}.{base}_PROD || '' }}}}"
        )
    assert env["TF_VAR_apple_team_id"] == "${{ vars.APPLE_TEAM_ID }}"


def test_social_sign_in_secrets_are_used_only_in_the_plan_and_apply_jobs() -> None:
    text = DEPLOY.read_text()
    for kind, base in SOCIAL_SIGN_IN_INPUTS.values():
        for suffix in ("DEV", "PROD"):
            assert len(re.findall(rf"\b{kind}\.{base}_{suffix}\b", text)) == 2
    jobs = _workflow()["jobs"]
    assert {
        name for name, job in jobs.items() if "TF_VAR_google_client_secret" in job.get("env", {})
    } == {"plan", "apply"}


def test_the_config_job_reads_every_environment_s_role_variables() -> None:
    step = _step(_workflow()["jobs"]["config"], "Select the environment of this branch")
    expected = {
        f"AWS_{kind}_ROLE_ARN_{name.upper()}": f"${{{{ vars.AWS_{kind}_ROLE_ARN_{name.upper()} }}}}"
        for name in ENVIRONMENTS
        for kind in ("PLAN", "APPLY")
    }
    assert step["env"] == expected
    assert "permissions" in _workflow()["jobs"]["config"] and "id-token" not in _workflow()["jobs"]["config"]["permissions"]


# The config job's script, run against the committed infra/environments.json.
def _select(ref_name: str, ref_type: str = "branch", **variables: str) -> subprocess.CompletedProcess[str]:
    if shutil.which("jq") is None:
        pytest.skip("jq is not installed")
    step = _step(_workflow()["jobs"]["config"], "Select the environment of this branch")
    output = Path(tempfile.mkdtemp()) / "github-output"
    env = {
        "PATH": os.environ["PATH"],
        "GITHUB_REF_NAME": ref_name,
        "GITHUB_REF_TYPE": ref_type,
        "GITHUB_OUTPUT": str(output),
        **variables,
    }
    try:
        result = subprocess.run(["bash", "-c", step["run"]], cwd=REPO_ROOT, env=env, capture_output=True, text=True)
        result.stdout += output.read_text() if output.exists() else ""
        return result
    finally:
        output.unlink(missing_ok=True)


ALL_ROLES = {
    "AWS_PLAN_ROLE_ARN_DEV": "arn:aws:iam::111122223333:role/github-phishai-dev-plan",
    "AWS_APPLY_ROLE_ARN_DEV": "arn:aws:iam::111122223333:role/github-phishai-dev-apply",
    "AWS_PLAN_ROLE_ARN_PROD": "arn:aws:iam::111122223333:role/github-phishai-prod-plan",
    "AWS_APPLY_ROLE_ARN_PROD": "arn:aws:iam::111122223333:role/github-phishai-prod-apply",
}


@pytest.mark.parametrize(
    ("branch", "environment", "github_environment"),
    [("main", "prod", "production"), ("dev", "dev", "development")],
)
def test_each_branch_selects_its_environment_and_roles(branch: str, environment: str, github_environment: str) -> None:
    result = _select(branch, **ALL_ROLES)
    assert result.returncode == 0, result.stderr
    outputs = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line and not line.startswith("Deploying"))
    assert outputs == {
        "environment": environment,
        "github_environment": github_environment,
        "plan_role_arn": ALL_ROLES[f"AWS_PLAN_ROLE_ARN_{environment.upper()}"],
        "apply_role_arn": ALL_ROLES[f"AWS_APPLY_ROLE_ARN_{environment.upper()}"],
    }


@pytest.mark.parametrize(("ref_name", "ref_type"), [("feat/anything", "branch"), ("main", "tag"), ("", "branch")])
def test_any_other_ref_deploys_nothing(ref_name: str, ref_type: str) -> None:
    result = _select(ref_name, ref_type, **ALL_ROLES)
    assert result.returncode != 0
    assert "environment=" not in result.stdout


def test_an_environment_without_its_roles_fails_instead_of_using_another_s() -> None:
    only_prod = {k: v for k, v in ALL_ROLES.items() if k.endswith("_PROD")}
    result = _select("dev", **only_prod)
    assert result.returncode != 0
    assert "AWS_PLAN_ROLE_ARN_DEV" in result.stdout + result.stderr
    assert "environment=" not in result.stdout
