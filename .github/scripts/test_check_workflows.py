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
