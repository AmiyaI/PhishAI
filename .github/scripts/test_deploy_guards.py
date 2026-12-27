"""The checks the deploy runs around the apply stop it when AWS did not end up as planned.

dev's function once failed at every cold start for a day while each deploy reported
success: the deploy roles could not decrypt the function's environment, every plan
proposed adding all of it, every apply changed nothing, and nothing after the apply
looked (docs/incidents.md). These tests replay that deploy's plan and the live
configuration it left, and check that each guard fails on it, passes on a healthy
deploy, and never prints a value.
Run: pytest .github/scripts
"""

from __future__ import annotations

import http.server
import io
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import deploy_guards
from deploy_guards import Answer

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT = REPO_ROOT / "infra" / "function-contract.json"
CONTRACT_NAMES = json.loads(CONTRACT.read_text())["environment"]
SECRET = "do-not-print-this-value"


def _rc(address: str, actions: list[str], before: Any = None, after: Any = None, unknown: Any = None, importing: Any = None) -> dict[str, Any]:
    change: dict[str, Any] = {"actions": actions, "before": before, "after": after, "after_unknown": unknown or {}}
    if importing is not None:
        change["importing"] = importing
    return {"address": address, "mode": "managed", "type": address.split(".")[0], "change": change}


def _plan(*changes: dict[str, Any], outputs: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"resource_changes": list(changes), "output_changes": outputs or {}}


ENVIRONMENT = {name: SECRET for name in CONTRACT_NAMES}

# What every plan of the broken deploys showed: the provider read the environment as
# empty, so the whole map was planned again.
PHANTOM_ENVIRONMENT = _rc(
    "aws_lambda_function.api",
    ["update"],
    before={"function_name": "phishai-dev-api", "environment": [], "tags": {}},
    after={"function_name": "phishai-dev-api", "environment": [{"variables": ENVIRONMENT}], "tags": {}},
)
# Shown on every dev plan, and excused (ALLOWED_PERSISTENT_DIFFS).
BASIC_AUTH = _rc(
    "aws_amplify_branch.site",
    ["update"],
    before={"basic_auth_credentials": "transformed-" + SECRET, "enable_basic_auth": True},
    after={"basic_auth_credentials": SECRET, "enable_basic_auth": True},
)
UNCHANGED = _rc("aws_dynamodb_table.main", ["no-op"], before={"name": "t"}, after={"name": "t"})
DATA_SOURCE = {"address": "data.aws_caller_identity.current", "mode": "data", "type": "aws_caller_identity", "change": {"actions": ["read"]}}


def _run(argv: list[str], document: Any, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = deploy_guards.main(argv, io.StringIO(json.dumps(document)))
    out = capsys.readouterr().out
    assert SECRET not in out, "a guard printed a value"
    return code, out


# --- the reviewed plan's change list --------------------------------------------------


def test_the_change_list_names_the_attributes_an_update_changes(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["plan-changes"], _plan(UNCHANGED, DATA_SOURCE, BASIC_AUTH, PHANTOM_ENVIRONMENT), capsys)
    assert code == 0
    assert json.loads(out) == [
        {"address": "aws_amplify_branch.site", "actions": ["update"], "importing": False, "attributes": ["basic_auth_credentials"]},
        {"address": "aws_lambda_function.api", "actions": ["update"], "importing": False, "attributes": ["environment"]},
    ]


def test_the_change_list_is_the_same_for_the_same_plan(capsys: pytest.CaptureFixture[str]) -> None:
    """The apply job compares its list with the plan job's byte for byte."""
    plan = _plan(PHANTOM_ENVIRONMENT, BASIC_AUTH)
    first = _run(["plan-changes"], plan, capsys)[1]
    plan["resource_changes"].reverse()
    assert _run(["plan-changes"], plan, capsys)[1] == first


def test_creates_deletes_and_imports_are_listed_without_attributes(capsys: pytest.CaptureFixture[str]) -> None:
    plan = _plan(
        _rc("aws_cloudwatch_event_rule.health_canary", ["create"], after={"name": "x"}),
        _rc("aws_s3_bucket.old", ["delete"], before={"bucket": "b"}),
        _rc("aws_amplify_app.site[0]", ["no-op"], before={}, after={}, importing={"id": "app"}),
    )
    listed = json.loads(_run(["plan-changes"], plan, capsys)[1])
    assert [(c["address"], c["actions"], c["importing"], c["attributes"]) for c in listed] == [
        ("aws_amplify_app.site[0]", ["no-op"], True, []),
        ("aws_cloudwatch_event_rule.health_canary", ["create"], False, []),
        ("aws_s3_bucket.old", ["delete"], False, []),
    ]


def test_an_attribute_known_only_after_apply_counts_as_changed() -> None:
    change = {"before": {"a": 1, "b": [{"c": 2}]}, "after": {"a": 1, "b": [{}]}, "after_unknown": {"b": [{"c": True}]}}
    assert deploy_guards.changed_attributes(change) == ["b"]
    assert deploy_guards.changed_attributes({"before": {"a": 1}, "after": {"a": 1}, "after_unknown": {"a": False}}) == []


# --- converge ------------------------------------------------------------------------


def test_the_incident_s_plan_after_apply_fails_the_deploy(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["converge"], _plan(BASIC_AUTH, PHANTOM_ENVIRONMENT), capsys)
    assert code == 1
    assert "Still differs after the apply: aws_lambda_function.api: update [environment]" in out
    assert "Deploy did not converge" in out
    assert "site was not published" in out


def test_a_converged_plan_passes(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["converge"], _plan(UNCHANGED, DATA_SOURCE), capsys)
    assert code == 0
    assert "Converged" in out


def test_only_the_documented_persistent_diff_is_excused(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["converge"], _plan(BASIC_AUTH), capsys)
    assert code == 0
    assert "Excused" in out and "aws_amplify_branch.site: update [basic_auth_credentials]" in out
    assert dict(deploy_guards.ALLOWED_PERSISTENT_DIFFS) == {
        "aws_amplify_branch.site": deploy_guards.PersistentDiff(frozenset({"basic_auth_credentials"}), enabled_by="enable_basic_auth")
    }


def _basic_auth(address: str = "aws_amplify_branch.site", **overrides: Any) -> dict[str, Any]:
    """BASIC_AUTH with some of its before, after or after_unknown replaced."""
    rc = json.loads(json.dumps(BASIC_AUTH))
    rc["address"] = address
    for key, value in overrides.items():
        rc["change"][key] = value
    return rc


@pytest.mark.parametrize(
    "change",
    [
        # Another branch, an indexed or a module's copy of the address: the proof covers dev's site branch only.
        _basic_auth("aws_amplify_branch.other"),
        _basic_auth("aws_amplify_branch.site[0]"),
        _basic_auth("module.site.aws_amplify_branch.site"),
        # Basic auth turned off (the credentials removed with it), or never on.
        _basic_auth(
            before={"basic_auth_credentials": "transformed-" + SECRET, "enable_basic_auth": True},
            after={"basic_auth_credentials": None, "enable_basic_auth": False},
        ),
        _basic_auth(
            before={"basic_auth_credentials": "transformed-" + SECRET, "enable_basic_auth": False},
            after={"basic_auth_credentials": SECRET, "enable_basic_auth": False},
        ),
        # The credentials removed, or emptied, while basic auth stays on.
        _basic_auth(after={"basic_auth_credentials": None, "enable_basic_auth": True}),
        _basic_auth(after={"basic_auth_credentials": "", "enable_basic_auth": True}),
        _basic_auth(before={"basic_auth_credentials": None, "enable_basic_auth": True}),
        # Credentials known only after the apply.
        _basic_auth(after={"enable_basic_auth": True}, after_unknown={"basic_auth_credentials": True}),
        # Any other attribute beside them.
        _basic_auth(
            before={"basic_auth_credentials": "transformed-" + SECRET, "enable_basic_auth": True, "stage": "DEVELOPMENT"},
            after={"basic_auth_credentials": SECRET, "enable_basic_auth": True, "stage": "PRODUCTION"},
        ),
        # A replace, a delete, or an import of the branch.
        _basic_auth(actions=["delete", "create"]),
        _basic_auth(actions=["delete"], after=None),
        _basic_auth(importing={"id": "x"}),
    ],
    ids=[
        "another-branch",
        "indexed-address",
        "module-address",
        "basic-auth-turned-off",
        "basic-auth-never-on",
        "credentials-removed",
        "credentials-emptied",
        "credentials-were-empty",
        "credentials-unknown",
        "extra-attribute",
        "replace",
        "delete",
        "import",
    ],
)
def test_the_excused_diff_in_any_other_shape_fails(change: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["converge"], _plan(change), capsys)
    assert code == 1
    assert "Excused" not in out


@pytest.mark.parametrize(
    "change",
    [
        # The excused attribute beside any other change of the same resource.
        _rc(
            "aws_amplify_branch.site",
            ["update"],
            before={"basic_auth_credentials": "x", "environment_variables": {"A": "1"}},
            after={"basic_auth_credentials": "y", "environment_variables": {"A": "2"}},
        ),
        # The same attribute on a resource that is replaced, or of another type.
        _rc("aws_amplify_branch.site", ["delete", "create"], before={"basic_auth_credentials": "x"}, after={"basic_auth_credentials": "y"}),
        _rc("aws_amplify_app.site", ["update"], before={"basic_auth_credentials": "x"}, after={"basic_auth_credentials": "y"}),
        _rc("aws_amplify_branch.site", ["no-op"], before={}, after={}, importing={"id": "x"}),
        _rc("aws_cloudwatch_event_rule.health_canary", ["create"], after={"name": "x"}),
    ],
)
def test_anything_else_after_the_apply_fails(change: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(["converge"], _plan(change), capsys)[0] == 1


def test_an_output_still_changing_fails(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["converge"], _plan(outputs={"api_url": {"actions": ["update"]}, "region": {"actions": ["no-op"]}}), capsys)
    assert code == 1
    assert "output api_url" in out and "region" not in out


# --- the live function ---------------------------------------------------------------


def _config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "FunctionName": "phishai-dev-api",
        "State": "Active",
        "LastUpdateStatus": "Successful",
        "Environment": {"Variables": dict(ENVIRONMENT)},
    }
    config.update(overrides)
    return config


def test_a_function_with_the_contract_s_environment_passes(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["function-config", str(CONTRACT)], _config(), capsys)
    assert code == 0
    assert f"{len(CONTRACT_NAMES)} environment variable names match" in out


def test_the_incident_s_live_configuration_fails(capsys: pytest.CaptureFixture[str]) -> None:
    """What GetFunctionConfiguration returned to the deploy roles: an error, no variables.
    The error message names the caller's ARN, so only its code may be printed."""
    broken = _config(
        Environment={
            "Error": {
                "ErrorCode": "AccessDeniedException",
                "Message": f"Lambda was unable to decrypt the environment variables because KMS access was denied. {SECRET}",
            }
        }
    )
    code, out = _run(["function-config", str(CONTRACT)], broken, capsys)
    assert code == 1
    assert "could not read the function's environment (AccessDeniedException)" in out
    assert "Function cannot start" in out


def test_a_function_missing_a_variable_fails_and_names_it(capsys: pytest.CaptureFixture[str]) -> None:
    """The state the owner's first apply left: three variables added later never landed."""
    later = ["GLOBAL_DAILY_POOL_QUOTA", "POOL_FILLER_DAILY_QUOTA", "USER_DAILY_POOL_QUOTA"]
    variables = {k: v for k, v in ENVIRONMENT.items() if k not in later}
    code, out = _run(["function-config", str(CONTRACT)], _config(Environment={"Variables": variables}), capsys)
    assert code == 1
    assert f"missing from the live function: {', '.join(sorted(later))}" in out


def test_a_variable_the_contract_does_not_list_fails(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _run(["function-config", str(CONTRACT)], _config(Environment={"Variables": {**ENVIRONMENT, "DEBUG": SECRET}}), capsys)
    assert code == 1
    assert "does not list: DEBUG" in out


TEAM_ENVIRONMENT = {name: SECRET for name in json.loads(CONTRACT.read_text())["teamMode"]["environment"]}


def test_a_function_with_all_of_team_mode_passes(capsys: pytest.CaptureFixture[str]) -> None:
    variables = {**ENVIRONMENT, **TEAM_ENVIRONMENT}
    code, out = _run(["function-config", str(CONTRACT)], _config(Environment={"Variables": variables}), capsys)
    assert code == 0
    assert f"{len(CONTRACT_NAMES) + 3} environment variable names match" in out


@pytest.mark.parametrize("name", sorted(TEAM_ENVIRONMENT))
def test_a_function_with_some_of_team_mode_fails_and_names_the_rest(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    others = sorted(set(TEAM_ENVIRONMENT) - {name})
    code, out = _run(["function-config", str(CONTRACT)], _config(Environment={"Variables": {**ENVIRONMENT, name: SECRET}}), capsys)
    assert code == 1
    assert f"missing from the live function: {', '.join(others)}" in out


@pytest.mark.parametrize(("key", "value"), [("State", "Failed"), ("State", "Pending"), ("LastUpdateStatus", "Failed"), ("LastUpdateStatus", "InProgress")])
def test_a_function_that_is_not_active_and_updated_fails(key: str, value: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(["function-config", str(CONTRACT)], _config(**{key: value}), capsys)[0] == 1


def test_a_function_without_any_environment_fails(capsys: pytest.CaptureFixture[str]) -> None:
    config = _config()
    del config["Environment"]
    assert _run(["function-config", str(CONTRACT)], config, capsys)[0] == 1


# --- smoke test ----------------------------------------------------------------------

# What dev's API answers (observed): the JWT authorizer's refusal of a request with no
# token, before the function runs.
AUTHORIZER_REFUSAL = Answer(401, b'{"message":"Unauthorized"}', {"content-type": "application/json", "www-authenticate": "Bearer"})
# What the function itself answers to the same request when no authorizer is in front
# of the route (no JWT claims in the event): taken from the real handler
# (backend/src/phishai/api/auth.py, problems.py), GET /v1/me/progress with no
# requestContext.authorizer.
FUNCTION_UNAUTHENTICATED = Answer(
    401,
    b'{"type":"urn:phishai:problem:unauthenticated","title":"Unauthorized","status":401,"code":"unauthenticated",'
    b'"detail":"Sign in to use this operation.","requestId":"req-abc123"}',
    {"content-type": "application/problem+json"},
)
HEALTHY = {
    deploy_guards.PUBLIC_PATH: Answer(200, json.dumps({"scenarios": [{"id": "x"}]}).encode()),
    deploy_guards.PROTECTED_PATH: AUTHORIZER_REFUSAL,
}
CRASHING = Answer(500, b'{"message":"Internal Server Error"}')


def _smoke(answers: dict[str, list[Answer]]) -> tuple[list[str], list[str], list[float]]:
    calls: list[str] = []
    slept: list[float] = []

    def get(url: str) -> Answer:
        path = url.removeprefix("https://api-dev.example.com")
        calls.append(path)
        queue = answers[path]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    problems = deploy_guards.smoke_problems("https://api-dev.example.com/", get=get, sleep=slept.append, log=lambda _: None)
    return problems, calls, slept


def test_a_healthy_api_passes_at_once() -> None:
    problems, calls, slept = _smoke({p: [a] for p, a in HEALTHY.items()})
    assert problems == [] and slept == []
    assert calls == [deploy_guards.PUBLIC_PATH, deploy_guards.PROTECTED_PATH]


def test_a_cold_start_is_retried_within_the_bound() -> None:
    problems, calls, slept = _smoke({deploy_guards.PUBLIC_PATH: [CRASHING, CRASHING, HEALTHY[deploy_guards.PUBLIC_PATH]], deploy_guards.PROTECTED_PATH: [HEALTHY[deploy_guards.PROTECTED_PATH]]})
    assert problems == []
    assert calls.count(deploy_guards.PUBLIC_PATH) == 3 and len(slept) == 2


def test_the_incident_s_api_fails_after_a_bounded_number_of_attempts() -> None:
    problems, calls, slept = _smoke({deploy_guards.PUBLIC_PATH: [CRASHING], deploy_guards.PROTECTED_PATH: [HEALTHY[deploy_guards.PROTECTED_PATH]]})
    assert problems == [f"GET {deploy_guards.PUBLIC_PATH}: 500 with a gateway error body"]
    assert calls.count(deploy_guards.PUBLIC_PATH) == deploy_guards.ATTEMPTS
    assert len(slept) == deploy_guards.ATTEMPTS - 1


def _time_to_fail(succeed_on_last_public_attempt: bool) -> float:
    """Seconds the smoke test takes when every request waits for its whole timeout,
    on a clock that only the requests and the sleeps move."""
    clock = [0.0]
    public_calls = [0]

    def get(url: str) -> Answer:
        clock[0] += deploy_guards.TIMEOUT_SECONDS
        if url.endswith(deploy_guards.PUBLIC_PATH):
            public_calls[0] += 1
            if succeed_on_last_public_attempt and public_calls[0] == deploy_guards.ATTEMPTS:
                return HEALTHY[deploy_guards.PUBLIC_PATH]
        raise TimeoutError

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    problems = deploy_guards.smoke_problems("https://api-dev.example.com", get=get, sleep=sleep, log=lambda _: None)
    assert problems
    return clock[0]


def test_the_worst_case_covers_both_routes_and_is_the_stated_budget() -> None:
    """The routes run one after the other, so the bound is both routes' attempts:
    7 minutes 40 seconds, the figure deploy.yml and infra/README.md state."""
    assert deploy_guards.ROUTES == (deploy_guards.PUBLIC_PATH, deploy_guards.PROTECTED_PATH)
    assert deploy_guards.ROUTE_BUDGET_SECONDS == 230
    assert deploy_guards.SMOKE_BUDGET_SECONDS == 460
    assert _time_to_fail(succeed_on_last_public_attempt=False) == deploy_guards.SMOKE_BUDGET_SECONDS
    # A public route that answers only on its last attempt, then a failing signed-in route.
    assert _time_to_fail(succeed_on_last_public_attempt=True) == deploy_guards.SMOKE_BUDGET_SECONDS


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        (deploy_guards.PUBLIC_PATH, Answer(200, b'{"message":"Internal Server Error"}')),
        (deploy_guards.PUBLIC_PATH, Answer(200, b'{"scenarios":[]}')),
        (deploy_guards.PUBLIC_PATH, Answer(200, b"<html>")),
        (deploy_guards.PUBLIC_PATH, Answer(403, b'{"message":"Forbidden"}')),
        (deploy_guards.PUBLIC_PATH, Answer(503, b'{"type":"about:blank","status":503}')),
        # No authorizer in front of a signed-in route: the function answers its own 401.
        (deploy_guards.PROTECTED_PATH, FUNCTION_UNAUTHENTICATED),
        (deploy_guards.PROTECTED_PATH, Answer(401, FUNCTION_UNAUTHENTICATED.body)),
        (deploy_guards.PROTECTED_PATH, Answer(401, b'{"message":"Unauthorized"}', {"content-type": "application/problem+json", "www-authenticate": "Bearer"})),
        # A 401 without the authorizer's challenge, or with another body or scheme.
        (deploy_guards.PROTECTED_PATH, Answer(401, b'{"message":"Unauthorized"}')),
        (deploy_guards.PROTECTED_PATH, Answer(401, b'{"message":"Forbidden"}', {"www-authenticate": "Bearer"})),
        (deploy_guards.PROTECTED_PATH, Answer(401, b"", {"www-authenticate": "Bearer"})),
        (deploy_guards.PROTECTED_PATH, Answer(401, b'{"message":"Unauthorized"}', {"www-authenticate": "Basic realm=x"})),
        (deploy_guards.PROTECTED_PATH, Answer(200, b"{}")),
        (deploy_guards.PROTECTED_PATH, Answer(502, b'{"message":"Bad Gateway"}')),
    ],
)
def test_any_unexpected_answer_fails(path: str, answer: Answer) -> None:
    answers = {p: [a] for p, a in HEALTHY.items()}
    answers[path] = [answer]
    problems, _, _ = _smoke(answers)
    assert len(problems) == 1 and problems[0].startswith(f"GET {path}:")


def test_the_function_s_own_401_is_named_as_a_missing_authorizer() -> None:
    assert deploy_guards.protected_problem(FUNCTION_UNAUTHENTICATED) == (
        "401 from the function, not the JWT authorizer: the route has no authorizer in front of it"
    )
    assert deploy_guards.protected_problem(AUTHORIZER_REFUSAL) is None
    # The challenge after a bad token carries parameters; the scheme is what counts.
    assert deploy_guards.protected_problem(Answer(401, AUTHORIZER_REFUSAL.body, {"www-authenticate": 'Bearer scope="x" error="invalid_token"'})) is None


def test_no_answer_at_all_fails() -> None:
    def get(url: str) -> Answer:
        raise TimeoutError

    problems = deploy_guards.smoke_problems("https://api-dev.example.com", get=get, sleep=lambda _: None, log=lambda _: None)
    assert problems == [f"GET {deploy_guards.PUBLIC_PATH}: no answer (TimeoutError)", f"GET {deploy_guards.PROTECTED_PATH}: no answer (TimeoutError)"]


def test_only_an_https_api_url_is_called() -> None:
    assert deploy_guards.smoke_problems("http://api-dev.example.com", get=lambda _: pytest.fail("called")) != []


# The real HTTP client, against a local server: status codes, error bodies and headers
# reach the checks as they would from API Gateway.
class _Gateway(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        status, body = (200, b'{"scenarios":[{"id":"x"}]}') if self.path.startswith("/v1/demo/") else (401, b'{"message":"Unauthorized"}')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        pass


@pytest.fixture
def local_gateway() -> Iterator[str]:
    server = http.server.HTTPServer(("127.0.0.1", 0), _Gateway)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()


def test_the_http_client_reads_status_and_body_of_errors_too(local_gateway: str) -> None:
    assert deploy_guards.fetch(local_gateway + deploy_guards.PUBLIC_PATH).status == 200
    answer = deploy_guards.fetch(local_gateway + deploy_guards.PROTECTED_PATH)
    assert (answer.status, answer.body) == (401, b'{"message":"Unauthorized"}')
    assert answer.headers["www-authenticate"] == "Bearer" and answer.headers["content-type"] == "application/json"
    assert deploy_guards.public_problem(deploy_guards.fetch(local_gateway + deploy_guards.PUBLIC_PATH)) is None
    assert deploy_guards.protected_problem(answer) is None
