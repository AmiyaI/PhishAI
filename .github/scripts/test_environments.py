"""The environments are defined once and their shared resources exist once.

infra/environments.json names every environment; the stack, bootstrap and
the deploy workflow all read it. These tests check what Terraform's own tests
cannot see from inside one root: the committed per environment settings
hold no secret or personal value, every environment has its files, the
account and app level resources are declared exactly once and in the root
that owns them, and the operator runbook and the README list the same steps.
Run: pytest .github/scripts
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
INFRA = REPO_ROOT / "infra"
ENVIRONMENTS = json.loads((INFRA / "environments.json").read_text())["environments"]
STACK_TF = {p.name: p.read_text() for p in INFRA.glob("*.tf")}
BOOTSTRAP_TF = {p.name: p.read_text() for p in (INFRA / "bootstrap").glob("*.tf")}
RUNBOOK = yaml.safe_load((INFRA / "runbooks" / "dev-first-deploy.yml").read_text())

REQUIRED_KEYS = {
    "gitBranch",
    "githubEnvironment",
    "amplifyBranch",
    "amplifyStage",
    "adoptExistingBranch",
    "manageHostingApp",
    "apiHost",
    "siteHosts",
    "canonicalSite",
    "robotsTag",
}


def _resources(files: dict[str, str], resource_type: str) -> list[str]:
    return [m for text in files.values() for m in re.findall(rf'^resource "{resource_type}" "([^"]+)"', text, re.M)]


def test_every_environment_is_fully_defined_and_distinct() -> None:
    assert set(ENVIRONMENTS) == {"dev", "prod"}
    for name, env in ENVIRONMENTS.items():
        assert set(env) == REQUIRED_KEYS, name
    for key in ("gitBranch", "githubEnvironment", "amplifyBranch", "apiHost"):
        values = [env[key] for env in ENVIRONMENTS.values()]
        assert len(set(values)) == len(values), f"environments share {key}"
    hosts = [h for env in ENVIRONMENTS.values() for h in env["siteHosts"]]
    assert len(set(hosts)) == len(hosts), "environments share a site host"


def test_exactly_one_environment_owns_the_app_and_it_is_prod() -> None:
    assert [name for name, env in ENVIRONMENTS.items() if env["manageHostingApp"]] == ["prod"]


def test_prod_keeps_the_live_site_as_it_is() -> None:
    prod = ENVIRONMENTS["prod"]
    assert (prod["gitBranch"], prod["amplifyBranch"], prod["githubEnvironment"]) == ("main", "main", "production")
    assert prod["adoptExistingBranch"] and prod["siteHosts"] == ["", "www"] and prod["apiHost"] == "api"


def test_dev_is_a_new_branch_on_its_own_hosts() -> None:
    dev = ENVIRONMENTS["dev"]
    assert (dev["gitBranch"], dev["amplifyBranch"], dev["githubEnvironment"]) == ("dev", "dev", "development")
    assert not dev["adoptExistingBranch"] and not dev["manageHostingApp"]
    assert dev["apiHost"] == "api-dev" and dev["canonicalSite"] == "amplifyDefault"


@pytest.mark.parametrize("name", sorted(ENVIRONMENTS))
def test_every_environment_has_its_backend_and_variables_files(name: str) -> None:
    backend = (INFRA / "backend" / f"{name}.s3.tfbackend").read_text()
    assert re.search(rf'(?m)^key\s*=\s*"phishai/{name}/terraform\.tfstate"$', backend)
    tfvars = (INFRA / "environments" / f"{name}.tfvars").read_text()
    assert re.search(rf'(?m)^environment\s*=\s*"{name}"$', tfvars)


@pytest.mark.parametrize("path", sorted((INFRA / "environments").glob("*.tfvars")), ids=lambda p: p.name)
def test_committed_settings_hold_no_secret_or_personal_value(path: Path) -> None:
    text = path.read_text()
    assigned = set(re.findall(r"(?m)^([a-z_]+)\s*=", text))
    assert not assigned & {"alert_email", "amplify_app_id", "site_basic_auth_password", "release_commit", "site_basic_auth_username"}
    assert "@" not in text
    assert not re.search(r"\b\d{12}\b", text), "an AWS account id"
    assert not re.search(r"\bd[a-z0-9]{12,14}\b", text), "an Amplify app id"


def test_the_account_and_app_level_resources_exist_once_in_their_owner() -> None:
    # Once per account, in bootstrap, never in the per environment stack.
    for resource_type in ("aws_budgets_budget", "aws_iam_openid_connect_provider"):
        assert _resources(STACK_TF, resource_type) == [], resource_type
        assert len(_resources(BOOTSTRAP_TF, resource_type)) == 1, resource_type
    budget = BOOTSTRAP_TF["main.tf"].split('resource "aws_budgets_budget" "monthly"')[1].split("\n}\n")[0]
    assert not re.search(r"(?m)^  (for_each|count) =", budget), "the budget must not be repeated per environment"
    # The state bucket is bootstrap's.
    assert _resources(STACK_TF, "aws_s3_bucket") == ["audio"]
    # The stack touches the hosting app only through the app (owned by one
    # environment) and the environment's own branch; the domain association
    # serves production and is not managed by any root.
    amplify = sorted({t for text in STACK_TF.values() for t in re.findall(r'^resource "(aws_amplify_[a-z_]+)"', text, re.M)})
    assert amplify == ["aws_amplify_app", "aws_amplify_branch"]
    assert "aws_amplify_domain_association" not in "".join(STACK_TF.values()) + "".join(BOOTSTRAP_TF.values())
    assert re.search(r"count = local\.env\.manageHostingApp \? 1 : 0", STACK_TF["hosting.tf"])


def test_no_environment_shares_bootstrap_s_state_prefix() -> None:
    # An environment's roles read and write <project>/<environment>/*, and
    # bootstrap's state is <project>/bootstrap/terraform.tfstate: an
    # environment named bootstrap would own bootstrap's state.
    backend = (INFRA / "bootstrap" / "backend" / "bootstrap.s3.tfbackend").read_text()
    (key,) = re.findall(r'(?m)^key\s*=\s*"([^"]+)"$', backend)
    for name in ENVIRONMENTS:
        assert not key.startswith(f"phishai/{name}/"), name
    names_module = (INFRA / "modules" / "names" / "variables.tf").read_text()
    assert 'var.environment != "bootstrap"' in names_module


def _variable_default(text: str, name: str) -> str:
    block = text.split(f'variable "{name}" {{')[1].split("\n}\n")[0]
    (default,) = re.findall(r'(?m)^  default\s*=\s*"([^"]+)"$', block)
    return default


def test_the_function_boundary_admits_exactly_the_stack_s_model() -> None:
    # The function role names var.model_id (infra/) and bootstrap's boundary
    # admits only bootstrap's var.model_id, so the two must be the same model;
    # a committed environment file overriding either would split them (the
    # function would fail closed with AccessDenied on every model call).
    stack = _variable_default(STACK_TF["variables.tf"], "model_id")
    bootstrap = _variable_default(BOOTSTRAP_TF["variables.tf"], "model_id")
    assert stack == bootstrap
    for path in (INFRA / "environments").glob("*.tfvars"):
        assert not re.search(r"(?m)^model_id\s*=", path.read_text()), path.name


def test_the_runbook_steps_are_complete_and_match_the_readme() -> None:
    steps = RUNBOOK["steps"]
    ids = [s["id"] for s in steps]
    assert len(ids) == len(set(ids))
    for step in steps:
        assert set(step) == {"id", "title", "run", "expect", "done"}, step["id"]
        assert step["done"] is False, f"{step['id']} is ticked in the committed runbook"
        assert step["run"].strip() and step["expect"].strip()
    readme = (INFRA / "README.md").read_text()
    section = readme.split("\n## First deploy of dev\n")[1].split("\n## ")[0]
    listed = re.findall(r"(?m)^\d+\. `([a-z0-9-]+)`", section)
    assert listed == ids
    # Each step's commands in the README are exactly the runbook's.
    blocks = re.findall(r"(?ms)^\d+\. `([a-z0-9-]+)`.*?\n```sh\n(.*?)```\n", section)
    assert [i for i, _ in blocks] == ids
    for (step_id, block), step in zip(blocks, steps, strict=True):
        assert block == step["run"], f"README step {step_id} differs from infra/runbooks/dev-first-deploy.yml"


def test_the_runbook_verifies_everything_the_first_deploy_must_prove() -> None:
    ids = [s["id"] for s in RUNBOOK["steps"]]
    for required in (
        "baseline-prod",
        "bootstrap-apply",
        "github-variables",
        "github-secrets",
        "dev-first-apply",
        "bootstrap-pin-dev",
        "first-dev-build",
        "verify-api",
        "verify-site",
        "verify-audio",
        "verify-headers",
        "verify-deep-link",
        "verify-tokens",
        "verify-prod-unchanged",
    ):
        assert required in ids
    assert ids.index("baseline-prod") < ids.index("dev-first-apply") < ids.index("bootstrap-pin-dev") < ids.index("first-dev-build")
    assert ids.index("first-dev-build") < ids.index("verify-prod-unchanged")
    run = {s["id"]: s["run"] for s in RUNBOOK["steps"]}
    assert "backend/dev.s3.tfbackend" in run["dev-first-apply"] and "environments/dev.tfvars" in run["dev-first-apply"]
    assert "diff -r ~/phishai-baseline ~/phishai-after" in run["verify-prod-unchanged"]
    # Nothing may arm a prod deploy before its cutover: prod's role variables
    # stay unset (a push to main then stops at the deploy's first job), and
    # dev's GitHub environment exists, with its branch rule, before any
    # variable lets a dev deploy run (GitHub creates a missing environment on
    # first use, without rules).
    assert 'select(.key | endswith("_PROD") | not)' in run["github-variables"]
    assert ids.index("github-environment-development") < ids.index("github-variables")


def test_one_region_everywhere() -> None:
    # infra/environments.json names the Region the runbook's AWS CLI calls
    # use; the stack, bootstrap, the deploy workflow and every backend must
    # agree with it, or a command would look for the stack in another Region.
    region = json.loads((INFRA / "environments.json").read_text())["region"]
    assert _variable_default(STACK_TF["variables.tf"], "region") == region
    assert _variable_default(BOOTSTRAP_TF["variables.tf"], "region") == region
    deploy = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text())
    assert deploy["env"]["TF_VAR_region"] == region
    for backend in [*(INFRA / "backend").glob("*.s3.tfbackend"), INFRA / "bootstrap" / "backend" / "bootstrap.s3.tfbackend"]:
        assert re.search(rf'(?m)^region\s*=\s*"{region}"$', backend.read_text()), backend.name


def test_social_sign_in_is_detached_before_it_is_deleted() -> None:
    """Switching the providers off updates the user pool and the app client first.

    By default Terraform deletes what is gone from the configuration before it updates what
    referred to it. The pool would then name a deleted function, and Cognito refuses every
    password sign-up while it does. No Terraform test can see the order of an apply.
    """
    for file, resource_type, name in [
        ("signin_link.tf", "aws_lambda_function", "signin_link"),
        ("signin_link.tf", "aws_lambda_permission", "signin_link_cognito"),
        ("cognito.tf", "aws_cognito_identity_provider", "google"),
        ("cognito.tf", "aws_cognito_identity_provider", "apple"),
    ]:
        block = re.search(rf'^resource "{resource_type}" "{name}" {{$(.*?)^}}$', STACK_TF[file], re.M | re.S)
        assert block, f"{resource_type}.{name}"
        assert re.search(r"^    create_before_destroy = true$", block[1], re.M), f"{resource_type}.{name}"
