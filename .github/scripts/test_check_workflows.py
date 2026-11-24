"""Tests for check_workflows.py. Run: pytest .github/scripts"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml

import check_workflows

REPO_ROOT = Path(__file__).resolve().parents[2]


def problems(source: str) -> list[str]:
    workflow = yaml.safe_load(textwrap.dedent(source))
    return check_workflows.problems_in(workflow, "test.yml", REPO_ROOT)


def test_the_repository_workflows_pass() -> None:
    assert check_workflows.main(REPO_ROOT) == 0


# The apply job before the fix: the plan list was downloaded to
# <workspace>/reviewed while the diff ran in infra/ and read infra/reviewed.
BROKEN_APPLY_JOB = """
    jobs:
      apply:
        runs-on: ubuntu-latest
        defaults:
          run:
            working-directory: infra
        steps:
          - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
            with:
              name: plan-changes
              path: reviewed
          - name: Require the plan that was reviewed
            run: diff -u reviewed/plan-changes.json plan-changes.json
"""


def test_the_original_deploy_bug_is_caught() -> None:
    found = problems(BROKEN_APPLY_JOB)
    assert any("artifact path 'reviewed' is relative" in p for p in found), found


def test_a_relative_read_of_an_absolute_download_from_another_directory_is_caught() -> None:
    found = problems(
        """
        jobs:
          apply:
            runs-on: ubuntu-latest
            defaults:
              run:
                working-directory: infra
            steps:
              - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
                with:
                  name: plan-changes
                  path: ${{ github.workspace }}/reviewed
              - run: diff -u reviewed/plan-changes.json plan-changes.json
        """
    )
    assert found == [
        "test.yml: job apply, step 2 (run): 'reviewed/plan-changes.json' names the downloaded 'reviewed' directory "
        "but, from working directory 'infra', does not resolve to $GITHUB_WORKSPACE/reviewed"
    ]


@pytest.mark.parametrize(
    "reader",
    [
        'diff -u "$RUNNER_TEMP/reviewed/plan-changes.json" plan-changes.json',
        'diff -u "${RUNNER_TEMP}/reviewed/plan-changes.json" plan-changes.json',
    ],
)
def test_reading_a_download_through_its_absolute_root_passes(reader: str) -> None:
    assert (
        problems(
            f"""
            jobs:
              apply:
                runs-on: ubuntu-latest
                defaults:
                  run:
                    working-directory: infra
                steps:
                  - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
                    with:
                      name: plan-changes
                      path: ${{{{ runner.temp }}}}/reviewed
                  - run: {reader}
            """
        )
        == []
    )


def test_a_relative_read_that_resolves_to_the_download_passes() -> None:
    assert (
        problems(
            """
            jobs:
              plan:
                runs-on: ubuntu-latest
                defaults:
                  run:
                    working-directory: infra
                steps:
                  - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
                    with:
                      name: lambda-package
                      path: ${{ github.workspace }}/backend/dist
                  - run: unzip -l ../backend/dist/lambda.zip
            """
        )
        == []
    )


def test_a_relative_upload_path_is_caught() -> None:
    found = problems(
        """
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
                with:
                  name: lambda-package
                  path: backend/dist/lambda.zip
        """
    )
    assert len(found) == 1 and "artifact path 'backend/dist/lambda.zip' is relative" in found[0]


def test_missing_working_directories_and_files_are_caught() -> None:
    found = problems(
        """
        defaults:
          run:
            working-directory: no-such-root
        jobs:
          build:
            runs-on: ubuntu-latest
            defaults:
              run:
                working-directory: no-such-dir
            steps:
              - run: "true"
                working-directory: also-missing
              - uses: actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1
                with:
                  cache-dependency-path: frontend/no-such-lock.yaml
        """
    )
    assert len(found) == 4, found


def test_a_job_left_out_of_the_ci_ok_gate_is_caught() -> None:
    found = problems(
        """
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - run: "true"
          secrets:
            runs-on: ubuntu-latest
            steps:
              - run: "true"
          ci-ok:
            needs: [build]
            if: always()
            runs-on: ubuntu-latest
            steps:
              - run: "true"
        """
    )
    assert found == ["test.yml: job ci-ok: needs does not list 'secrets', so its result never gates a merge"]


def test_a_ci_ok_gate_that_skips_after_a_failure_is_caught() -> None:
    found = problems(
        """
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - run: "true"
          ci-ok:
            needs: build
            runs-on: ubuntu-latest
            steps:
              - run: "true"
        """
    )
    assert found == [
        "test.yml: job ci-ok: runs only when every needed job succeeded; it needs if: always() so a failure fails it"
    ]


# The deploy roles trust workflow_ref, the workflow that runs. A job that
# calls a reusable workflow keeps the caller's claims (GitHub: "the standard
# claims that contain information about the calling workflow"), so a
# reusable workflow from anywhere, called by deploy.yml with an OIDC token,
# would get a token the roles accept. Not one such call may exist where a
# token can be requested, nor in the deploy workflow at all.
def problems_named(source: str, name: str) -> list[str]:
    workflow = yaml.safe_load(textwrap.dedent(source))
    return check_workflows.problems_in(workflow, name, REPO_ROOT)


CALLS_A_REUSABLE_WORKFLOW = """
    permissions: {}
    jobs:
      plan:
        runs-on: ubuntu-latest
        permissions:
          id-token: write
        steps:
          - run: "true"
      helper:
        uses: someone-else/automation/.github/workflows/oidc.yml@main
        permissions:
          id-token: write
"""


def test_a_reusable_workflow_call_where_a_token_can_be_requested_is_caught() -> None:
    found = problems(CALLS_A_REUSABLE_WORKFLOW)
    assert found == [
        "test.yml: job helper calls the reusable workflow someone-else/automation/.github/workflows/oidc.yml@main "
        "in a workflow that can request an OIDC token; the called jobs would carry this workflow's workflow_ref, "
        "which the AWS deploy roles trust (infra/README.md, Deploy roles)"
    ]


@pytest.mark.parametrize(
    "permissions",
    [
        "permissions: write-all",
        "permissions:\n  id-token: write",
        # No permissions key: the token gets the repository's default
        # permissions, which this check cannot see, so it counts as able.
        "",
    ],
)
def test_every_way_of_granting_a_token_counts(permissions: str) -> None:
    source = f"""
{permissions}
jobs:
  helper:
    uses: ./.github/workflows/other.yml
"""
    assert len(problems(source)) == 1


def test_the_deploy_workflow_may_never_call_a_reusable_workflow() -> None:
    found = problems_named(
        """
        permissions: {}
        jobs:
          lint:
            uses: ./.github/workflows/lint.yml
            permissions:
              contents: read
        """,
        check_workflows.TRUSTED_DEPLOY_WORKFLOW,
    )
    assert len(found) == 1 and "calls the reusable workflow ./.github/workflows/lint.yml" in found[0], found


def test_a_reusable_call_without_any_token_elsewhere_passes() -> None:
    assert (
        problems(
            """
            permissions: {}
            jobs:
              lint:
                uses: ./.github/workflows/lint.yml
                permissions:
                  contents: read
            """
        )
        == []
    )


def test_the_trusted_deploy_workflow_is_the_one_bootstrap_trusts() -> None:
    variables = (REPO_ROOT / "infra" / "bootstrap" / "variables.tf").read_text()
    block = variables.split('variable "github_deploy_workflow" {')[1].split("\n}\n")[0]
    assert f'default     = "{check_workflows.TRUSTED_DEPLOY_WORKFLOW}"' in block
