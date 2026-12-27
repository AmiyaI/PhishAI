"""Checks the deploy workflow runs around and after `terraform apply`.

A deploy once reported success for a day while the function it updated could not
start: the deploy roles could not decrypt the function's environment, so every plan
proposed adding all of it, every apply "applied" it without effect, and nothing after
the apply looked at what AWS now ran (docs/incidents.md). Each subcommand reads its
input, prints names and verdicts only (never a value: plans and function
configurations hold settings and secrets, and the deploy log is public), and exits 1
when the deploy must stop.

  plan-changes   stdin: `terraform show -json <plan>`. Prints the changed managed
                 resources, their actions and, for an update, the names of the
                 attributes that change: the list the apply job compares with the
                 reviewed plan.
  converge       stdin: `terraform show -json` of a plan made right after the apply.
                 Fails if anything still differs, beyond ALLOWED_PERSISTENT_DIFFS.
  function-config CONTRACT
                 stdin: `aws lambda get-function-configuration`. Fails if Lambda could
                 not read the environment (Environment.Error), if the function is not
                 active and updated, or if its variable names differ from the contract's.
  smoke API_URL  Calls a public route that makes no paid call and a signed-in route
                 without a token; fails on a 5xx, a gateway error body on the public
                 route, a 401 that the function rather than the JWT authorizer gave,
                 or any other unexpected answer, after a bounded retry for a cold
                 start (SMOKE_BUDGET_SECONDS for both routes).

Standard library only: the deploy runs it with the runner's python3.
Run the tests: pytest .github/scripts
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Differences a plan shows again on every run however often it is applied, by exact
# resource address. Each needs its proof here, and each is excused only in the shape
# that proof covers; nothing else is.
#
# aws_amplify_branch.site basic_auth_credentials (dev, the only environment with basic
# auth): Amplify does not return the credentials it was given (base64 of
# user:password) but a transformed value of another length, and the AWS provider
# (v6.73, internal/service/amplify/branch.go) stores what GetBranch returns and, with
# basic auth enabled, suppresses the diff only when old == new. Every plan therefore
# shows the attribute as changed and every apply sends the same credentials again.
# Observed on every dev plan; the value is sensitive, so the plan shows no value.
# Excused only as an in-place update of exactly that address whose one changed
# attribute is the credentials, with basic auth on before and after, and with known,
# non-empty credentials on both sides: another branch, a removal, an unknown value or
# any other attribute beside it fails. The cost, accepted: a preview password change
# that did not take effect looks the same, so it is verified by hand (infra/README.md,
# Access to dev).
@dataclass(frozen=True)
class PersistentDiff:
    attributes: frozenset[str]
    # A boolean attribute that must be true before and after the update.
    enabled_by: str


ALLOWED_PERSISTENT_DIFFS: Mapping[str, PersistentDiff] = {
    "aws_amplify_branch.site": PersistentDiff(frozenset({"basic_auth_credentials"}), enabled_by="enable_basic_auth"),
}

# The live configuration must carry what infra/lambda.tf sets.
ACTIVE = "Active"
UPDATED = "Successful"

# Smoke test. A public route that makes no model or speech call (the demo is served
# from the package, api/openapi.yaml), and a signed-in route the JWT authorizer must
# refuse before the function runs.
PUBLIC_PATH = "/v1/demo/scenarios?type=email"
PROTECTED_PATH = "/v1/me/progress"
ROUTES = (PUBLIC_PATH, PROTECTED_PATH)
ATTEMPTS = 6
RETRY_SECONDS = 10.0
TIMEOUT_SECONDS = 30.0
# Bounded. The routes are checked one after the other, each with its own attempts
# (the second still runs when the first failed, so the log shows both), so the worst
# case is both routes timing out on every attempt:
# len(ROUTES) * (ATTEMPTS * TIMEOUT_SECONDS + (ATTEMPTS - 1) * RETRY_SECONDS)
# = 2 * 230 s = 460 s, 7 minutes 40 seconds. The workflow step's time limit
# (deploy.yml, Smoke test the deployed API) is above it and is the hard stop.
ROUTE_BUDGET_SECONDS = ATTEMPTS * TIMEOUT_SECONDS + (ATTEMPTS - 1) * RETRY_SECONDS
SMOKE_BUDGET_SECONDS = len(ROUTES) * ROUTE_BUDGET_SECONDS
# How API Gateway's JWT authorizer refuses a request without a token, before the
# function runs (observed on dev's API): 401, this exact body, and a WWW-Authenticate
# Bearer challenge. Without the authorizer the function answers instead, also 401 but
# with a problem details body (application/problem+json, code "unauthenticated") and
# no challenge, so that answer fails: the route would have lost its authorizer.
AUTHORIZER_REFUSAL_BODY = {"message": "Unauthorized"}
AUTHORIZER_CHALLENGE = "bearer"
PROBLEM_CONTENT_TYPE = "application/problem+json"
USER_AGENT = "phishai-deploy-smoke-test"


# --- plans -------------------------------------------------------------------------


def _contains_true(value: Any) -> bool:
    """after_unknown marks an unknown value with true, at any depth."""
    if value is True:
        return True
    if isinstance(value, Mapping):
        return any(_contains_true(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_true(v) for v in value)
    return False


def changed_attributes(change: Mapping[str, Any]) -> list[str]:
    """Top level attribute names whose planned value differs, or becomes unknown."""
    before = change.get("before") or {}
    after = change.get("after") or {}
    unknown = change.get("after_unknown") or {}
    names = set(before) | set(after) | set(unknown)
    return sorted(n for n in names if before.get(n) != after.get(n) or _contains_true(unknown.get(n)))


@dataclass(frozen=True)
class Change:
    address: str
    type: str
    actions: tuple[str, ...]
    importing: bool
    attributes: tuple[str, ...]
    # The plan's before, after and after_unknown, for ALLOWED_PERSISTENT_DIFFS only.
    # Never printed: they hold settings and secrets.
    values: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def summary(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "actions": list(self.actions),
            "importing": self.importing,
            "attributes": list(self.attributes),
        }

    def describe(self) -> str:
        what = "/".join(self.actions) + (" (import)" if self.importing else "")
        attrs = f" [{', '.join(self.attributes)}]" if self.attributes else ""
        return f"{self.address}: {what}{attrs}"


def plan_changes(plan: Mapping[str, Any]) -> list[Change]:
    """Every managed resource the plan changes, sorted by address."""
    found = []
    for rc in plan.get("resource_changes") or []:
        if rc.get("mode") != "managed":
            continue
        change = rc.get("change") or {}
        actions = tuple(change.get("actions") or [])
        importing = change.get("importing") is not None
        if actions == ("no-op",) and not importing:
            continue
        attributes = tuple(changed_attributes(change)) if actions == ("update",) else ()
        values = {k: change.get(k) or {} for k in ("before", "after", "after_unknown")}
        found.append(Change(rc["address"], rc.get("type", ""), actions, importing, attributes, values))
    return sorted(found, key=lambda c: c.address)


def changed_outputs(plan: Mapping[str, Any]) -> list[str]:
    return sorted(name for name, c in (plan.get("output_changes") or {}).items() if tuple(c.get("actions") or []) != ("no-op",))


def is_allowed_persistent_diff(change: Change) -> bool:
    allowed = ALLOWED_PERSISTENT_DIFFS.get(change.address)
    if allowed is None or change.actions != ("update",) or change.importing or set(change.attributes) != allowed.attributes:
        return False
    before, after, unknown = (change.values.get(k) or {} for k in ("before", "after", "after_unknown"))
    if not (before.get(allowed.enabled_by) is True and after.get(allowed.enabled_by) is True):
        return False
    return all(
        not _contains_true(unknown.get(name)) and all(isinstance(v.get(name), str) and v.get(name) for v in (before, after))
        for name in allowed.attributes
    )


def converge_problems(plan: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """(what still differs, what differs but is excused) right after an apply."""
    remaining, excused = [], []
    for change in plan_changes(plan):
        (excused if is_allowed_persistent_diff(change) else remaining).append(change.describe())
    remaining += [f"output {name}: changes" for name in changed_outputs(plan)]
    return remaining, excused


# --- the live function -------------------------------------------------------------


def function_config_problems(config: Mapping[str, Any], expected_names: Iterable[str], team_names: Iterable[str] = ()) -> list[str]:
    """What is wrong with the live function. `team_names` are team mode's variables
    (function-contract.json, teamMode): the function has all of them or none, so one of
    them alone makes the others missing."""
    problems = []
    environment = config.get("Environment") or {}
    error = environment.get("Error")
    if error:
        # The message can name the caller's ARN, so only the code is printed.
        problems.append(
            f"Lambda could not read the function's environment ({error.get('ErrorCode', 'unknown error')}): "
            "the deploy roles cannot decrypt it, so Terraform saw an empty environment and the apply changed nothing. "
            "See infra/README.md, Function cannot start."
        )
    names = set((environment.get("Variables") or {}).keys())
    expected = set(expected_names)
    team = set(team_names)
    if names & team:
        expected |= team
    if not error:
        if missing := sorted(expected - names):
            problems.append(f"environment variables missing from the live function: {', '.join(missing)}")
        if extra := sorted(names - expected):
            problems.append(f"environment variables on the live function that infra/function-contract.json does not list: {', '.join(extra)}")
    if config.get("State") != ACTIVE:
        problems.append(f"function state is {config.get('State')!r}, not {ACTIVE!r} ({config.get('StateReasonCode', 'no reason code')})")
    if config.get("LastUpdateStatus") != UPDATED:
        problems.append(
            f"last update status is {config.get('LastUpdateStatus')!r}, not {UPDATED!r} ({config.get('LastUpdateStatusReasonCode', 'no reason code')})"
        )
    return problems


# --- smoke test ----------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes
    # Header names in lower case.
    headers: Mapping[str, str] = field(default_factory=dict)


def _headers(message: Any) -> dict[str, str]:
    return {name.lower(): value for name, value in message.items()}


def fetch(url: str) -> Answer:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 (https URL from Terraform)
            return Answer(response.status, response.read(), _headers(response.headers))
    except urllib.error.HTTPError as e:
        return Answer(e.code, e.read(), _headers(e.headers))


def _json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except ValueError:
        return None


def is_gateway_error(body: bytes) -> bool:
    """API Gateway's own error body ({"message": "..."}), never a problem details body."""
    parsed = _json(body)
    return isinstance(parsed, Mapping) and set(parsed) == {"message"}


def public_problem(answer: Answer) -> str | None:
    if answer.status >= 500 or is_gateway_error(answer.body):
        return f"{answer.status} with {'a gateway error' if is_gateway_error(answer.body) else 'an error'} body"
    if answer.status != 200:
        return f"{answer.status}, expected 200"
    parsed = _json(answer.body)
    if not (isinstance(parsed, Mapping) and isinstance(parsed.get("scenarios"), list) and parsed["scenarios"]):
        return "200 without a non-empty scenarios list"
    return None


def is_problem_details(answer: Answer) -> bool:
    """The function's own error answer (RFC 9457), as opposed to the gateway's."""
    parsed = _json(answer.body)
    content_type = answer.headers.get("content-type", "").split(";")[0].strip().lower()
    return content_type == PROBLEM_CONTENT_TYPE or (isinstance(parsed, Mapping) and {"type", "status", "code"} <= set(parsed))


def protected_problem(answer: Answer) -> str | None:
    if answer.status >= 500:
        return f"{answer.status}, a server error"
    if answer.status != 401:
        return f"{answer.status}, expected 401 (the JWT authorizer refusing a request without a token)"
    if is_problem_details(answer):
        return "401 from the function, not the JWT authorizer: the route has no authorizer in front of it"
    scheme = (answer.headers.get("www-authenticate", "").split() or [""])[0].lower()
    if _json(answer.body) != AUTHORIZER_REFUSAL_BODY or scheme != AUTHORIZER_CHALLENGE:
        return "401 without the JWT authorizer's refusal (a WWW-Authenticate Bearer challenge and its Unauthorized body)"
    return None


def smoke_problems(
    api_url: str,
    get: Callable[[str], Answer] = fetch,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> list[str]:
    base = api_url.rstrip("/")
    if not base.startswith("https://"):
        return [f"the API URL must be https, got {base!r}"]
    problems = []
    checks: Mapping[str, Callable[[Answer], str | None]] = {PUBLIC_PATH: public_problem, PROTECTED_PATH: protected_problem}
    for path in ROUTES:
        check = checks[path]
        problem: str | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                problem = check(get(base + path))
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                problem = f"no answer ({type(e).__name__})"
            if problem is None:
                log(f"GET {path}: ok (attempt {attempt})")
                break
            log(f"GET {path}: {problem} (attempt {attempt} of {ATTEMPTS})")
            if attempt < ATTEMPTS:
                sleep(RETRY_SECONDS)
        if problem is not None:
            problems.append(f"GET {path}: {problem}")
    return problems


# --- entry point ---------------------------------------------------------------------


def _error(message: str) -> None:
    print(f"::error::{message}")


def main(argv: list[str], stdin: Any = sys.stdin) -> int:
    if not argv:
        print(__doc__)
        return 2
    command, args = argv[0], argv[1:]
    if command == "plan-changes" and not args:
        print(json.dumps([c.summary() for c in plan_changes(json.load(stdin))], indent=2, sort_keys=True))
        return 0
    if command == "converge" and not args:
        remaining, excused = converge_problems(json.load(stdin))
        for line in excused:
            print(f"Excused, shown by every plan (deploy_guards.py, ALLOWED_PERSISTENT_DIFFS): {line}")
        if remaining:
            for line in remaining:
                print(f"Still differs after the apply: {line}")
            _error(
                "The plan right after the apply still has changes, so the apply did not reach what the code describes. "
                "The site was not published. A change planned again on every deploy means the deploy roles cannot read "
                "or write it: see infra/README.md, Deploy did not converge."
            )
            return 1
        print("Converged: a fresh plan has nothing left to change.")
        return 0
    if command == "function-config" and len(args) == 1:
        contract = json.loads(Path(args[0]).read_text())
        expected, team = contract["environment"], contract["teamMode"]["environment"]
        config = json.load(stdin)
        problems = function_config_problems(config, expected, team)
        for problem in problems:
            _error(f"Live function: {problem}")
        if problems:
            _error("The site was not published. See infra/README.md, Function cannot start.")
            return 1
        count = len(config["Environment"]["Variables"])
        print(f"Live function: active, updated, and its {count} environment variable names match infra/function-contract.json.")
        return 0
    if command == "smoke" and len(args) == 1:
        problems = smoke_problems(args[0])
        for problem in problems:
            _error(f"Smoke test: {problem}")
        if problems:
            _error("The deployed API is not answering. The site was not published. See infra/README.md, Function cannot start.")
            return 1
        print("Smoke test: the public route answers and the JWT authorizer refuses the signed-in route without a token.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
