import contextlib
import json
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError, ReadTimeoutError
from botocore.stub import Stubber

from phishai.adapters.bedrock import (
    UPSTREAM_MODEL_FAILURE,
    BedrockMessageAnalyzer,
    BedrockModel,
    BedrockScenarioGenerator,
)
from phishai.domain.analysis import (
    ANALYSIS_MAX_TOKENS,
    ANALYSIS_SYSTEM_PROMPT,
    MessageKind,
    analysis_schema,
)
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.errors import ContentBlockedError, ModelOutputError, UpstreamUnavailableError
from phishai.domain.generation import (
    GENERATION_MAX_TOKENS,
    GENERATION_SYSTEM_PROMPT,
    GenerationPlan,
    build_generation_prompt,
    generation_schema,
)
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from tests.bedrock_stubs import (
    GUARDRAIL_ID,
    GUARDRAIL_VERSION,
    MODEL_ID,
    bedrock_client,
    converse_response,
    text_response,
)
from tests.conftest import REGION

PLAN = GenerationPlan(
    scenario_type=ScenarioType.EMAIL,
    difficulty=2,
    verdict=Verdict.PHISHING,
    targets=(IndicatorCategory.SUSPICIOUS_LINK, IndicatorCategory.URGENCY_OR_THREAT),
)
GENERATED = {
    "content": {
        "fromName": "Northwind Payroll",
        "fromAddress": "payroll@northwind-hr.test",
        "subject": "Update your direct deposit",
        "body": "Confirm today or your salary will be held.",
    },
    "redFlags": [{"category": "urgency_or_threat", "evidence": "your salary will be held"}],
    "explanation": "Payroll never threatens to hold salary by email.",
}
ANALYSIS = {
    "verdict": "likely_phishing",
    "confidence": "high",
    "summary": "The link text hides a different domain.",
    "indicators": [
        {"category": "suspicious_link", "evidence": "https://evil.test/login", "severity": "high"}
    ],
    "recommendedActions": ["Do not use the link."],
}
PASTED = "SECRET-MARKER-7731 Please sign in at [fernhill.example](https://evil.test/login)"
TOOL_USE = converse_response(
    [{"toolUse": {"toolUseId": "t1", "name": "parse_url", "input": {"url": "x"}}}], "tool_use"
)

Bedrock = tuple[BedrockModel, Stubber, list[dict[str, Any]]]


@pytest.fixture
def bedrock() -> Bedrock:
    client, stubber, calls = bedrock_client()
    model = BedrockModel(client, MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION)
    return model, stubber, calls


def _structured(name: str, schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "textFormat": {
            "type": "json_schema",
            "structure": {"jsonSchema": {"name": name, "schema": json.dumps(schema)}},
        }
    }


def test_generator_sends_the_full_request_and_parses_output(bedrock: Bedrock) -> None:
    model, stubber, calls = bedrock
    stubber.add_response("converse", text_response(GENERATED))
    generated = BedrockScenarioGenerator(model).generate(PLAN)
    assert generated.red_flags[0].evidence == "your salary will be held"
    [request] = calls
    assert request == {
        "modelId": MODEL_ID,
        "system": [{"text": GENERATION_SYSTEM_PROMPT}],
        "messages": [{"role": "user", "content": [{"text": build_generation_prompt(PLAN)}]}],
        "inferenceConfig": {"maxTokens": GENERATION_MAX_TOKENS},
        "guardrailConfig": {
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        },
        "outputConfig": _structured("scenario", generation_schema(ScenarioType.EMAIL)),
    }
    stubber.assert_no_pending_responses()


@pytest.mark.parametrize(
    "code",
    [
        "ThrottlingException",
        "ServiceUnavailableException",
        "InternalServerException",
        "ModelErrorException",
        "ModelNotReadyException",
        "ModelTimeoutException",
    ],
)
def test_transient_bedrock_errors_are_upstream_unavailable(bedrock: Bedrock, code: str) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error("converse", service_error_code=code, http_status_code=429)
    with pytest.raises(UpstreamUnavailableError):
        BedrockScenarioGenerator(model).generate(PLAN)


def test_a_read_timeout_is_upstream_unavailable() -> None:
    client = boto3.client(
        "bedrock-runtime", region_name=REGION, config=Config(retries={"total_max_attempts": 1})
    )

    def time_out(**_: Any) -> None:
        raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com")

    client.meta.events.register("before-send.bedrock-runtime.Converse", time_out)
    model = BedrockModel(client, MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION)
    with pytest.raises(UpstreamUnavailableError):
        BedrockScenarioGenerator(model).generate(PLAN)


@pytest.mark.parametrize("code", ["AccessDeniedException", "ValidationException"])
def test_configuration_errors_propagate_for_a_500(bedrock: Bedrock, code: str) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error("converse", service_error_code=code, http_status_code=403)
    with pytest.raises(ClientError):
        BedrockScenarioGenerator(model).generate(PLAN)


@pytest.mark.parametrize("stop_reason", ["guardrail_intervened", "content_filtered"])
def test_guardrail_intervention_is_content_blocked(bedrock: Bedrock, stop_reason: str) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response("Sorry, the model cannot answer.", stop_reason))
    with pytest.raises(ContentBlockedError):
        BedrockScenarioGenerator(model).generate(PLAN)


@pytest.mark.parametrize(
    "response",
    [
        text_response("{not json"),
        text_response({**GENERATED, "answer": "phishing"}),
        text_response({**GENERATED, "content": {**GENERATED["content"], "kind": "email"}}),  # type: ignore[dict-item]
        text_response({"content": {"fax": "x"}, "redFlags": [], "explanation": "x"}),
        text_response(GENERATED, "max_tokens"),
        text_response(GENERATED, "malformed_model_output"),
        converse_response([]),
        TOOL_USE,
    ],
    ids=[
        "malformed-json",
        "extra-field",
        "content-kind",
        "unknown-content",
        "max-tokens",
        "malformed",
        "no-text",
        "tool-use",
    ],
)
def test_unusable_generation_output_is_a_model_output_error(
    bedrock: Bedrock, response: dict[str, Any]
) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", response)
    with pytest.raises(ModelOutputError):
        BedrockScenarioGenerator(model).generate(PLAN)


def _analyzer(model: BedrockModel) -> BedrockMessageAnalyzer:
    return BedrockMessageAnalyzer(model, nonce_factory=lambda: "n0nce")


def test_analyzer_makes_one_call_with_guarded_content_and_check_results(bedrock: Bedrock) -> None:
    model, stubber, calls = bedrock
    stubber.add_response("converse", text_response(ANALYSIS))
    checks = run_checks(MessageKind.EMAIL, PASTED)
    analysis = _analyzer(model).analyze(MessageKind.EMAIL, PASTED, checks)
    assert analysis.verdict.value == "likely_phishing"
    stubber.assert_no_pending_responses()

    [request] = calls
    assert "toolConfig" not in request
    assert request["system"] == [{"text": ANALYSIS_SYSTEM_PROMPT}]
    assert request["inferenceConfig"] == {"maxTokens": ANALYSIS_MAX_TOKENS}
    assert request["outputConfig"] == _structured("analysis", analysis_schema())
    instructions, guarded, results = request["messages"][0]["content"]
    assert "<untrusted-n0nce>" in instructions["text"]
    assert guarded == {
        "guardContent": {
            "text": {
                "text": f"<untrusted-n0nce>\n{PASTED}\n</untrusted-n0nce>",
                "qualifiers": ["guard_content"],
            }
        }
    }
    reported = json.loads(results["text"].split("\n", 1)[1])
    assert reported["links"][0]["mismatch"] is True
    assert reported["findings"][0]["severity"] == "high"


def test_analyzer_rejects_a_tool_use_stop(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", TOOL_USE)
    with pytest.raises(ModelOutputError, match="stop reason"):
        _analyzer(model).analyze(MessageKind.SMS, PASTED, run_checks(MessageKind.SMS, PASTED))


def test_analyzer_guardrail_intervention_is_content_blocked(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response("blocked", "guardrail_intervened"))
    with pytest.raises(ContentBlockedError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED, run_checks(MessageKind.EMAIL, PASTED))


def test_analyzer_rejects_invalid_output(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response({**ANALYSIS, "verdict": "phishing"}))
    with pytest.raises(ModelOutputError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED, run_checks(MessageKind.EMAIL, PASTED))


def test_pasted_content_is_never_logged(bedrock: Bedrock, log_records: list[str]) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response({**ANALYSIS, "verdict": "nope"}))
    with pytest.raises(ModelOutputError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED, run_checks(MessageKind.EMAIL, PASTED))
    assert log_records  # usage and the validation failure are logged...
    assert not [r for r in log_records if "SECRET-MARKER-7731" in r]  # ...the content is not


# Every failed model call writes one structured "upstream model failure" record. The stack
# counts those records with a log metric filter and alarms on them (infra/monitoring.tf,
# infra/function-contract.json), so a retired, renamed or inaccessible model is noticed
# whether it surfaces as a 502 (transient, unusable output) or a 500 (access, validation).


def _failure_records(records: list[str]) -> list[str]:
    return [r for r in records if r.startswith(f"{UPSTREAM_MODEL_FAILURE} ")]


@pytest.mark.parametrize(
    ("code", "status", "raised"),
    [
        ("ThrottlingException", 429, UpstreamUnavailableError),
        ("ModelTimeoutException", 408, UpstreamUnavailableError),
        ("ResourceNotFoundException", 404, ClientError),  # a model past its end of life
        ("AccessDeniedException", 403, ClientError),  # model access not granted
        ("ValidationException", 400, ClientError),  # an invalid model id
    ],
)
def test_failed_model_calls_are_reported_for_the_alarm(
    bedrock: Bedrock, log_records: list[str], code: str, status: int, raised: type[Exception]
) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error("converse", service_error_code=code, http_status_code=status)
    with pytest.raises(raised):
        BedrockScenarioGenerator(model).generate(PLAN)
    [record] = _failure_records(log_records)
    assert f"'error_code': '{code}'" in record
    assert f"'model_id': '{MODEL_ID}'" in record


def test_a_timed_out_model_call_is_reported_for_the_alarm(log_records: list[str]) -> None:
    client = boto3.client(
        "bedrock-runtime", region_name=REGION, config=Config(retries={"total_max_attempts": 1})
    )

    def time_out(**_: Any) -> None:
        raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com")

    client.meta.events.register("before-send.bedrock-runtime.Converse", time_out)
    model = BedrockModel(client, MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION)
    with pytest.raises(UpstreamUnavailableError):
        BedrockScenarioGenerator(model).generate(PLAN)
    [record] = _failure_records(log_records)
    assert "'error': 'ReadTimeoutError'" in record


def test_unusable_model_output_is_reported_for_the_alarm(
    bedrock: Bedrock, log_records: list[str]
) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response("{not json"))
    with pytest.raises(ModelOutputError):
        BedrockScenarioGenerator(model).generate(PLAN)
    [record] = _failure_records(log_records)
    assert "'error': 'ModelOutputError'" in record


@pytest.mark.parametrize(
    "response",
    [text_response(GENERATED), text_response("Sorry.", "guardrail_intervened")],
    ids=["answered", "guardrail"],
)
def test_answered_or_blocked_calls_are_not_failures(
    bedrock: Bedrock, log_records: list[str], response: dict[str, Any]
) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", response)
    with contextlib.suppress(ContentBlockedError):
        BedrockScenarioGenerator(model).generate(PLAN)
    assert _failure_records(log_records) == []
