"""The first deploy runbook runs as written, stops on any failure, and never prints a secret.

infra/runbooks/dev-first-deploy.yml is pasted step by step into an
interactive bash (macOS's /bin/bash 3.2 included) by the owner.
test_environments.py keeps it equal to the README; these tests check what
pasting it does:

- every step is one subshell under set -euo pipefail that loads runbook.env,
  goes to the repository root and checks the AWS account first, and no line
  uses a pattern that lets a failure pass unseen;
- every directory and file a step names exists in the tree (the `cd`s are
  executed against the real checkout, from outside it);
- every AWS CLI call names the Region, and no `!` can trigger history
  expansion;
- nothing can deploy before the owner's first apply and the role pin, the
  repository is protected before anything is armed, and production is
  compared with its baseline right after the first build;
- no step, helper script or README command prints a secret or a response
  that holds one;
- the helper scripts (pin merge, production snapshot and rollback, account
  check, S3 existence check, run lookup) behave as the runbook relies on,
  with stubbed aws, gh and curl.
Run: pytest .github/scripts
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = yaml.safe_load((REPO_ROOT / "infra" / "runbooks" / "dev-first-deploy.yml").read_text())
STEPS = RUNBOOK["steps"]
IDS = [s["id"] for s in STEPS]
RUN = {s["id"]: s["run"] for s in STEPS}
RUNBOOKS = REPO_ROOT / "infra" / "runbooks"
MERGE = REPO_ROOT / "infra" / "bootstrap" / "scripts" / "merge-stack-resources.sh"
SNAPSHOT = RUNBOOKS / "prod-snapshot.sh"
ROLLBACK = RUNBOOKS / "prod-rollback.sh"
REQUIRE_ACCOUNT = RUNBOOKS / "require-account.sh"
S3_EXISTS = RUNBOOKS / "s3-object-exists.sh"
WAIT_FOR_RUN = RUNBOOKS / "wait-for-run.sh"
CHECK_ROUTES = RUNBOOKS / "check-site-routes.sh"
SCRIPTS = [MERGE, SNAPSHOT, ROLLBACK, REQUIRE_ACCOUNT, S3_EXISTS, WAIT_FOR_RUN, CHECK_ROUTES]
README_SH = re.findall(r"(?ms)^ *```sh\n(.*?)^ *```", (REPO_ROOT / "infra" / "README.md").read_text())
# macOS's own bash (3.2) where it exists, as the operator may run it.
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"

STRICT = "( set -euo pipefail"
LOAD = '. "$HOME/.config/phishai/runbook.env"'
START = 'cd "$PHISHAI_REPO"'
ACCOUNT = "infra/runbooks/require-account.sh"
SUBSHELL_CD = re.compile(r"\(cd ([^ &)]+) &&")
CHDIR = re.compile(r"-chdir=(\S+)")


def _needs(*tools: str) -> None:
    for tool in tools:
        if shutil.which(tool) is None:
            pytest.skip(f"{tool} is not installed")


def _trap(step_id: str) -> str:
    return f"""trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: {step_id}" >&2; fi' EXIT"""


def _head(step_id: str) -> list[str]:
    if step_id == IDS[0]:
        return ["set +H", STRICT, _trap(step_id)]
    return [STRICT, _trap(step_id), LOAD, START, ACCOUNT]


LAST = ")"


def _body(step_id: str, script: str) -> list[tuple[int, str]]:
    """The step's own commands (after its fixed head, before its last line), heredoc text and comments left out."""
    lines = script.splitlines()
    head = 3 if step_id == IDS[0] else 5
    body = []
    heredoc = None
    for number, line in enumerate(lines[head:-1], start=head + 1):
        if heredoc is not None:
            if line.strip() == heredoc:
                heredoc = None
            continue
        match = re.search(r"<<'?(\w+)'?\s*$", line)
        if match:
            heredoc = match.group(1)
        if line.strip().startswith("#"):
            continue
        body.append((number, line))
    return body


def _outside_single_quotes(line: str) -> str:
    """The line with every single quoted part replaced by ''; what bash expands."""
    out, quote = [], None
    for char in line:
        if quote == "'":
            if char == "'":
                quote = None
                out.append("''")
            continue
        if char == "'" and quote is None:
            quote = "'"
            continue
        if char == '"':
            quote = None if quote == '"' else '"'
        out.append(char)
    return "".join(out)


def _unquoted(line: str) -> str:
    """The line with every quoted part (single or double) replaced by ''; its shell operators only."""
    out, quote = [], None
    for char in line:
        if quote:
            if char == quote:
                quote = None
                out.append("''")
            continue
        if char in "'\"":
            quote = char
            continue
        out.append(char)
    return "".join(out)


def _logical_lines(script: str) -> list[str]:
    return script.replace("\\\n", " ").splitlines()


# -- Strict mode and failure handling --------------------------------------


@pytest.mark.parametrize("step_id", IDS)
def test_every_step_is_one_strict_subshell_that_checks_the_account_first(step_id: str) -> None:
    # Never `( ... ) || ...`: bash ignores set -e inside a command whose
    # status is tested, so every failure inside the subshell would pass.
    lines = RUN[step_id].splitlines()
    assert lines[: len(_head(step_id))] == _head(step_id)
    assert lines[-1] == LAST
    assert sum(1 for line in lines if line.startswith("trap ")) == 1 or step_id == "verify-tokens", "one EXIT trap reports the failure"
    for line in lines[len(_head(step_id)) :]:
        if line.lstrip().startswith("trap "):
            assert f"STEP FAILED: {step_id}" in line and 'exit "$rc"' in line, "a later trap must keep reporting the failure"


def _failure_problems(step_id: str, script: str) -> list[str]:
    found = []
    for number, line in _body(step_id, script):
        where = f"{step_id} line {number}: {line.strip()}"
        code = _outside_single_quotes(line)
        operators = _unquoted(line)
        condition = re.match(r"(if|elif|while|until)\b", operators.strip()) is not None
        substitutions = len(re.findall(r"\$\((?!\()", code))
        if substitutions and not (substitutions == 1 and re.fullmatch(r'\s*[A-Za-z_][A-Za-z0-9_]*="?\$\(.*\)"?\s*', code)):
            found.append(f"{where}: a command substitution outside a plain assignment hides its failure")
        if "`" in code:
            found.append(f"{where}: backticks")
        if "<(" in code:
            found.append(f"{where}: process substitution hides its failure")
        if re.search(r"\|\|\s*(true|:)\b", code):
            found.append(f"{where}: || true swallows a failure")
        if "||" in operators and not condition and not re.search(r"\|\|\s*\{.*\bexit 1\b", operators):
            found.append(f"{where}: || outside a condition or an explicit failure")
        if "&&" in operators and not condition and not re.search(r"^\s*\(cd [^ &)]+ &&", operators):
            found.append(f"{where}: && outside a condition or a cd subshell")
        for match in re.finditer(r";(?!;)", operators):
            follows = operators[match.end() :].lstrip()
            if not re.match(r"(then|do|done|fi|else|elif|exit|esac|\}|false\b|;)", follows) and operators[match.start() - 1] != ";":
                found.append(f"{where}: ; between commands")
                break
        if re.search(r"\bgrep\b[^|]*\s-[a-zA-Z]*q", code):
            found.append(f"{where}: grep -q can end a pipeline early (SIGPIPE under pipefail)")
    return found


def test_the_original_failure_swallowing_is_caught() -> None:
    old = "\n".join(
        [
            *_head("x"),
            "infra/runbooks/prod-snapshot.sh ~/phishai-after",
            'diff -r ~/phishai-baseline ~/phishai-after && echo "production unchanged" || echo "PRODUCTION CHANGED"',
            'curl -sS https://x | grep -ic origin || true',
            'POOL=$(terraform output -raw a); CLIENT=$(terraform output -raw b)',
            'read -r A B < <(python -c x)',
            'export TF_VAR_x=$(cat f)',
            LAST,
        ]
    )
    found = _failure_problems("x", old)
    for expected in ("|| outside", "|| true", "; between", "process substitution", "command substitution outside"):
        assert any(expected in p for p in found), (expected, found)


@pytest.mark.parametrize("step_id", IDS)
def test_no_step_lets_a_failure_pass_unseen(step_id: str) -> None:
    assert _failure_problems(step_id, RUN[step_id]) == []


@pytest.mark.parametrize("step_id", IDS)
def test_every_step_is_valid_bash(step_id: str) -> None:
    result = subprocess.run([BASH, "-n"], input=RUN[step_id], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_a_failed_command_fails_the_step_loudly() -> None:
    # The step shape itself: a failure inside a pipeline or a substitution
    # stops the step and reports it, without killing the operator's shell.
    script = "\n".join([STRICT, _trap("probe"), "x=$(false | cat)", "echo reached", LAST]) + '\necho "shell-alive $?"\n'
    result = subprocess.run([BASH, "-c", script], capture_output=True, text=True)
    assert "reached" not in result.stdout
    assert "STEP FAILED: probe" in result.stderr and "shell-alive 1" in result.stdout


def test_the_wrapper_this_replaced_would_have_let_the_failure_pass() -> None:
    # Why no step is `( ... ) || { ...; }`: set -e is off inside it.
    script = "\n".join([STRICT, "x=$(false | cat)", "echo reached", ') || { echo "STEP FAILED" >&2; false; }'])
    result = subprocess.run([BASH, "-c", script], capture_output=True, text=True)
    assert "reached" in result.stdout


# -- History expansion -----------------------------------------------------


def _history_problems(name: str, script: str) -> list[str]:
    found = []
    for number, line in enumerate(script.splitlines(), start=1):
        code = _outside_single_quotes(line)
        for match in re.finditer(r"!", code):
            follows = code[match.end() : match.end() + 1]
            if follows not in ("", " ", "\t", "="):
                found.append(f"{name} line {number}: ! can trigger history expansion: {line.strip()}")
    return found


def test_the_original_history_expansion_is_caught() -> None:
    assert _history_problems("x", 'TEST_PW="Aa1!$(openssl rand -hex 12)"') != []
    assert _history_problems("x", "TEST_PW='Aa1!'\"$random\"") == []
    assert _history_problems("x", 'if ! printf x; then') == []


@pytest.mark.parametrize("step_id", IDS)
def test_no_step_can_trigger_history_expansion(step_id: str) -> None:
    assert _history_problems(step_id, RUN[step_id]) == []


# -- Region and account -----------------------------------------------------

GLOBAL_SERVICES = {"iam"}


def _region_problems(name: str, script: str) -> list[str]:
    found = []
    for line in _logical_lines(script):
        if line.strip().startswith("#"):
            continue
        for match in re.finditer(r"(?:^|[\s(|'\"$;&])aws\s+([a-z0-9-]+)\b", line):
            service = match.group(1)
            command = re.split(r"\||&&|;", line[match.end() :])[0]
            if service not in GLOBAL_SERVICES and "--region" not in command:
                found.append(f"{name}: aws {service} without --region: {line.strip()}")
    return found


def test_the_original_unspecified_region_is_caught() -> None:
    assert _region_problems("x", 'APP_ID=$(aws amplify list-apps --query "apps[].appId" --output text)') != []
    assert _region_problems("x", "aws iam list-open-id-connect-providers --output json") == []


@pytest.mark.parametrize("step_id", IDS)
def test_every_aws_call_of_a_step_names_the_region(step_id: str) -> None:
    assert _region_problems(step_id, RUN[step_id]) == []


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_every_aws_call_of_a_helper_script_names_the_region(script: Path) -> None:
    text = script.read_text()
    # The snapshot's amplify() wrapper adds the Region to every call it makes.
    if script == SNAPSHOT:
        assert 'aws amplify "$@" --region "$AWS_REGION"' in text
        text = text.replace('aws amplify "$@" --region "$AWS_REGION"', "")
    assert _region_problems(script.name, text) == []


@pytest.mark.parametrize("index", range(len(README_SH)))
def test_every_aws_call_in_the_readme_names_the_region(index: int) -> None:
    assert _region_problems(f"README block {index}", README_SH[index]) == []


def test_the_region_and_account_come_from_the_operator_and_environments_json() -> None:
    prerequisites = RUN["prerequisites"]
    assert "region=$(jq -r .region infra/environments.json)" in prerequisites
    assert 'export AWS_PROFILE="$profile" AWS_REGION="$region" AWS_DEFAULT_REGION="$region"' in prerequisites
    assert prerequisites.index('if [ "$account" != "$expected" ]') < prerequisites.index("git fetch origin")
    for name in ("AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION", "EXPECTED_ACCOUNT_ID"):
        assert name in prerequisites.split("runbook.env")[0], name


# -- Working directories -------------------------------------------------


def _directory_problems(step_id: str, script: str) -> list[str]:
    found = []
    for number, line in _body(step_id, script):
        code = line.split(" #", 1)[0]
        if step_id == IDS[0] and line.strip() == 'cd "$repo_root"':
            continue
        for match in re.finditer(r"(?<![\w./-])cd(?=\s)", code):
            if match.start() > 0 and code[match.start() - 1] == "(" and SUBSHELL_CD.match(code, match.start() - 1):
                continue
            found.append(f"{step_id} line {number}: cd outside a ( ... ) subshell: {line.strip()}")
    return found


def test_the_original_directory_bug_is_caught() -> None:
    old_dev_first_apply = "\n".join([*_head("dev-first-apply"), "(cd backend && ./scripts/build_lambda.sh)", "cd infra", "terraform apply dev.tfplan", "cd ../..", LAST])
    found = _directory_problems("dev-first-apply", old_dev_first_apply)
    assert any("cd infra" in p for p in found) and any("cd ../.." in p for p in found)


@pytest.mark.parametrize("step_id", IDS)
def test_no_step_changes_directory_but_in_a_subshell(step_id: str) -> None:
    assert _directory_problems(step_id, RUN[step_id]) == []


def _resolution_script(script: str) -> Iterator[str]:
    """Shell that enters every directory the step enters, and tests every file it names relative to one."""
    for line in _logical_lines(script):
        if line.strip() == START:
            yield 'cd "$PHISHAI_REPO" || exit 1'
        for directory in SUBSHELL_CD.findall(line):
            yield f'(cd "$PHISHAI_REPO" && cd {directory}) || {{ echo "missing directory {directory}"; exit 1; }}'
        for directory in CHDIR.findall(line):
            yield f'[ -d "$PHISHAI_REPO/{directory}" ] || {{ echo "missing directory {directory}"; exit 1; }}'
            for flag, value in re.findall(r"-(backend-config|var-file)=([^\s\"=]+)(?=\s|$)", line):
                yield f'[ -f "$PHISHAI_REPO/{directory}/{value}" ] || {{ echo "missing {flag} {directory}/{value}"; exit 1; }}'
        for program in re.findall(r"(?:^|[|;&]\s*|=\$\()((?:infra|backend)/[\w./-]+\.sh)\b", line.strip()):
            yield f'[ -x "$PHISHAI_REPO/{program}" ] || {{ echo "missing script {program}"; exit 1; }}'
        for target in re.findall(r"> (infra/[\w./-]+)", line):
            yield f'[ -d "$PHISHAI_REPO/$(dirname {target})" ] || {{ echo "missing directory for {target}"; exit 1; }}'
        for target in re.findall(r"^\s*([a-z_]+_file)=(infra/[\w./-]+)$", line):
            yield f'[ -d "$PHISHAI_REPO/$(dirname {target[1]})" ] || {{ echo "missing directory for {target[1]}"; exit 1; }}'


@pytest.mark.parametrize("step_id", IDS)
def test_every_directory_and_relative_file_a_step_names_exists(step_id: str) -> None:
    script = "\n".join(_resolution_script(RUN[step_id]))
    result = subprocess.run(
        [BASH, "-c", script],
        cwd=tempfile.gettempdir(),  # anywhere but the repository: each step must get there itself
        env={"PATH": os.environ["PATH"], "PHISHAI_REPO": str(REPO_ROOT)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_resolution_check_catches_a_wrong_path() -> None:
    script = "\n".join(_resolution_script(f"{START}\n(cd infra/no-such-dir && true)\nterraform -chdir=infra plan -var-file=environments/nope.tfvars"))
    result = subprocess.run([BASH, "-c", script], env={"PATH": os.environ["PATH"], "PHISHAI_REPO": str(REPO_ROOT)}, capture_output=True, text=True)
    assert result.returncode != 0


def test_the_first_step_records_the_repository_root() -> None:
    assert "repo_root=$(git rev-parse --show-toplevel)" in RUN[IDS[0]]
    assert "printf 'export %s=%q\\n' PHISHAI_REPO \"$repo_root\"" in RUN[IDS[0]]


# -- Order -----------------------------------------------------------------


def test_the_repository_is_protected_before_any_role_exists() -> None:
    first_role = IDS.index("bootstrap-apply")
    assert IDS.index("branch-protection") < first_role
    assert IDS.index("github-environment-development") < first_role


def test_the_oidc_provider_is_decided_before_bootstrap_s_first_apply() -> None:
    assert IDS.index("github-oidc-provider") < IDS.index("bootstrap-apply")
    script = RUN["github-oidc-provider"]
    assert "aws iam list-open-id-connect-providers" in script
    assert "infra/bootstrap/github-oidc-provider.auto.tfvars.json" in script
    assert 'if [ -f "$choice_file" ]; then' in script, "decided once, never re-guessed"


def test_nothing_can_deploy_before_the_first_apply_and_the_pin() -> None:
    assert IDS.index("dev-first-apply") < IDS.index("bootstrap-pin-dev") < IDS.index("github-variables") < IDS.index("first-dev-build")
    armed = IDS.index("github-variables")
    for step_id in IDS[:armed]:
        assert "gh variable set" not in RUN[step_id], step_id


def test_the_trust_is_checked_against_real_claims_before_anything_relies_on_it() -> None:
    assert IDS.index("oidc-subject-template") < IDS.index("oidc-claims") < IDS.index("github-variables")
    assert "gh workflow run oidc-claims.yml" in RUN["oidc-claims"]


def test_production_is_checked_right_after_the_first_build() -> None:
    assert IDS.index("verify-prod-after-first-build") == IDS.index("first-dev-build") + 1
    for step_id in ("dev-first-apply", "verify-prod-after-first-build", "verify-prod-unchanged"):
        script = RUN[step_id]
        snapshot = re.search(r"(?m)^infra/runbooks/prod-snapshot.sh (~/phishai-after\S*)$", script)
        assert snapshot, step_id
        # The diff compares the snapshot this step just took, and the step
        # cannot reach it unless the snapshot succeeded (strict mode).
        assert f"if diff -r ~/phishai-baseline {snapshot.group(1)}; then" in script, step_id
        assert script.index(snapshot.group(0)) < script.index("if diff -r"), step_id
        assert "PRODUCTION CHANGED" in script and "exit 1" in script.split("PRODUCTION CHANGED")[1], step_id


def test_the_baseline_is_taken_once_and_never_overwritten() -> None:
    assert "infra/runbooks/prod-snapshot.sh --once ~/phishai-baseline" in RUN["baseline-prod"]
    for step_id, script in RUN.items():
        if step_id != "baseline-prod":
            assert not re.search(r"prod-snapshot.sh[^\n]*~/phishai-baseline", script), step_id


def test_the_branch_protection_step_protects_dev_and_main() -> None:
    script = RUN["branch-protection"]
    assert "for branch in dev main" in script
    body = json.loads(script.split("<<'JSON'\n")[1].split("\nJSON\n")[0])
    assert body["required_status_checks"]["checks"] == [{"context": "ci-ok"}]
    assert body["required_pull_request_reviews"]["required_approving_review_count"] == 0
    assert body["enforce_admins"] is True
    assert body["allow_force_pushes"] is False and body["allow_deletions"] is False


def test_the_pin_merges_and_never_overwrites() -> None:
    script = RUN["bootstrap-pin-dev"]
    assert "infra/bootstrap/scripts/merge-stack-resources.sh dev" in script
    assert "> infra/bootstrap/stack-resources.auto.tfvars.json" not in script and "jq -n" not in script


def test_the_dispatched_run_is_the_one_watched() -> None:
    for step_id, workflow in (("first-dev-build", "deploy.yml"), ("oidc-claims", "oidc-claims.yml")):
        script = RUN[step_id]
        assert f'run=$(infra/runbooks/wait-for-run.sh {workflow} "$since")' in script, step_id
        assert script.index("since=$(date -u") < script.index(f"gh workflow run {workflow}"), step_id


def test_every_verify_step_checks_its_result() -> None:
    for step_id in IDS:
        if step_id.startswith("verify-"):
            assert "exit 1" in RUN[step_id], f"{step_id} prints a result without failing on a wrong one"


# -- Requests to the API match the contract -----------------------------------

CONTRACT = yaml.safe_load((REPO_ROOT / "api" / "openapi.yaml").read_text())
API_URL = re.compile(r"""https://api[\w.-]*\.phishai\.co(?P<path>/[^\s"'?]*)(?:\?(?P<query>[^\s"']*))?""")
# What would make a request something other than the plain GET these checks model.
NOT_A_GET = re.compile(r"(?<![\w-])(-X|--request|-d|--data[\w-]*|--json|-F|--form|-T|--upload-file)(?![\w-])")


def _resolve(node: object) -> object:
    """Follow local $refs of the contract (#/components/...) until a real node."""
    while isinstance(node, dict) and "$ref" in node:
        target: object = CONTRACT
        for part in str(node["$ref"]).removeprefix("#/").split("/"):
            target = target[part]  # type: ignore[index]
        node = target
    return node


def _operation(path: str) -> tuple[dict[str, object], dict[str, object]] | None:
    for template, item in CONTRACT["paths"].items():
        if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", re.escape(template).replace(r"\{", "{").replace(r"\}", "}")), path):
            return item, item.get("get")  # type: ignore[return-value]
    return None


ASSIGNED_URL = re.compile(r"""(?m)^[ \t]*(\w+)=["']?(https?://[^"'\s]+)["']?[ \t]*$""")
# Variables a runbook step may use in a curl address: the dev site, which is
# not the API (the runbook.env the step loads defines it).
SITE_VARIABLES = ("$DEV_URL", "${DEV_URL}")


def _curl_lines(script: str) -> list[str]:
    """The step's curl commands with backslash continuations joined and the
    URLs it assigns to variables substituted in."""
    joined = re.sub(r"\\\n[ \t]*", " ", script)
    for name, url in ASSIGNED_URL.findall(joined):
        joined = re.sub(rf"\$\{{{name}\}}|\${name}\b", lambda _: url, joined)
    return [line for line in joined.splitlines() if re.search(r"(?<![\w-])curl\b", line)]


def _contract_problems(name: str, script: str) -> list[str]:
    """Every request to the API in a step is a call the contract allows: the
    operation exists for GET, every required query parameter is sent with a
    value the contract allows, no undeclared one is sent, and the very curl
    command of a route that needs a token sends one. A request whose address
    cannot be read (built from a variable the step does not assign a literal
    URL to) fails, it is never skipped."""
    problems = []
    for line in _curl_lines(script):
        found_here = list(API_URL.finditer(line))
        if not found_here:
            command = re.split(r"\s\|\s|\)", line.split("curl", 1)[1])[0].strip()
            address = command.split()[-1].strip("\"'") if command.split() else ""
            if "$" in address and not address.startswith(SITE_VARIABLES):
                problems.append(f"{name}: the request address {address} is built from a variable the contract check cannot resolve")
            continue
        for found in found_here:
            where = f"{name}: {found.group(0)}"
            lookup = _operation(found.group("path"))
            if lookup is None:
                problems.append(f"{where}: no such path in api/openapi.yaml")
                continue
            item, operation = lookup
            if NOT_A_GET.search(line):
                problems.append(f"{where}: the request sends something other than a plain GET, which this check does not model")
                continue
            if operation is None:
                problems.append(f"{where}: the contract has no GET for this path")
                continue
            declared = {}
            for parameter in [*item.get("parameters", []), *operation.get("parameters", [])]:  # type: ignore[union-attr]
                parameter = _resolve(parameter)
                if parameter["in"] == "query":  # type: ignore[index]
                    declared[parameter["name"]] = parameter  # type: ignore[index]
            sent: dict[str, str] = {}
            for pair in filter(None, (found.group("query") or "").split("&")):
                key, _, value = pair.partition("=")
                sent[key] = value
            for key, parameter in declared.items():
                if parameter.get("required") and key not in sent:
                    problems.append(f"{where}: the contract requires the query parameter {key}")
            for key, value in sent.items():
                if key not in declared:
                    problems.append(f"{where}: the contract does not declare the query parameter {key}")
                    continue
                allowed = _resolve(declared[key]["schema"]).get("enum")  # type: ignore[union-attr,index]
                if allowed is not None and value not in allowed:
                    problems.append(f"{where}: {key}={value} is not one of {allowed}")
            secured = operation.get("security", CONTRACT.get("security", []))
            if secured and not re.search(r"(?i)authorization", line):
                problems.append(f"{where}: the route needs a token and this request sends none")
    return problems


def test_the_runbook_calls_the_api_as_the_contract_requires() -> None:
    called = [step_id for step_id in IDS if API_URL.search(RUN[step_id])]
    assert "verify-api" in called and "verify-tokens" in called, called
    for step_id in called:
        assert _contract_problems(step_id, RUN[step_id]) == [], step_id


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        # The first deploy's mistake: the demo list without its required type.
        ("curl -sS https://api-dev.phishai.co/v1/demo/scenarios", "requires the query parameter type"),
        ('curl -sS "https://api-dev.phishai.co/v1/demo/scenarios?type=sms"', "type=sms is not one of"),
        ('curl -sS "https://api-dev.phishai.co/v1/demo/scenarios?type=email&limit=1"', "does not declare the query parameter limit"),
        ("curl -sS https://api-dev.phishai.co/v1/nowhere", "no such path"),
        ("curl -sS https://api-dev.phishai.co/v1/me/progress", "needs a token"),
        ('curl -sS -X POST "https://api-dev.phishai.co/v1/demo/scenarios?type=email"', "other than a plain GET"),
        ("curl -sS https://api-dev.phishai.co/v1/scenarios", "no GET for this path"),
        # A continued command is one command.
        ('curl -sS \\\n  -X POST \\\n  "https://api-dev.phishai.co/v1/demo/scenarios?type=email"', "other than a plain GET"),
        # A variable the step assigns is resolved, so its request is still checked.
        ('url=https://api-dev.phishai.co/v1/demo/scenarios\ncurl -sS "$url"', "requires the query parameter type"),
        # A request built from anything else is a failure, not a skip.
        ('curl -sS "$base/v1/demo/scenarios?type=email"', "cannot resolve"),
        ('curl -sS "$(printf %s "$x")"', "cannot resolve"),
        # The token must be sent by the request that needs it, not by another one in the step.
        ('curl -sS -H "Authorization: Bearer t" https://api-dev.phishai.co/v1/demo/scenarios?type=email\ncurl -sS https://api-dev.phishai.co/v1/me/progress', "needs a token"),
    ],
)
def test_a_request_that_does_not_match_the_contract_is_caught(script: str, expected: str) -> None:
    assert any(expected in problem for problem in _contract_problems("x", script)), _contract_problems("x", script)


def test_a_request_that_matches_the_contract_passes() -> None:
    assert _contract_problems("x", 'curl -sS "https://api-dev.phishai.co/v1/demo/scenarios?type=voice"') == []
    assert _contract_problems("x", 'curl -sS -H "Authorization: Bearer t" https://api-dev.phishai.co/v1/me/progress') == []
    assert _contract_problems("x", 'u="https://api-dev.phishai.co/v1/demo/scenarios?type=web"\ncurl -sS "$u"') == []
    # The dev site is not the API: its curl commands are not API requests.
    assert _contract_problems("x", 'curl -K - -sS "$DEV_URL/"') == []


INDEX = '<html><script type="module" crossorigin src="/assets/index-AbCd1234.js"></script><body><div id="root"></div></body></html>'
OTHER_INDEX = INDEX.replace("AbCd1234", "ZzZz9999")
SITE = "https://site.example"
HTML = "text/html; charset=utf-8"

ROUTES_CURL = """#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
sys.stdin.read()
url = args[-1]
mode = "follow" if "-L" in args else "nofollow"
routes = json.load(open(os.environ["STUB_ROUTES"]))
answer = routes.get(url, {}).get(mode)
if answer is None:
    sys.stderr.write("curl: (7) stub: no route for " + url + "\\n")
    sys.exit(7)
status, redirects, final, ctype, body = answer
sys.stdout.write(body + "\\n" + f"{status} {redirects} {final or url} {ctype}")
"""


def _route(status: int = 200, redirects: int = 0, final: str = "", ctype: str = HTML, body: str = INDEX) -> list[object]:
    return [status, redirects, final, ctype, body]


def _both(answer: list[object]) -> dict[str, list[object]]:
    return {"follow": answer, "nofollow": answer}


def _site(**overrides: dict[str, list[object]]) -> dict[str, dict[str, list[object]]]:
    routes = {
        f"{SITE}/": _both(_route()),
        f"{SITE}/app/progress": _both(_route()),
        f"{SITE}/app/progress/": _both(_route()),
        f"{SITE}/voiceovers/demo.mp3": _both(_route(ctype="audio/mpeg", body="")),
    }
    for key, value in overrides.items():
        routes[SITE + key] = value
    return routes


def _check(tmp_path: Path, routes: dict[str, object], *arguments: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    curl = bin_dir / "curl"
    curl.write_text(ROUTES_CURL)
    curl.chmod(0o755)
    table = tmp_path / "routes.json"
    table.write_text(json.dumps(routes))
    env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "STUB_ROUTES": str(table)}
    return subprocess.run(
        [BASH, str(CHECK_ROUTES), SITE, "/app/progress", *arguments], env=env, input='user = "x:y"\n', capture_output=True, text=True
    )


def test_a_strict_check_passes_a_site_that_serves_the_app_with_200_and_no_redirect(tmp_path: Path) -> None:
    result = _check(tmp_path, _site(), "strict", "/voiceovers/demo.mp3", "audio/mpeg")
    assert result.returncode == 0, result.stderr
    assert "no redirect" in result.stdout and "200 audio/mpeg" in result.stdout


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        # The legacy answer and every other status or redirect.
        ({"/app/progress": {"nofollow": _route(301, 0), "follow": _route(404, 1, f"{SITE}/app/progress/")}}, "expected 200 with no redirect"),
        ({"/app/progress": _both(_route(404))}, "expected 200 with no redirect"),
        ({"/app/progress/": _both(_route(500))}, "expected 200 with no redirect"),
        ({"/app/progress/": _both(_route(200, 1, f"{SITE}/app/progress"))}, "expected 200 with no redirect"),
        # Not the app: another page, a bare root element, another content type.
        ({"/app/progress": _both(_route(body=OTHER_INDEX))}, "not the deployed index"),
        ({"/app/progress": _both(_route(body='<div id="root"></div>'))}, "not the deployed index"),
        ({"/app/progress": _both(_route(body=INDEX + INDEX))}, "not the deployed index"),
        ({"/app/progress": _both(_route(ctype="application/json"))}, "not text/html"),
        # The home page itself is not an app.
        ({"/": _both(_route(body="<html></html>"))}, "not the app's index"),
        ({"/": _both(_route(500))}, "not 200 with none"),
        # The file.
        ({"/voiceovers/demo.mp3": _both(_route(500, ctype="audio/mpeg"))}, "not 200 with none"),
        ({"/voiceovers/demo.mp3": _both(_route(ctype=HTML))}, "not audio/mpeg"),
        ({"/voiceovers/demo.mp3": {"nofollow": _route(301), "follow": _route(ctype="audio/mpeg")}}, "not 200 with none"),
    ],
)
def test_a_strict_check_fails_anything_but_the_final_behaviour(tmp_path: Path, overrides: dict[str, object], message: str) -> None:
    result = _check(tmp_path, _site(**overrides), "strict", "/voiceovers/demo.mp3", "audio/mpeg")  # type: ignore[arg-type]
    assert result.returncode != 0 and message in result.stderr, (result.stdout, result.stderr)


def test_a_strict_check_fails_a_transport_error(tmp_path: Path) -> None:
    routes = _site()
    del routes[f"{SITE}/app/progress/"]
    result = _check(tmp_path, routes, "strict")
    assert result.returncode != 0 and "did not answer" in result.stderr


def test_three_server_errors_never_pass(tmp_path: Path) -> None:
    routes = _site(
        **{
            "/app/progress": _both(_route(500)),
            "/app/progress/": _both(_route(500)),
            "/voiceovers/demo.mp3": _both(_route(500)),
        }
    )
    assert _check(tmp_path, routes, "strict", "/voiceovers/demo.mp3", "audio/mpeg").returncode != 0


LEGACY = {"nofollow": _route(301, 0, ""), "follow": _route(404, 1, f"{SITE}/app/progress/")}


def test_the_legacy_gap_is_tolerated_only_in_its_one_documented_shape(tmp_path: Path) -> None:
    result = _check(tmp_path, _site(**{"/app/progress": LEGACY}), "legacy-gap")
    assert result.returncode == 0, result.stderr
    assert "KNOWN GAP" in result.stdout
    # The final rewrite rule is also fine in this mode.
    assert _check(tmp_path, _site(), "legacy-gap").returncode == 0
    # Dropping the slash is the other direction of the same transition.
    other = {"follow": _route(404, 1, f"{SITE}/app/progress"), "nofollow": _route(301)}
    assert _check(tmp_path, _site(**{"/app/progress": other}), "legacy-gap").returncode == 0


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        # The redirect that destroys the route, and one to another origin.
        (_route(404, 1, f"{SITE}/"), "only add or drop the trailing slash"),
        (_route(200, 1, f"{SITE}/"), "only add or drop the trailing slash"),
        (_route(404, 1, "https://elsewhere.example/app/progress/"), "only add or drop the trailing slash"),
        (_route(404, 1, f"{SITE}/app/progress/?next=/"), "only add or drop the trailing slash"),
        # Other statuses are not the known gap.
        (_route(500, 1, f"{SITE}/app/progress/"), "expected 200 or"),
        (_route(403, 0, f"{SITE}/app/progress"), "expected 200 or"),
        # The known status with anything but the deployed index.
        (_route(404, 1, f"{SITE}/app/progress/", ctype="application/json"), "not text/html"),
        (_route(404, 1, f"{SITE}/app/progress/", body="<html>Not Found</html>"), "not the deployed index"),
        (_route(404, 1, f"{SITE}/app/progress/", body=OTHER_INDEX), "not the deployed index"),
        (_route(404, 1, f"{SITE}/app/progress/", body='<div id="root"></div>'), "not the deployed index"),
    ],
)
def test_the_legacy_gap_check_fails_everything_else(tmp_path: Path, answer: list[object], message: str) -> None:
    result = _check(tmp_path, _site(**{"/app/progress": {"follow": answer, "nofollow": _route(301)}}), "legacy-gap")  # type: ignore[arg-type]
    assert result.returncode != 0 and message in result.stderr, (result.stdout, result.stderr)


@pytest.mark.parametrize("arguments", [(), ("lenient",)])
def test_the_check_refuses_a_missing_or_unknown_mode(tmp_path: Path, arguments: tuple[str, ...]) -> None:
    assert _check(tmp_path, _site(), *arguments).returncode != 0


def _deep_link_step_tail(tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run the deep link step from its mode gate on, with the shared check replaced by one that prints its arguments."""
    script = RUN["verify-deep-link"]
    tail = script[script.index('case "${SPA_REWRITE_APPLIED:-yes}"') :].rsplit("\n)", 1)[0]
    runbooks = tmp_path / "infra" / "runbooks"
    runbooks.mkdir(parents=True)
    check = runbooks / "check-site-routes.sh"
    check.write_text('#!/bin/sh\ncat > /dev/null\necho "check $*"\n')
    check.chmod(0o755)
    environment = {"PATH": os.environ["PATH"], "DEV_URL": SITE, "PREVIEW_PW": "pw", **env}
    return subprocess.run([BASH, "-c", f"set -euo pipefail\n{tail}"], cwd=tmp_path, env=environment, capture_output=True, text=True)


def test_the_dev_step_is_strict_unless_the_gap_is_tolerated_on_purpose(tmp_path: Path) -> None:
    default = _deep_link_step_tail(tmp_path)
    assert default.returncode == 0 and default.stdout.strip() == f"check {SITE} /app/progress strict", default.stderr
    yes = _deep_link_step_tail(tmp_path / "a", SPA_REWRITE_APPLIED="yes")
    assert yes.stdout.strip() == f"check {SITE} /app/progress strict"
    tolerated = _deep_link_step_tail(tmp_path / "b", SPA_REWRITE_APPLIED="no")
    assert f"check {SITE} /app/progress legacy-gap" in tolerated.stdout and "tolerating" in tolerated.stdout
    for value in ("maybe", "No"):
        refused = _deep_link_step_tail(tmp_path / f"c{value}", SPA_REWRITE_APPLIED=value)
        assert refused.returncode != 0 and "must be yes or no" in refused.stderr, value


def test_the_route_check_hands_its_credentials_to_curl_on_stdin_only() -> None:
    text = CHECK_ROUTES.read_text()
    uses = [line.strip() for line in text.splitlines() if "$auth" in line]
    assert len(uses) == 1 and "| curl -K - " in uses[0] and "printf '%s\\n' \"$auth\"" in uses[0], uses


def test_the_cutover_and_the_dev_step_run_the_same_check() -> None:
    assert "infra/runbooks/check-site-routes.sh" in RUN["verify-deep-link"]
    readme = (REPO_ROOT / "infra" / "README.md").read_text()
    cutover = readme.split("\n## First deploy of prod (the cutover, later)\n")[1].split("\n## ")[0]
    assert re.search(r"(?m)^7\. Verify the rewrite rule replaced the legacy one", cutover)
    assert "infra/runbooks/check-site-routes.sh https://phishai.co /app/progress strict /voiceovers/demo-voice-01.mp3 audio/mpeg < /dev/null" in cutover
    assert "unset SPA_REWRITE_APPLIED" in cutover
    # The path the cutover names is a recording the site ships.
    assert (REPO_ROOT / "frontend" / "public" / "voiceovers" / "demo-voice-01.mp3").exists()


def test_the_trust_check_requires_job_workflow_ref_to_equal_workflow_ref() -> None:
    script = RUN["oidc-claims"]
    assert '"job_workflow_ref": "[^"]*"' in script and '"workflow_ref": "[^"]*"' in script
    assert '[ -z "$job_workflow_refs" ] || [ "$job_workflow_refs" != "$workflow_refs" ]' in script


# -- Secrets ---------------------------------------------------------------

SECRET_VARIABLES = ("TF_VAR_alert_email", "TF_VAR_site_basic_auth_password", "PREVIEW_PW", "TEST_PW", "ID_TOKEN", "ACCESS_TOKEN", "TOKENS", "email")
SECRET_FILES = ("PREVIEW_PASSWORD_FILE", "ALERT_EMAIL_FILE")
# Responses that carry a branch's or an app's basic auth credentials, or its
# environment variables.
SECRET_BEARING = re.compile(r"\baws amplify (get-app|update-app|create-app|delete-app|get-branch|update-branch|create-branch|delete-branch|list-branches|list-apps)\b")


def _secret_problems(name: str, script: str) -> list[str]:
    found = []
    for number, line in enumerate(_logical_lines(script), start=1):
        if line.strip().startswith("#"):
            continue
        where = f"{name} line {number}: {line.strip()}"
        code = _outside_single_quotes(line.split(" #", 1)[0])
        if re.search(r"\bset\s+-[a-z]*x|set -o xtrace|\bprintenv\b|\benv\s*$|\bdeclare -p\b|\bexport -p\b|\btee\b", code):
            found.append(f"{where}: can print secrets")
        for command in re.split(r"\|\|?|&&|;", code):
            if re.search(r"^\s*(echo|printf)\b", command) and any(re.search(rf"\$\{{?{v}\b", command) for v in SECRET_VARIABLES):
                # Only into gh secret set, curl -K - or the shared route check (which hands its stdin to curl -K -), or into a file.
                if not re.search(r"\|\s*(gh secret set|curl -K -|infra/runbooks/check-site-routes\.sh )", code) and not re.search(r"\s>\s*\"\$", command):
                    found.append(f"{where}: prints a secret valued variable")
        for file in SECRET_FILES:
            if re.search(rf'\bcat "\${file}"', code) and not re.search(rf'=\$\(cat "\${file}"\)', code):
                found.append(f"{where}: prints {file}")
        if "openssl rand" in code and "$(openssl rand" not in code and not re.search(r'openssl rand.*> "\$PREVIEW_PASSWORD_FILE"', code):
            found.append(f"{where}: a generated secret that is printed instead of captured")
        for match in SECRET_BEARING.finditer(line):
            rest = line[match.end() :]
            if "--query" not in rest and "> /dev/null" not in rest and not re.search(r"\|\s*jq[^|]*del\(\.(app|branch)\b|del\(\.basicAuthCredentials", rest) and "$@" not in rest:
                found.append(f"{where}: prints a response that holds credentials")
        if re.search(r"\bterraform(\s+-chdir=\S+)?\s+output\b(?!\s+-(raw|json)\s+[a-z_]+)", code):
            found.append(f"{where}: terraform output without an output name prints every output")
        if re.search(r"\bterraform\b.*\bshow -json\b", code) and not re.match(r"\s*[A-Za-z_]+=\$\(", code) and "| jq" not in code:
            found.append(f"{where}: terraform show -json prints sensitive values")
    return found


def test_the_original_secret_leaks_are_caught() -> None:
    old = (
        "export TF_VAR_site_basic_auth_password=$(openssl rand -base64 30 | tr -d '/+=\\n' | cut -c1-24)\n"
        'echo "Store this preview password in your password manager: $TF_VAR_site_basic_auth_password"\n'
        'aws amplify delete-branch --app-id "$APP_ID" --branch-name dev\n'
    )
    found = _secret_problems("old", old)
    assert any("prints a secret valued variable" in p for p in found)
    assert any("holds credentials" in p for p in found)
    assert _secret_problems("x", "openssl rand -base64 30\n") != []


@pytest.mark.parametrize("step_id", IDS)
def test_no_step_echoes_or_logs_a_secret(step_id: str) -> None:
    assert _secret_problems(step_id, RUN[step_id]) == []


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_no_helper_script_prints_a_secret(script: Path) -> None:
    assert _secret_problems(script.name, script.read_text()) == []


@pytest.mark.parametrize("index", range(len(README_SH)))
def test_no_readme_command_prints_a_secret(index: int) -> None:
    assert _secret_problems(f"README block {index}", README_SH[index]) == []


def test_secrets_reach_gh_and_curl_through_stdin_only() -> None:
    for step_id, script in RUN.items():
        for line in script.splitlines():
            if "gh secret set" in line:
                assert "--body" not in line and " -b " not in line, f"{step_id}: {line}"
                assert re.search(r'gh secret set \S+ --repo "\$REPO" < "\$(PREVIEW_PASSWORD_FILE|ALERT_EMAIL_FILE)"', line), f"{step_id}: {line}"
            if re.search(r"\bcurl\b", line) and re.search(r"\$\{?(PREVIEW_PW|ID_TOKEN|ACCESS_TOKEN)\b", line):
                assert "| curl -K -" in line, f"{step_id}: a secret on curl's command line: {line}"


def test_the_secret_files_are_private_and_reused() -> None:
    prerequisites = RUN[IDS[0]]
    assert "umask 077" in prerequisites and 'chmod 700 "$config"' in prerequisites
    assert "read -rsp 'Alert email (not echoed): ' email" in prerequisites
    secrets = RUN["github-secrets"]
    assert "umask 077" in secrets and 'chmod 600 "$PREVIEW_PASSWORD_FILE"' in secrets
    assert 'if [ ! -s "$PREVIEW_PASSWORD_FILE" ]; then' in secrets
    env_lines = [line for line in prerequisites.splitlines() if "printf 'export" in line]
    assert env_lines and not any(re.search(rf"\${v}\b", line) for line in env_lines for v in ("email", "PREVIEW_PW")), "runbook.env holds no secret"


# -- merge-stack-resources.sh --------------------------------------------

SCOPE_DEV = {
    "user_pool_id": "us-east-1_DEV",
    "guardrail_id": "grdev",
    "http_api_id": "apidev",
    "api_certificate_arn": "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111",
    "guardrail_profile_arn": "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
}
SCOPE_PROD = {**SCOPE_DEV, "user_pool_id": "us-east-1_PROD", "guardrail_id": "grprod", "http_api_id": "apiprod"}


def _merge(file: Path, environment: str, scope: object) -> subprocess.CompletedProcess[str]:
    _needs("jq")
    return subprocess.run(
        [str(MERGE), environment],
        input=scope if isinstance(scope, str) else json.dumps(scope),
        env={"PATH": os.environ["PATH"], "STACK_RESOURCES_FILE": str(file)},
        capture_output=True,
        text=True,
    )


@pytest.fixture
def pin_file() -> Iterator[Path]:
    directory = Path(tempfile.mkdtemp())
    yield directory / "stack-resources.auto.tfvars.json"
    shutil.rmtree(directory)


def test_the_first_pin_creates_the_file(pin_file: Path) -> None:
    assert _merge(pin_file, "dev", SCOPE_DEV).returncode == 0
    assert json.loads(pin_file.read_text()) == {"stack_resources": {"dev": SCOPE_DEV}}


def test_pinning_one_environment_keeps_every_other(pin_file: Path) -> None:
    pin_file.write_text(json.dumps({"stack_resources": {"prod": SCOPE_PROD}}))
    assert _merge(pin_file, "dev", SCOPE_DEV).returncode == 0
    assert json.loads(pin_file.read_text()) == {"stack_resources": {"prod": SCOPE_PROD, "dev": SCOPE_DEV}}


def test_pinning_again_is_idempotent_and_replaces_only_that_environment(pin_file: Path) -> None:
    assert _merge(pin_file, "prod", SCOPE_PROD).returncode == 0
    assert _merge(pin_file, "dev", SCOPE_DEV).returncode == 0
    first = pin_file.read_text()
    assert _merge(pin_file, "dev", SCOPE_DEV).returncode == 0
    assert pin_file.read_text() == first
    replaced = {**SCOPE_DEV, "http_api_id": "apidev2"}
    assert _merge(pin_file, "dev", replaced).returncode == 0
    assert json.loads(pin_file.read_text())["stack_resources"] == {"prod": SCOPE_PROD, "dev": replaced}


@pytest.mark.parametrize(
    ("environment", "scope"),
    [
        ("staging", SCOPE_DEV),
        ("dev", {**SCOPE_DEV, "extra": "x"}),
        ("dev", {k: v for k, v in SCOPE_DEV.items() if k != "http_api_id"}),
        ("dev", {**SCOPE_DEV, "http_api_id": ""}),
        ("dev", "not json"),
        ("dev", ""),
    ],
)
def test_a_wrong_environment_or_scope_changes_nothing(pin_file: Path, environment: str, scope: object) -> None:
    pin_file.write_text(json.dumps({"stack_resources": {"prod": SCOPE_PROD}}))
    before = pin_file.read_text()
    assert _merge(pin_file, environment, scope).returncode != 0
    assert pin_file.read_text() == before
    assert list(pin_file.parent.iterdir()) == [pin_file], "no temporary file left behind"


def test_a_file_that_is_not_a_pin_file_is_never_overwritten(pin_file: Path) -> None:
    pin_file.write_text('{"stack_resources": ["not", "a", "map"]}')
    assert _merge(pin_file, "dev", SCOPE_DEV).returncode != 0
    assert pin_file.read_text() == '{"stack_resources": ["not", "a", "map"]}'


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_the_helper_scripts_are_strict_valid_bash(script: Path) -> None:
    assert os.access(script, os.X_OK)
    assert "set -euo pipefail" in script.read_text()
    assert subprocess.run([BASH, "-n", str(script)], capture_output=True).returncode == 0


# -- Stubs -------------------------------------------------------------------

# Amplify returns basic auth credentials as base64("user:password"); built
# here, not written out, so the fixture is never mistaken for a real one.
FIXTURE_LOGIN = base64.b64encode(b"preview:" + b"fixture-password-0" * 2).decode()

APP = {
    "appId": "d0example0app",
    "name": "PhishAI",
    "customRules": [{"source": "/<*>", "target": "/index.html", "status": "404-200"}],
    "customHeaders": "",
    "environmentVariables": {},
    "enableBasicAuth": False,
    "basicAuthCredentials": FIXTURE_LOGIN,
    "autoBranchCreationConfig": {"basicAuthCredentials": FIXTURE_LOGIN, "stage": "NONE"},
    "productionBranch": {"branchName": "main", "lastDeployTime": "2026-01-01T00:00:00Z", "status": "SUCCEED"},
    "updateTime": "2026-01-01T00:00:00Z",
}
# main's latest build failed; production still serves the one before.
JOBS = [
    {"jobId": "106", "commitId": "f" * 40, "status": "FAILED", "startTime": "x"},
    {"jobId": "105", "commitId": "a" * 40, "status": "SUCCEED", "startTime": "x"},
]
HEADERS = "HTTP/2 200 \r\nContent-Type: text/html\r\nDate: Mon, 23 Nov 2026 00:00:00 GMT\r\nX-Amz-Cf-Id: abc\r\n\r\n"


class Stubs:
    """aws, gh and curl on PATH, answering from JSON files in a state directory, and logging every call."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        self.state = root / "state"
        self.bin.mkdir()
        self.state.mkdir()
        self.set_app(APP)
        self.set_jobs(JOBS)
        self.set("branches.json", {"branches": [{"branchName": "main"}, {"branchName": "dev"}]})
        self.set("head.txt", "a" * 40)
        self.set("headers", HEADERS)
        self.set("body", "<html>legacy</html>")
        self.set("job-status.txt", "SUCCEED")
        (self.bin / "aws").write_text(AWS_STUB)
        (self.bin / "gh").write_text(GH_STUB)
        (self.bin / "curl").write_text(CURL_STUB)
        for tool in ("aws", "gh", "curl"):
            (self.bin / tool).chmod(0o755)

    def set(self, name: str, value: object) -> None:
        (self.state / name).write_text(value if isinstance(value, str) else json.dumps(value))

    def set_app(self, app: dict[str, object]) -> None:
        self.set("app.json", {"app": app})

    def set_jobs(self, jobs: list[dict[str, str]]) -> None:
        self.set("jobs.json", {"jobSummaries": jobs})

    def calls(self) -> list[str]:
        log = self.state / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def env(self, **extra: str) -> dict[str, str]:
        return {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_STATE": str(self.state),
            "APP_ID": "d0example0app",
            "AWS_REGION": "us-east-1",
            "AWS_DEFAULT_REGION": "us-east-1",
            "REPO": "o/r",
            "HOME": str(self.state),
            **extra,
        }


# Answers like the AWS CLI, honouring nothing but the call itself; prints a
# branch's credentials unless the caller selected a field with --query, as
# the real delete-branch would.
AWS_STUB = r"""#!/bin/bash
echo "aws $*" >> "$STUB_STATE/calls.log"
case "$*" in *--region*) ;; *) echo "stub: no --region" >&2; exit 64 ;; esac
query=false; case "$*" in *--query*) query=true ;; esac
case "$1 $2" in
  "sts get-caller-identity") echo "${STUB_ACCOUNT:-111122223333}" ;;
  "s3api head-object")
    case "${STUB_HEAD:-found}" in
      found) echo 1234 ;;
      missing) echo "An error occurred (404) when calling the HeadObject operation: Not Found" >&2; exit 254 ;;
      *) echo "An error occurred (403) when calling the HeadObject operation: Forbidden" >&2; exit 254 ;;
    esac ;;
  "amplify get-app") [ -n "${STUB_AMPLIFY_DOWN:-}" ] && exit 255; cat "$STUB_STATE/app.json" ;;
  "amplify get-branch") printf '{"branch": {"branchName": "main", "environmentVariables": {}, "enableAutoBuild": true, "basicAuthCredentials": "%s"}}' "$STUB_LOGIN" ;;
  "amplify get-domain-association") echo '{"domainAssociation": {"domainStatus": "AVAILABLE", "certificate": {"type": "AMPLIFY_MANAGED"}, "subDomains": [{"subDomainSetting": {"branchName": "main"}, "verified": false, "dnsRecord": " CNAME d.cloudfront.net"}]}}' ;;
  "amplify list-jobs") cat "$STUB_STATE/jobs.json" ;;
  "amplify list-branches") jq -c '[.branches[].branchName]' "$STUB_STATE/branches.json" ;;
  "amplify delete-branch")
    if [ "$query" = true ]; then echo dev; else printf '{"branch": {"branchName": "dev", "basicAuthCredentials": "%s"}}\n' "$STUB_LOGIN"; fi
    echo '{"branches": [{"branchName": "main"}]}' > "$STUB_STATE/branches.json" ;;
  "amplify update-app")
    shift 2
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --custom-headers) jq --arg h "$2" '.app.customHeaders = $h' "$STUB_STATE/app.json" > "$STUB_STATE/app.tmp" && mv "$STUB_STATE/app.tmp" "$STUB_STATE/app.json"; shift ;;
        --custom-rules) jq --argjson r "$2" '.app.customRules = $r' "$STUB_STATE/app.json" > "$STUB_STATE/app.tmp" && mv "$STUB_STATE/app.tmp" "$STUB_STATE/app.json"; shift ;;
      esac
      shift
    done
    if [ "$query" = true ]; then echo d0example0app; else cat "$STUB_STATE/app.json"; fi ;;
  "amplify start-job") echo 107 ;;
  "amplify get-job") cat "$STUB_STATE/job-status.txt" ;;
  *) echo "stub: unexpected aws $*" >&2; exit 64 ;;
esac
"""

GH_STUB = r"""#!/bin/bash
echo "gh $*" >> "$STUB_STATE/calls.log"
case "$1 $2" in
  "api repos/o/r/commits/main") cat "$STUB_STATE/head.txt" ;;
  "run list") cat "$STUB_STATE/runs.json" ;;
  *) echo "stub: unexpected gh $*" >&2; exit 64 ;;
esac
"""

CURL_STUB = r"""#!/bin/bash
echo "curl $*" >> "$STUB_STATE/calls.log"
[ -n "${STUB_HTTP_DOWN:-}" ] && { echo "curl: (28) Operation timed out" >&2; exit 28; }
while [ "$#" -gt 0 ]; do
  case "$1" in
    -D) cp "$STUB_STATE/headers" "$2"; shift ;;
    -o) cp "$STUB_STATE/body" "$2"; shift ;;
  esac
  shift
done
"""


@pytest.fixture
def stubs() -> Iterator[Stubs]:
    _needs("jq", "shasum")
    root = Path(tempfile.mkdtemp())
    os.environ.setdefault("STUB_LOGIN", FIXTURE_LOGIN)
    yield Stubs(root)
    for path in [root, *root.rglob("*")]:
        if path.is_dir():
            path.chmod(stat.S_IRWXU)
    shutil.rmtree(root)


def _run(stubs: Stubs, *command: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([BASH, *command], env=stubs.env(STUB_LOGIN=FIXTURE_LOGIN, **env), capture_output=True, text=True)


# -- prod-snapshot.sh -------------------------------------------------------


def test_the_snapshot_holds_no_credentials_and_is_stable(stubs: Stubs) -> None:
    first, second = stubs.state.parent / "first", stubs.state.parent / "second"
    assert _run(stubs, str(SNAPSHOT), str(first)).returncode == 0
    assert _run(stubs, str(SNAPSHOT), str(second)).returncode == 0
    assert subprocess.run(["diff", "-r", str(first), str(second)]).returncode == 0
    everything = "".join(p.read_text() for p in first.iterdir())
    assert "basicAuthCredentials" not in everything and FIXTURE_LOGIN not in everything
    assert "updateTime" not in (first / "app.json").read_text()
    response = (first / "phishai.co.response").read_text().splitlines()
    assert response[0] == "HTTP/2 200"
    assert "content-type: text/html" in response and not any(line.startswith(("date", "x-amz-cf-id")) for line in response)
    assert response[-1].startswith("body-sha256: ") and len(response[-1]) == len("body-sha256: ") + 64
    assert {p.name for p in first.iterdir()} == {
        "app.json",
        "main.json",
        "domain.json",
        "main-latest-job.json",
        "main-served-job.json",
        "phishai.co.response",
        "www.phishai.co.response",
    }


def test_the_snapshot_records_the_served_job_apart_from_the_latest(stubs: Stubs) -> None:
    snap = stubs.state.parent / "snap"
    assert _run(stubs, str(SNAPSHOT), str(snap)).returncode == 0
    assert json.loads((snap / "main-latest-job.json").read_text()) == {"jobId": "106", "commitId": "f" * 40, "status": "FAILED"}
    assert json.loads((snap / "main-served-job.json").read_text()) == {"jobId": "105", "commitId": "a" * 40, "status": "SUCCEED"}


@pytest.mark.parametrize(
    ("app", "headers", "body"),
    [
        ({**APP, "customHeaders": "customHeaders:\n  - pattern: '**'\n"}, HEADERS, "<html>legacy</html>"),
        (APP, HEADERS.replace("\r\n\r\n", "\r\nX-Robots-Tag: noindex, nofollow\r\n\r\n"), "<html>legacy</html>"),
        (APP, HEADERS.replace("\r\n\r\n", "\r\ncontent-security-policy: default-src 'self'\r\n\r\n"), "<html>legacy</html>"),
        (APP, HEADERS.replace("200", "404"), "<html>legacy</html>"),
        (APP, HEADERS, "<html>the new site</html>"),
    ],
    ids=["app-custom-headers", "noindex", "csp", "status", "content"],
)
def test_any_change_to_production_shows_in_the_diff(stubs: Stubs, app: dict[str, object], headers: str, body: str) -> None:
    assert _run(stubs, str(SNAPSHOT), str(stubs.state.parent / "baseline")).returncode == 0
    stubs.set_app(app)
    stubs.set("headers", headers)
    stubs.set("body", body)
    assert _run(stubs, str(SNAPSHOT), str(stubs.state.parent / "after")).returncode == 0
    assert subprocess.run(["diff", "-r", str(stubs.state.parent / "baseline"), str(stubs.state.parent / "after")], capture_output=True).returncode == 1


@pytest.mark.parametrize("failure", [{"STUB_AMPLIFY_DOWN": "yes"}, {"STUB_HTTP_DOWN": "yes"}], ids=["aws", "curl"])
def test_a_failed_snapshot_leaves_no_old_snapshot_to_compare_with(stubs: Stubs, failure: dict[str, str]) -> None:
    # The blocker: a re-run whose snapshot fails must not leave the earlier,
    # matching snapshot in place for the diff to compare.
    after = stubs.state.parent / "after"
    assert _run(stubs, str(SNAPSHOT), str(after)).returncode == 0
    result = _run(stubs, str(SNAPSHOT), str(after), **failure)
    assert result.returncode != 0
    assert not after.exists()


def test_a_failed_snapshot_inside_a_step_never_reaches_the_diff(stubs: Stubs) -> None:
    baseline, after = stubs.state.parent / "baseline", stubs.state.parent / "after"
    assert _run(stubs, str(SNAPSHOT), str(baseline)).returncode == 0
    assert _run(stubs, str(SNAPSHOT), str(after)).returncode == 0  # an earlier, matching snapshot
    step = "\n".join(
        [
            STRICT,
            _trap("verify-prod-unchanged"),
            f"{SNAPSHOT} {after}",
            f"if diff -r {baseline} {after}; then",
            'echo "production unchanged"',
            "else",
            'echo "PRODUCTION CHANGED" >&2',
            "exit 1",
            "fi",
            LAST,
        ]
    )
    result = subprocess.run([BASH, "-c", step], env=stubs.env(STUB_LOGIN=FIXTURE_LOGIN, STUB_HTTP_DOWN="yes"), capture_output=True, text=True)
    assert "production unchanged" not in result.stdout
    assert "STEP FAILED: verify-prod-unchanged" in result.stderr


@pytest.mark.parametrize("jobs", [[], [{"jobId": "1", "commitId": "b" * 40, "status": "FAILED", "startTime": "x"}]], ids=["none", "none-succeeded"])
def test_a_snapshot_without_a_served_job_fails(stubs: Stubs, jobs: list[dict[str, str]]) -> None:
    stubs.set_jobs(jobs)
    snap = stubs.state.parent / "snap"
    assert _run(stubs, str(SNAPSHOT), str(snap)).returncode != 0
    assert not snap.exists()


def test_an_empty_home_page_fails_the_snapshot(stubs: Stubs) -> None:
    stubs.set("body", "")
    assert _run(stubs, str(SNAPSHOT), str(stubs.state.parent / "snap")).returncode != 0


def test_the_baseline_is_taken_once_and_kept_read_only(stubs: Stubs) -> None:
    baseline = stubs.state.parent / "baseline"
    assert _run(stubs, str(SNAPSHOT), "--once", str(baseline)).returncode == 0
    first = {p.name: p.read_text() for p in baseline.iterdir()}
    stubs.set("body", "<html>changed</html>")
    again = _run(stubs, str(SNAPSHOT), "--once", str(baseline))
    assert again.returncode == 0 and "baseline kept" in again.stdout
    assert {p.name: p.read_text() for p in baseline.iterdir()} == first
    replace = _run(stubs, str(SNAPSHOT), str(baseline))
    assert replace.returncode != 0 and "never replaced" in replace.stderr
    assert {p.name: p.read_text() for p in baseline.iterdir()} == first


def test_it_never_replaces_a_directory_that_is_not_a_snapshot(stubs: Stubs) -> None:
    other = stubs.state.parent / "precious"
    other.mkdir()
    (other / "keep.txt").write_text("keep")
    assert _run(stubs, str(SNAPSHOT), str(other)).returncode != 0
    assert (other / "keep.txt").read_text() == "keep"


# -- prod-rollback.sh -------------------------------------------------------


def _baseline(stubs: Stubs) -> Path:
    baseline = stubs.state.parent / "baseline"
    assert _run(stubs, str(SNAPSHOT), "--once", str(baseline)).returncode == 0
    return baseline


def test_the_rollback_redeploys_the_served_commit_and_restores_the_headers(stubs: Stubs) -> None:
    baseline = _baseline(stubs)
    stubs.set_app({**APP, "customHeaders": "customHeaders:\n  - pattern: '**'\n"})
    result = _run(stubs, str(ROLLBACK), str(baseline), str(stubs.state.parent / "after"), ROLLBACK_POLL_SECONDS="0")
    assert result.returncode == 0, result.stderr
    calls = stubs.calls()
    assert any(c.startswith("aws amplify delete-branch") and "--query branch.branchName" in c for c in calls)
    assert any(c.startswith("aws amplify update-app") and "--custom-headers" in c and "--query app.appId" in c for c in calls)
    (start,) = [c for c in calls if c.startswith("aws amplify start-job")]
    assert "--branch-name main" in start and "a" * 40 in start, "the served commit, not the failed latest one"
    assert "production restored to the baseline" in result.stdout
    assert FIXTURE_LOGIN not in result.stdout + result.stderr


def test_the_rollback_never_redeploys_a_commit_that_did_not_serve_production(stubs: Stubs) -> None:
    baseline = _baseline(stubs)
    stubs.set("head.txt", "f" * 40)  # main's head is the failed commit
    result = _run(stubs, str(ROLLBACK), str(baseline), str(stubs.state.parent / "after"), ROLLBACK_POLL_SECONDS="0")
    assert result.returncode != 0
    assert "redeploy job 105" in result.stderr
    assert not any(c.startswith("aws amplify start-job") for c in stubs.calls())


def test_the_rollback_stops_on_an_app_setting_it_cannot_restore(stubs: Stubs) -> None:
    baseline = _baseline(stubs)
    stubs.set_app({**APP, "environmentVariables": {"X": "1"}})
    result = _run(stubs, str(ROLLBACK), str(baseline), str(stubs.state.parent / "after"), ROLLBACK_POLL_SECONDS="0")
    assert result.returncode != 0 and "environmentVariables" in result.stderr


def test_the_rollback_fails_when_the_redeploy_fails(stubs: Stubs) -> None:
    baseline = _baseline(stubs)
    stubs.set("job-status.txt", "FAILED")
    result = _run(stubs, str(ROLLBACK), str(baseline), str(stubs.state.parent / "after"), ROLLBACK_POLL_SECONDS="0")
    assert result.returncode != 0 and "ended FAILED" in result.stderr


# -- require-account.sh, s3-object-exists.sh, wait-for-run.sh ---------------


def test_the_account_check_passes_only_the_expected_account_and_region(stubs: Stubs) -> None:
    assert _run(stubs, str(REQUIRE_ACCOUNT), EXPECTED_ACCOUNT_ID="111122223333").returncode == 0
    wrong = _run(stubs, str(REQUIRE_ACCOUNT), EXPECTED_ACCOUNT_ID="999999999999")
    assert wrong.returncode != 0 and "not 999999999999" in wrong.stderr
    other_region = _run(stubs, str(REQUIRE_ACCOUNT), EXPECTED_ACCOUNT_ID="111122223333", AWS_REGION="eu-west-1", AWS_DEFAULT_REGION="eu-west-1")
    assert other_region.returncode != 0
    assert _run(stubs, str(REQUIRE_ACCOUNT)).returncode != 0, "no expected account: run prerequisites first"


@pytest.mark.parametrize(("head", "code", "answer"), [("found", 0, "yes"), ("missing", 0, "no"), ("forbidden", 1, "")])
def test_an_s3_object_is_there_missing_or_an_error(stubs: Stubs, head: str, code: int, answer: str) -> None:
    result = _run(stubs, str(S3_EXISTS), "bucket", "key", STUB_HEAD=head)
    assert result.returncode == code and result.stdout.strip() == answer


def test_the_run_found_is_the_one_dispatched_since(stubs: Stubs) -> None:
    stubs.set(
        "runs.json",
        [
            {"databaseId": 3, "createdAt": "2026-11-24T10:00:05Z"},
            {"databaseId": 1, "createdAt": "2026-11-24T09:00:00Z"},
        ],
    )
    result = _run(stubs, str(WAIT_FOR_RUN), "deploy.yml", "2026-11-24T10:00:00Z", WAIT_TRIES="1", WAIT_SECONDS="0")
    assert result.returncode == 0 and result.stdout.strip() == "3"
    stubs.set("runs.json", [{"databaseId": 1, "createdAt": "2026-11-24T09:00:00Z"}])
    assert _run(stubs, str(WAIT_FOR_RUN), "deploy.yml", "2026-11-24T10:00:00Z", WAIT_TRIES="1", WAIT_SECONDS="0").returncode != 0


# -- Steps run as written, against stubs ------------------------------------


def _run_step(stubs: Stubs, step_id: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Runs a step's text exactly as pasted, with runbook.env in a stub HOME."""
    home = stubs.state
    config = home / ".config" / "phishai"
    config.mkdir(parents=True, exist_ok=True)
    values = {
        "PHISHAI_REPO": str(REPO_ROOT),
        "REPO": "o/r",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
        "EXPECTED_ACCOUNT_ID": "111122223333",
        "APP_ID": "d0example0app",
    }
    (config / "runbook.env").write_text("".join(f"export {k}={v}\n" for k, v in values.items()))
    return subprocess.run(
        [BASH, "-c", RUN[step_id]],
        cwd=tempfile.gettempdir(),
        env={"PATH": f"{stubs.bin}{os.pathsep}{os.environ['PATH']}", "STUB_STATE": str(stubs.state), "HOME": str(home), "STUB_LOGIN": FIXTURE_LOGIN, **env},
        capture_output=True,
        text=True,
    )


def test_the_production_check_step_passes_on_an_unchanged_production(stubs: Stubs) -> None:
    assert _run_step(stubs, "baseline-prod").returncode == 0
    result = _run_step(stubs, "verify-prod-unchanged")
    assert result.returncode == 0, result.stderr
    assert "production unchanged" in result.stdout


def test_the_production_check_step_never_reports_unchanged_when_its_snapshot_fails(stubs: Stubs) -> None:
    # Codex re-review blocker 1, end to end: an earlier matching snapshot is
    # on disk and the new snapshot fails.
    assert _run_step(stubs, "baseline-prod").returncode == 0
    assert _run_step(stubs, "verify-prod-unchanged").returncode == 0
    result = _run_step(stubs, "verify-prod-unchanged", STUB_HTTP_DOWN="yes")
    assert result.returncode != 0
    assert "production unchanged" not in result.stdout
    assert "STEP FAILED: verify-prod-unchanged" in result.stderr


def test_the_production_check_step_fails_loudly_on_a_change(stubs: Stubs) -> None:
    assert _run_step(stubs, "baseline-prod").returncode == 0
    stubs.set("headers", HEADERS.replace("\r\n\r\n", "\r\nX-Robots-Tag: noindex, nofollow\r\n\r\n"))
    result = _run_step(stubs, "verify-prod-unchanged")
    assert result.returncode != 0 and "PRODUCTION CHANGED" in result.stderr


def test_a_step_stops_before_anything_in_the_wrong_account(stubs: Stubs) -> None:
    result = _run_step(stubs, "baseline-prod", STUB_ACCOUNT="999999999999")
    assert result.returncode != 0 and "STEP FAILED: baseline-prod" in result.stderr
    assert not (stubs.state / "phishai-baseline").exists()
    assert not any("amplify" in c for c in stubs.calls())
