"""The backend and api/openapi.yaml agree: routes, status codes, enums, limits and payloads."""

import json

import pytest
from jsonschema import ValidationError
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.api.requests import MAX_ANALYSIS_CHARS, SCENARIO_ID
from phishai.domain.analysis import AnalysisVerdict, Level, MessageKind
from phishai.domain.demo import load_demo_pool
from phishai.domain.grading import grade
from phishai.domain.models import (
    MAX_TRANSCRIPT_CHARS,
    IndicatorCategory,
    Scenario,
    ScenarioType,
    Verdict,
)
from phishai.domain.profile import MAX_RECENT
from tests.api.harness import build_api, http_event, invoke
from tests.contract.openapi import (
    documented_statuses,
    operations,
    spec,
    validate_response,
    validate_schema,
)

SCHEMAS = spec()["components"]["schemas"]

# Statuses the Lambda itself returns, per operation. Every one is exercised in tests/api.
LAMBDA_STATUSES = {
    "listDemoScenarios": {200, 400},
    "submitDemoAttempt": {200, 400, 404},
    "generateScenario": {201, 400, 401, 429, 502},
    "submitAttempt": {200, 400, 401, 404},
    "getScenarioAudio": {200, 401, 404, 409, 429},
    "getProgress": {200, 401},
    "analyzeMessage": {200, 400, 401, 429, 502},
}
# Returned by API Gateway stage throttling before the Lambda runs.
GATEWAY_STATUSES = {"listDemoScenarios": {429}, "submitDemoAttempt": {429}}


def test_every_documented_status_is_produced_by_the_lambda_or_the_gateway() -> None:
    assert set(operations()) == set(LAMBDA_STATUSES)
    for operation_id in operations():
        produced = LAMBDA_STATUSES[operation_id] | GATEWAY_STATUSES.get(operation_id, set())
        assert produced == documented_statuses(operation_id), operation_id


@pytest.mark.parametrize("operation_id", sorted(LAMBDA_STATUSES))
def test_every_operation_has_a_route(dynamodb: DynamoDBClient, operation_id: str) -> None:
    api = build_api(dynamodb)
    method, template = operations()[operation_id]
    path = template.format(scenarioId="contract-probe")
    response = invoke(api.app, http_event(method, path, body="{}"))
    assert response.body.get("detail") != "No such route."


@pytest.mark.parametrize(
    ("schema", "values"),
    [
        ("ScenarioType", [t.value for t in ScenarioType]),
        ("Verdict", [v.value for v in Verdict]),
        ("IndicatorCategory", [c.value for c in IndicatorCategory]),
    ],
)
def test_domain_enums_match_the_contract(schema: str, values: list[str]) -> None:
    assert SCHEMAS[schema]["enum"] == values


def test_analysis_enums_match_the_contract() -> None:
    analysis = SCHEMAS["Analysis"]["properties"]
    assert analysis["verdict"]["enum"] == [v.value for v in AnalysisVerdict]
    assert analysis["confidence"]["enum"] == [lvl.value for lvl in Level]
    request = spec()["paths"]["/v1/analyses"]["post"]["requestBody"]["content"]
    properties = request["application/json"]["schema"]["properties"]
    assert properties["kind"]["enum"] == [k.value for k in MessageKind]
    assert properties["content"]["maxLength"] == MAX_ANALYSIS_CHARS


def test_limits_match_the_contract() -> None:
    parameter = spec()["components"]["parameters"]["ScenarioId"]["schema"]
    assert parameter["pattern"] == SCENARIO_ID.pattern
    assert SCHEMAS["VoiceContent"]["properties"]["transcript"]["maxLength"] == MAX_TRANSCRIPT_CHARS
    assert SCHEMAS["Progress"]["properties"]["recent"]["maxItems"] == MAX_RECENT


@pytest.mark.parametrize("scenario", load_demo_pool(), ids=lambda s: s.id)
def test_demo_pool_validates_as_public_scenarios(scenario: Scenario) -> None:
    view = scenario.view().model_dump(mode="json", exclude_none=True)
    validate_schema("/components/schemas/Scenario", json.loads(json.dumps(view)))


@pytest.mark.parametrize("scenario", load_demo_pool(), ids=lambda s: s.id)
def test_demo_grading_validates_as_attempt_results(scenario: Scenario) -> None:
    result = grade(scenario, Verdict.PHISHING)
    validate_schema("/components/schemas/AttemptResult", result.model_dump(mode="json"))


def test_the_validator_rejects_responses_that_break_the_contract() -> None:
    with pytest.raises(ValidationError):
        validate_response(
            "submitAttempt", 200, "application/json", {"correct": True, "answer": "phishing"}
        )
    with pytest.raises(ValidationError):  # formats are enforced, not just types
        validate_response(
            "getScenarioAudio", 200, "application/json", {"url": "no", "expiresInSeconds": 1}
        )
    with pytest.raises(AssertionError, match="never returns"):
        validate_response("getProgress", 404, "application/problem+json", {})
    with pytest.raises(AssertionError, match="not documented"):
        validate_response("getProgress", 200, "text/plain", {})
