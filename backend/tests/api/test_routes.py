"""Every route and every status code the Lambda produces, validated against the contract."""

import io
from typing import Any

import pytest
from botocore.response import StreamingBody
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.domain.analysis import MAX_ANALYZER_TURNS
from tests.api.harness import (
    DAILY_QUOTA,
    OTHER_USER,
    URL_TTL,
    USER,
    Api,
    build_api,
    http_event,
    invoke,
)
from tests.bedrock_stubs import text_response, tool_use_response
from tests.contract.openapi import validate_problem

VOICE_OUTPUT = {
    "content": {
        "kind": "voice",
        "callerId": "(312) 555-0148",
        "claimedIdentity": "Fernhill Savings fraud team",
        "transcript": "This is the fraud team. Read me the code we just texted you right now.",
    },
    "redFlags": [
        {"category": "credential_request", "evidence": "Read me the code we just texted you"},
        {"category": "urgency_or_threat", "evidence": "right now"},
    ],
    "explanation": "Banks never ask you to read back a one-time code.",
}
REAL_PHONE_OUTPUT = {
    **VOICE_OUTPUT,
    "content": {
        "kind": "voice",
        "callerId": "(212) 736-5000",
        "claimedIdentity": "Fernhill Savings fraud team",
        "transcript": "This is the fraud team. Read me the code we just texted you right now.",
    },
}
EMAIL_OUTPUT = {
    "content": {
        "kind": "email",
        "fromName": "Northwind Payroll",
        "fromAddress": "payroll@northwind-hr.test",
        "subject": "Direct deposit update",
        "body": "Confirm your bank login today or your salary will be held.",
    },
    "redFlags": [{"category": "credential_request", "evidence": "Confirm your bank login"}],
    "explanation": "Payroll never asks for your bank login.",
}
ANALYSIS = {
    "verdict": "likely_phishing",
    "confidence": "high",
    "summary": "The link hides a different domain.",
    "indicators": [
        {"category": "suspicious_link", "evidence": "https://evil.test", "severity": "high"}
    ],
    "recommendedActions": ["Do not use the link."],
}
MP3 = b"ID3fake"


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb)


def _generate(api: Api, output: dict[str, Any] = VOICE_OUTPUT, kind: str = "voice") -> str:
    api.bedrock.add_response("converse", text_response(output))
    response = api.call("generateScenario", json_body={"type": kind})
    assert response.status == 201
    scenario_id: str = response.body["id"]
    return scenario_id


def _expect_polly(api: Api) -> None:
    api.polly.add_response(
        "synthesize_speech",
        {"AudioStream": StreamingBody(io.BytesIO(MP3), len(MP3)), "ContentType": "audio/mpeg"},
    )


# listDemoScenarios


@pytest.mark.parametrize("kind", ["email", "voice", "web"])
def test_list_demo_returns_five_scenarios_without_answers(api: Api, kind: str) -> None:
    response = api.call("listDemoScenarios", user=None, query={"type": kind})
    assert response.status == 200
    scenarios = response.body["scenarios"]
    assert len(scenarios) == 5
    assert all(s["type"] == kind and "answer" not in s and "redFlags" not in s for s in scenarios)


@pytest.mark.parametrize("query", [None, {"type": "sms"}])
def test_list_demo_requires_a_valid_type(api: Api, query: dict[str, str] | None) -> None:
    response = api.call("listDemoScenarios", user=None, query=query)
    assert response.status == 400
    assert "type" in response.body["detail"]


# submitDemoAttempt


def test_demo_attempt_is_graded_without_sign_in(api: Api) -> None:
    response = api.call(
        "submitDemoAttempt",
        user=None,
        scenarioId="demo-email-01",
        json_body={"verdict": "legitimate"},
    )
    assert response.status == 200
    assert response.body["correct"] is False
    assert response.body["answer"] == "phishing"
    assert response.body["redFlags"]
    assert api.bedrock_calls == []


@pytest.mark.parametrize(
    "raw_body",
    ["", "{", '{"verdict": "maybe"}', '{"verdict": "phishing", "extra": 1}', "[]"],
    ids=["missing", "malformed", "bad-enum", "extra-field", "not-object"],
)
def test_demo_attempt_rejects_invalid_bodies(api: Api, raw_body: str) -> None:
    response = api.call(
        "submitDemoAttempt", user=None, scenarioId="demo-email-01", raw_body=raw_body
    )
    assert response.status == 400


@pytest.mark.parametrize("scenario_id", ["short", "UPPER-CASE-ID", "a" * 65])
def test_demo_attempt_rejects_ids_outside_the_contract_pattern(api: Api, scenario_id: str) -> None:
    response = api.call(
        "submitDemoAttempt", user=None, scenarioId=scenario_id, json_body={"verdict": "phishing"}
    )
    assert response.status == 400


def test_demo_attempt_unknown_scenario_is_404(api: Api) -> None:
    response = api.call(
        "submitDemoAttempt",
        user=None,
        scenarioId="demo-email-99",
        json_body={"verdict": "phishing"},
    )
    assert response.status == 404


# generateScenario


def test_generate_returns_201_without_the_answer(api: Api) -> None:
    api.bedrock.add_response("converse", text_response(VOICE_OUTPUT))
    response = api.call("generateScenario", json_body={"type": "voice"})
    assert response.status == 201
    assert set(response.body) == {"id", "type", "difficulty", "content"}
    assert response.body["content"]["kind"] == "voice"
    assert response.body["difficulty"] == 1
    api.bedrock.assert_no_pending_responses()


def test_generate_targets_the_learners_weakest_indicator(api: Api) -> None:
    scenario_id = _generate(api)
    api.call("submitAttempt", scenarioId=scenario_id, json_body={"verdict": "legitimate"})
    _generate(api, EMAIL_OUTPUT, "email")
    prompt = api.bedrock_calls[-1]["messages"][0]["content"][0]["text"]
    assert "credential_request" in prompt.split("misses:")[1]


def test_generate_requires_sign_in(api: Api) -> None:
    response = api.call("generateScenario", user=None, json_body={"type": "voice"})
    assert response.status == 401
    assert api.bedrock_calls == []


@pytest.mark.parametrize("user", ["", "user/../../etc", "x" * 129])
def test_malformed_subject_claims_are_rejected(api: Api, user: str) -> None:
    response = api.call("generateScenario", user=user, json_body={"type": "voice"})
    assert response.status == 401


@pytest.mark.parametrize("body", [{}, {"type": "sms"}, {"type": "voice", "difficulty": 5}])
def test_generate_validates_the_body(api: Api, body: dict[str, Any]) -> None:
    assert api.call("generateScenario", json_body=body).status == 400


def test_generate_over_daily_quota_is_429_with_retry_after(api: Api) -> None:
    for _ in range(DAILY_QUOTA):
        _generate(api)
    response = api.call("generateScenario", json_body={"type": "voice"})
    assert response.status == 429
    assert response.headers["Retry-After"] == "7200"
    assert len(api.bedrock_calls) == DAILY_QUOTA


@pytest.mark.parametrize(
    ("response", "detail"),
    [
        (text_response("blocked", "guardrail_intervened"), "safety"),
        (text_response("{oops"), "usable"),
        (text_response(REAL_PHONE_OUTPUT), "usable"),
    ],
    ids=["guardrail", "malformed-json", "real-phone-number"],
)
def test_generate_maps_model_failures_to_502(
    api: Api, response: dict[str, Any], detail: str
) -> None:
    api.bedrock.add_response("converse", response)
    result = api.call("generateScenario", json_body={"type": "voice"})
    assert result.status == 502
    assert detail in result.body["detail"]


def test_generate_throttled_model_is_502(api: Api) -> None:
    api.bedrock.add_client_error(
        "converse", service_error_code="ThrottlingException", http_status_code=429
    )
    result = api.call("generateScenario", json_body={"type": "voice"})
    assert result.status == 502
    assert "busy" in result.body["detail"]


# submitAttempt


def test_attempt_is_graded_recorded_and_idempotent(api: Api) -> None:
    scenario_id = _generate(api)
    first = api.call("submitAttempt", scenarioId=scenario_id, json_body={"verdict": "phishing"})
    assert first.status == 200
    assert first.body["correct"] is True
    assert first.body["explanation"] == VOICE_OUTPUT["explanation"]
    repeat = api.call("submitAttempt", scenarioId=scenario_id, json_body={"verdict": "legitimate"})
    assert repeat.body == first.body
    progress = api.call("getProgress")
    assert progress.body["totalAttempts"] == 1
    assert len(api.bedrock_calls) == 1  # grading never calls the model


def test_attempt_requires_sign_in(api: Api) -> None:
    response = api.call(
        "submitAttempt", user=None, scenarioId="demo-email-01", json_body={"verdict": "phishing"}
    )
    assert response.status == 401


def test_attempt_validates_body_and_id(api: Api) -> None:
    scenario_id = _generate(api)
    assert api.call("submitAttempt", scenarioId=scenario_id, raw_body="{}").status == 400
    assert (
        api.call("submitAttempt", scenarioId="NOPE", json_body={"verdict": "phishing"}).status
        == 400
    )


def test_attempt_on_someone_elses_or_unknown_scenario_is_404(api: Api) -> None:
    scenario_id = _generate(api)
    for user, sid in ((OTHER_USER, scenario_id), (USER, "demo-email-01"), (USER, "missing-123")):
        response = api.call(
            "submitAttempt", user=user, scenarioId=sid, json_body={"verdict": "phishing"}
        )
        assert response.status == 404


# getScenarioAudio


def test_audio_is_synthesized_once_then_served_from_cache(api: Api) -> None:
    scenario_id = _generate(api)
    _expect_polly(api)
    first = api.call("getScenarioAudio", scenarioId=scenario_id)
    second = api.call("getScenarioAudio", scenarioId=scenario_id)
    assert first.status == second.status == 200
    assert first.body["expiresInSeconds"] == URL_TTL
    assert f"audio/{USER}/{scenario_id}.mp3" in first.body["url"]
    api.polly.assert_no_pending_responses()


def test_audio_counts_against_quota_only_when_synthesizing(api: Api) -> None:
    ids = [_generate(api) for _ in range(DAILY_QUOTA - 1)]
    _expect_polly(api)
    assert api.call("getScenarioAudio", scenarioId=ids[0]).status == 200
    assert api.call("getScenarioAudio", scenarioId=ids[0]).status == 200  # cached, free
    response = api.call("getScenarioAudio", scenarioId=ids[1])
    assert response.status == 429


def test_audio_requires_sign_in_and_ownership(api: Api) -> None:
    scenario_id = _generate(api)
    assert api.call("getScenarioAudio", user=None, scenarioId=scenario_id).status == 401
    assert api.call("getScenarioAudio", user=OTHER_USER, scenarioId=scenario_id).status == 404
    assert api.call("getScenarioAudio", scenarioId="missing-123").status == 404


def test_audio_for_non_voice_scenario_is_409(api: Api) -> None:
    scenario_id = _generate(api, EMAIL_OUTPUT, "email")
    assert api.call("getScenarioAudio", scenarioId=scenario_id).status == 409


# getProgress


def test_progress_for_new_learner(api: Api) -> None:
    response = api.call("getProgress")
    assert response.status == 200
    assert response.body["totalAttempts"] == 0
    assert response.body["byType"]["voice"] == {"attempts": 0, "correct": 0, "difficulty": 1}
    assert response.body["recent"] == []


def test_progress_reports_misses_streak_and_recent(api: Api) -> None:
    scenario_id = _generate(api)
    api.call("submitAttempt", scenarioId=scenario_id, json_body={"verdict": "legitimate"})
    body = api.call("getProgress").body
    assert body["currentStreak"] == 0
    assert body["weakestIndicators"][0]["missed"] == 1
    assert body["recent"][0] == {
        "scenarioId": scenario_id,
        "type": "voice",
        "correct": False,
        "attemptedAt": "2026-11-23T22:00:00Z",
    }


def test_progress_requires_sign_in(api: Api) -> None:
    assert api.call("getProgress", user=None).status == 401


# analyzeMessage


def test_analyze_runs_the_tool_loop(api: Api) -> None:
    api.bedrock.add_response("converse", tool_use_response(("t1", "extract_urls", {})))
    api.bedrock.add_response("converse", text_response(ANALYSIS))
    response = api.call(
        "analyzeMessage", json_body={"kind": "sms", "content": "Pay now at https://evil.test"}
    )
    assert response.status == 200
    assert response.body == ANALYSIS


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "sms", "content": ""},
        {"kind": "sms", "content": "x" * 20001},
        {"kind": "fax", "content": "hello"},
        {"content": "hello"},
    ],
    ids=["empty", "too-long", "bad-kind", "missing-kind"],
)
def test_analyze_validates_input_without_echoing_it(api: Api, body: dict[str, Any]) -> None:
    response = api.call("analyzeMessage", json_body=body)
    assert response.status == 400
    assert "xxxxxxxx" not in response.body["detail"]
    assert api.bedrock_calls == []


def test_analyze_requires_sign_in(api: Api) -> None:
    response = api.call("analyzeMessage", user=None, json_body={"kind": "url", "content": "x"})
    assert response.status == 401


def test_analyze_over_quota_is_429(api: Api) -> None:
    for _ in range(DAILY_QUOTA):
        api.bedrock.add_response("converse", text_response(ANALYSIS))
        assert api.call("analyzeMessage", json_body={"kind": "url", "content": "x"}).status == 200
    assert api.call("analyzeMessage", json_body={"kind": "url", "content": "x"}).status == 429


def test_analyze_tool_loop_cap_is_502(api: Api) -> None:
    for i in range(MAX_ANALYZER_TURNS):
        api.bedrock.add_response("converse", tool_use_response((f"t{i}", "extract_urls", {})))
    response = api.call("analyzeMessage", json_body={"kind": "email", "content": "hi"})
    assert response.status == 502


# Errors outside the contract's operations


def test_unknown_route_is_a_404_problem(api: Api) -> None:
    response = invoke(api.app, http_event("GET", "/v1/nothing-here"))
    assert response.status == 404
    assert response.content_type == "application/problem+json"
    validate_problem(response.body)


def test_unexpected_errors_are_a_generic_500_logged_with_trace(
    api: Api, log_records: list[str]
) -> None:
    api.dynamodb.delete_table(TableName="phishai-test")
    response = invoke(api.app, http_event("GET", "/v1/me/progress", user_id=USER))
    assert response.status == 500
    validate_problem(response.body)
    assert response.body["detail"] == "An unexpected error occurred."
    assert "ResourceNotFound" not in str(response.body)
    assert any("unhandled error" in r and "Traceback" in r for r in log_records)
