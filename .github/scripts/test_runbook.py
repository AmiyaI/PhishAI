"""The first deploy runbook runs as written, in a safe order, and never prints a secret.

infra/runbooks/dev-first-deploy.yml is pasted step by step into one shell by
the owner. test_environments.py keeps it equal to the README; these tests
check what pasting it does:

- every step starts at the repository root and every directory it enters,
  and every file it names relative to one, exists in the tree (the `cd`s are
  executed against the real checkout);
- nothing can deploy before the owner's first apply and the role pin, and
  the repository is protected before anything is armed;
- production is compared with its baseline right after the first build;
- no step echoes or logs a secret valued variable;
- the two helper scripts merge the pin file and snapshot production as the
  runbook relies on (with stubbed aws and curl).
Run: pytest .github/scripts
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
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
MERGE = REPO_ROOT / "infra" / "bootstrap" / "scripts" / "merge-stack-resources.sh"
SNAPSHOT = REPO_ROOT / "infra" / "runbooks" / "prod-snapshot.sh"
START = 'cd "$PHISHAI_REPO"'
SUBSHELL_CD = re.compile(r"\(cd ([^ &)]+) &&")
CHDIR = re.compile(r"-chdir=(\S+)")


def _needs(*tools: str) -> None:
    for tool in tools:
        if shutil.which(tool) is None:
            pytest.skip(f"{tool} is not installed")


# -- Working directories -------------------------------------------------


def _directory_problems(step_id: str, script: str) -> list[str]:
    """Every way a step can depend on, or leave, a working directory."""
    lines = script.splitlines()
    found = []
    if step_id != IDS[0] and (not lines or lines[0] != START):
        found.append(f"{step_id}: does not start with {START}")
    for number, line in enumerate(lines, start=1):
        if line.strip() == START:
            continue
        code = line.split(" #", 1)[0]
        for match in re.finditer(r"(?<![\w./-])cd(?=\s)", code):
            # Allowed only as the first command of a one line subshell.
            if SUBSHELL_CD.match(code, match.start() - 1) and code[match.start() - 1] == "(":
                continue
            found.append(f"{step_id} line {number}: cd outside a ( ... ) subshell: {line.strip()}")
    return found


def test_the_original_directory_bug_is_caught() -> None:
    old_dev_first_apply = "(cd backend && ./scripts/build_lambda.sh)\ncd infra\nterraform apply dev.tfplan\ncd ../..\n"
    found = _directory_problems("dev-first-apply", old_dev_first_apply)
    assert any("cd infra" in p for p in found) and any("cd ../.." in p for p in found)


@pytest.mark.parametrize("step_id", IDS)
def test_every_step_starts_at_the_repository_root_and_never_changes_it(step_id: str) -> None:
    assert _directory_problems(step_id, RUN[step_id]) == []


def test_the_first_step_names_the_repository_root() -> None:
    assert 'export PHISHAI_REPO="$(git rev-parse --show-toplevel)"' in RUN[IDS[0]]


def _resolution_script(script: str) -> Iterator[str]:
    """Shell that enters every directory the step enters, and tests every file it names relative to one."""
    for line in script.splitlines():
        if line.strip() == START:
            yield 'cd "$PHISHAI_REPO" || exit 1'
        for directory in SUBSHELL_CD.findall(line):
            yield f'(cd "$PHISHAI_REPO" && cd {directory}) || {{ echo "missing directory {directory}"; exit 1; }}'
        for directory in CHDIR.findall(line):
            yield f'[ -d "$PHISHAI_REPO/{directory}" ] || {{ echo "missing directory {directory}"; exit 1; }}'
            for flag, value in re.findall(r"-(backend-config|var-file)=([^\s\"=]+)(?=\s|$)", line):
                yield f'[ -f "$PHISHAI_REPO/{directory}/{value}" ] || {{ echo "missing {flag} {directory}/{value}"; exit 1; }}'
        for program in re.findall(r"(?:^|[|;&]\s*)((?:infra|backend)/[\w./-]+\.sh)\b", line.strip()):
            yield f'[ -x "$PHISHAI_REPO/{program}" ] || {{ echo "missing script {program}"; exit 1; }}'
        for target in re.findall(r"> (infra/[\w./-]+)", line):
            yield f'[ -d "$PHISHAI_REPO/$(dirname {target})" ] || {{ echo "missing directory for {target}"; exit 1; }}'


@pytest.mark.parametrize("step_id", IDS)
def test_every_directory_and_relative_file_a_step_names_exists(step_id: str) -> None:
    script = "\n".join(_resolution_script(RUN[step_id]))
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=tempfile.gettempdir(),  # anywhere but the repository: each step must get there itself
        env={"PATH": os.environ["PATH"], "PHISHAI_REPO": str(REPO_ROOT)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_resolution_check_catches_a_wrong_path() -> None:
    script = "\n".join(_resolution_script(f"{START}\n(cd infra/no-such-dir && true)\nterraform -chdir=infra plan -var-file=environments/nope.tfvars"))
    result = subprocess.run(["bash", "-c", script], env={"PATH": os.environ["PATH"], "PHISHAI_REPO": str(REPO_ROOT)}, capture_output=True, text=True)
    assert result.returncode != 0


# -- Order -----------------------------------------------------------------


def test_the_repository_is_protected_before_any_role_exists() -> None:
    first_role = IDS.index("bootstrap-apply")
    assert IDS.index("branch-protection") < first_role
    assert IDS.index("github-environment-development") < first_role


def test_nothing_can_deploy_before_the_first_apply_and_the_pin() -> None:
    # The role variables are what let a push run the deploy; they are set
    # last, after the owner's first apply and the pin.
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
        assert "infra/runbooks/prod-snapshot.sh ~/phishai-after" in RUN[step_id], step_id
        assert re.search(r"diff -r ~/phishai-baseline ~/phishai-after\S*", RUN[step_id]), step_id
        assert "PRODUCTION CHANGED" in RUN[step_id], step_id


def test_the_baseline_is_taken_once_and_never_overwritten() -> None:
    script = RUN["baseline-prod"]
    assert "infra/runbooks/prod-snapshot.sh ~/phishai-baseline" in script
    assert "[ -e ~/phishai-baseline ]" in script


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


def test_the_dispatched_build_is_the_one_watched() -> None:
    script = RUN["first-dev-build"]
    assert "--event workflow_dispatch" in script and "createdAt" in script


# -- Secrets ---------------------------------------------------------------

SECRET_VARIABLES = ("TF_VAR_alert_email", "TF_VAR_site_basic_auth_password", "TEST_PW", "ID_TOKEN", "ACCESS_TOKEN")


def _secret_problems(step_id: str, script: str) -> list[str]:
    found = []
    for number, line in enumerate(script.splitlines(), start=1):
        where = f"{step_id} line {number}: {line.strip()}"
        code = line.split(" #", 1)[0]
        if re.search(r"\bset\s+-[a-z]*x|set -o xtrace|\bprintenv\b|\benv\s*$|\bdeclare -p\b|\bexport -p\b|\btee\b", code):
            found.append(f"{where}: can print secrets")
        named = [v for v in SECRET_VARIABLES if re.search(rf"\$\{{?{v}\b", code)]
        for command in re.split(r"\|\|?|&&|;", code):
            if re.search(r"^\s*(echo|printf)\b", command) and named and any(re.search(rf"\$\{{?{v}\b", command) for v in named):
                # Only straight into gh secret set (stdin, never displayed).
                if not re.search(r"\|\s*gh secret set\b", code):
                    found.append(f"{where}: prints a secret valued variable")
        if re.search(r'cat "\$PREVIEW_PASSWORD_FILE"', code) and not re.search(r'\$\(cat "\$PREVIEW_PASSWORD_FILE"\)', code):
            found.append(f"{where}: prints the preview password file")
        # A generated secret is captured ($(...)) or written to its file, never printed.
        if "openssl rand" in code and "$(openssl rand" not in code and not re.search(r'openssl rand.*> "\$PREVIEW_PASSWORD_FILE"', code):
            found.append(f"{where}: a generated secret that is printed instead of captured")
    return found


def test_the_original_password_echo_is_caught() -> None:
    old = (
        "export TF_VAR_site_basic_auth_password=$(openssl rand -base64 30 | tr -d '/+=\\n' | cut -c1-24)\n"
        'echo "Store this preview password in your password manager: $TF_VAR_site_basic_auth_password"\n'
    )
    found = _secret_problems("github-secrets", old)
    assert found == [
        "github-secrets line 2: echo \"Store this preview password in your password manager: $TF_VAR_site_basic_auth_password\": "
        "prints a secret valued variable"
    ]
    assert _secret_problems("x", "openssl rand -base64 30\n") != []


@pytest.mark.parametrize("step_id", IDS)
def test_no_step_echoes_or_logs_a_secret(step_id: str) -> None:
    assert _secret_problems(step_id, RUN[step_id]) == []


def test_secrets_reach_gh_through_stdin_only() -> None:
    for step_id, script in RUN.items():
        for line in script.splitlines():
            if "gh secret set" in line:
                assert "--body" not in line and " -b " not in line, f"{step_id}: {line}"
                assert re.search(r'\|\s*gh secret set|gh secret set .*< "\$PREVIEW_PASSWORD_FILE"', line), f"{step_id}: {line}"


def test_the_preview_password_is_kept_private_and_reused() -> None:
    script = RUN["github-secrets"]
    assert 'export PREVIEW_PASSWORD_FILE="$HOME/.config/phishai/dev-preview-password"' in RUN[IDS[0]]
    assert "umask 077" in script and 'chmod 600 "$PREVIEW_PASSWORD_FILE"' in script
    assert '[ -s "$PREVIEW_PASSWORD_FILE" ] ||' in script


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


# -- prod-snapshot.sh -------------------------------------------------------

# Amplify returns basic auth credentials as base64("user:password"); built
# here, not written out, so the fixture is never mistaken for a real one.
CREDENTIALS = base64.b64encode(b"preview:" + b"fixture-password-0" * 2).decode()

APP = {
    "appId": "d0example0app",
    "name": "PhishAI",
    "customRules": [{"source": "/<*>", "target": "/index.html", "status": "404-200"}],
    "customHeaders": "",
    "environmentVariables": {},
    "enableBasicAuth": False,
    "basicAuthCredentials": CREDENTIALS,
    "autoBranchCreationConfig": {"basicAuthCredentials": CREDENTIALS, "stage": "NONE"},
    "updateTime": "2026-01-01T00:00:00Z",
}


def _stubs(directory: Path, app: dict[str, object], headers: str, body: str) -> None:
    responses = {
        "get-app": {"app": app},
        "get-branch": {"branch": {"branchName": "main", "environmentVariables": {}, "enableAutoBuild": True, "basicAuthCredentials": CREDENTIALS}},
        "get-domain-association": {
            "domainAssociation": {
                "domainStatus": "AVAILABLE",
                "certificate": {"type": "AMPLIFY_MANAGED", "certificateVerificationDNSRecord": "x"},
                "subDomains": [{"subDomainSetting": {"branchName": "main"}, "verified": False, "dnsRecord": " CNAME d.cloudfront.net"}],
            }
        },
        "list-jobs": {"jobSummaries": [{"jobId": "105", "commitId": "abc", "status": "SUCCEED", "startTime": "x"}]},
    }
    cases = "\n".join(f"  {name}) cat <<'EOF'\n{json.dumps(value)}\nEOF\n  ;;" for name, value in responses.items())
    (directory / "aws").write_text(f'#!/bin/bash\ncase "$2" in\n{cases}\n  *) exit 1 ;;\nesac\n')
    (directory / "headers").write_text(headers)
    (directory / "body").write_text(body)
    (directory / "curl").write_text(
        "#!/bin/bash\n"
        'while [ "$#" -gt 0 ]; do case "$1" in -D) cp "$(dirname "$0")/headers" "$2"; shift ;; -o) cp "$(dirname "$0")/body" "$2"; shift ;; esac; shift; done\n'
    )
    for tool in ("aws", "curl"):
        (directory / tool).chmod(0o755)


HEADERS = "HTTP/2 200 \r\nContent-Type: text/html\r\nDate: Mon, 23 Nov 2026 00:00:00 GMT\r\nX-Amz-Cf-Id: abc\r\n\r\n"


def _snapshot(stubs: Path, out: Path) -> subprocess.CompletedProcess[str]:
    _needs("jq", "shasum")
    return subprocess.run(
        [str(SNAPSHOT), str(out)],
        env={"PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "APP_ID": "d0example0app", "HOME": str(stubs)},
        capture_output=True,
        text=True,
    )


@pytest.fixture
def workdir() -> Iterator[Path]:
    directory = Path(tempfile.mkdtemp())
    (directory / "bin").mkdir()
    yield directory
    shutil.rmtree(directory)


def test_the_snapshot_holds_no_credentials_and_is_stable(workdir: Path) -> None:
    _stubs(workdir / "bin", APP, HEADERS, "<html>legacy</html>")
    first, second = workdir / "first", workdir / "second"
    assert _snapshot(workdir / "bin", first).returncode == 0
    assert _snapshot(workdir / "bin", second).returncode == 0
    assert subprocess.run(["diff", "-r", str(first), str(second)]).returncode == 0
    everything = "".join(p.read_text() for p in first.iterdir())
    assert "basicAuthCredentials" not in everything and CREDENTIALS not in everything
    assert "updateTime" not in (first / "app.json").read_text()
    response = (first / "phishai.co.response").read_text().splitlines()
    assert response[0] == "HTTP/2 200"
    assert "content-type: text/html" in response and not any(line.startswith(("date", "x-amz-cf-id")) for line in response)
    assert response[-1].startswith("body-sha256: ") and len(response[-1]) == len("body-sha256: ") + 64
    assert set(p.name for p in first.iterdir()) == {"app.json", "main.json", "domain.json", "main-last-job.json", "phishai.co.response", "www.phishai.co.response"}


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
def test_any_change_to_production_shows_in_the_diff(workdir: Path, app: dict[str, object], headers: str, body: str) -> None:
    _stubs(workdir / "bin", APP, HEADERS, "<html>legacy</html>")
    assert _snapshot(workdir / "bin", workdir / "baseline").returncode == 0
    _stubs(workdir / "bin", app, headers, body)
    assert _snapshot(workdir / "bin", workdir / "after").returncode == 0
    assert subprocess.run(["diff", "-r", str(workdir / "baseline"), str(workdir / "after")], capture_output=True).returncode == 1


def test_a_failed_call_records_nothing(workdir: Path) -> None:
    _stubs(workdir / "bin", APP, HEADERS, "x")
    (workdir / "bin" / "aws").write_text("#!/bin/bash\nexit 255\n")
    assert _snapshot(workdir / "bin", workdir / "snap").returncode != 0
    assert not (workdir / "snap").exists()


def test_it_never_replaces_a_directory_that_is_not_a_snapshot(workdir: Path) -> None:
    _stubs(workdir / "bin", APP, HEADERS, "x")
    other = workdir / "precious"
    other.mkdir()
    (other / "keep.txt").write_text("keep")
    assert _snapshot(workdir / "bin", other).returncode != 0
    assert (other / "keep.txt").read_text() == "keep"


@pytest.mark.parametrize("step_id", IDS)
def test_every_step_is_valid_bash(step_id: str) -> None:
    result = subprocess.run(["bash", "-n"], input=RUN[step_id], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("script", [MERGE, SNAPSHOT], ids=lambda p: p.name)
def test_the_helper_scripts_are_valid_bash(script: Path) -> None:
    assert os.access(script, os.X_OK)
    assert subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode == 0
