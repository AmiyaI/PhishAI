import json
from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from phishai.adapters.bedrock import BedrockMessageAnalyzer, BedrockModel, BedrockScenarioGenerator
from phishai.domain.analysis import ANALYSIS_SYSTEM_PROMPT, MAX_ANALYZER_TURNS, MessageKind
from phishai.domain.errors import ModelBlockedError, ModelOutputError, ModelUnavailableError
from phishai.domain.generation import (
    GENERATION_SYSTEM_PROMPT,
    GenerationPlan,
    build_generation_prompt,
    generation_schema,
)
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from tests.bedrock_stubs import (
    GUARDRAIL_ID,
    GUARDRAIL_VERSION,
    MAX_TOKENS,
    MODEL_ID,
    bedrock_client,
    converse_response,
    text_response,
    tool_use_response,
)

PLAN = GenerationPlan(
    scenario_type=ScenarioType.EMAIL,
    difficulty=2,
    verdict=Verdict.PHISHING,
    targets=(IndicatorCategory.SUSPICIOUS_LINK, IndicatorCategory.URGENCY_OR_THREAT),
)
GENERATED = {
    "content": {
        "kind": "email",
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


@pytest.fixture
def bedrock() -> tuple[BedrockModel, Stubber, list[dict[str, Any]]]:
    client, stubber, calls = bedrock_client()
    model = BedrockModel(client, MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION, MAX_TOKENS)
    return model, stubber, calls


Bedrock = tuple[BedrockModel, Stubber, list[dict[str, Any]]]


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
        "inferenceConfig": {"maxTokens": MAX_TOKENS},
        "guardrailConfig": {
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        },
        "outputConfig": {
            "textFormat": {
                "type": "json_schema",
                "structure": {
                    "jsonSchema": {
                        "name": "scenario",
                        "schema": json.dumps(generation_schema(ScenarioType.EMAIL)),
                    }
                },
            }
        },
    }
    stubber.assert_no_pending_responses()


@pytest.mark.parametrize(
    "code",
    [
        "ThrottlingException",
        "ServiceUnavailableException",
        "ModelNotReadyException",
        "ModelTimeoutException",
        "InternalServerException",
    ],
)
def test_transient_bedrock_errors_are_model_unavailable(bedrock: Bedrock, code: str) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error("converse", service_error_code=code, http_status_code=429)
    with pytest.raises(ModelUnavailableError):
        BedrockScenarioGenerator(model).generate(PLAN)


def test_configuration_errors_propagate_for_a_500(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error(
        "converse", service_error_code="AccessDeniedException", http_status_code=403
    )
    with pytest.raises(ClientError):
        BedrockScenarioGenerator(model).generate(PLAN)


@pytest.mark.parametrize("stop_reason", ["guardrail_intervened", "content_filtered"])
def test_guardrail_intervention_is_blocked(bedrock: Bedrock, stop_reason: str) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response("Sorry, the model cannot answer.", stop_reason))
    with pytest.raises(ModelBlockedError):
        BedrockScenarioGenerator(model).generate(PLAN)


@pytest.mark.parametrize(
    "response",
    [
        text_response("{not json"),
        text_response({**GENERATED, "answer": "phishing"}),
        text_response({"content": {"kind": "fax"}, "redFlags": [], "explanation": "x"}),
        text_response(GENERATED, "max_tokens"),
        text_response(GENERATED, "malformed_model_output"),
        converse_response([]),
        tool_use_response(("t1", "parse_url", {"url": "https://a.test"})),
    ],
    ids=[
        "malformed-json",
        "extra-field",
        "bad-kind",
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


def test_analyzer_runs_tools_then_returns_the_analysis(bedrock: Bedrock) -> None:
    model, stubber, calls = bedrock
    stubber.add_response(
        "converse",
        tool_use_response(
            ("t1", "compare_link_text", {}),
            ("t2", "parse_url", {"url": "https://evil.test/login"}),
        ),
    )
    stubber.add_response("converse", text_response(ANALYSIS))
    analysis = _analyzer(model).analyze(MessageKind.EMAIL, PASTED)
    assert analysis.verdict.value == "likely_phishing"
    stubber.assert_no_pending_responses()

    first, second = calls
    assert first["system"] == [{"text": ANALYSIS_SYSTEM_PROMPT}]
    assert {t["toolSpec"]["name"] for t in first["toolConfig"]["tools"]} == {
        "extract_urls",
        "parse_url",
        "compare_link_text",
        "parse_email_headers",
    }
    instructions, guarded = first["messages"][0]["content"]
    assert "<untrusted-n0nce>" in instructions["text"]
    assert guarded == {
        "guardContent": {
            "text": {
                "text": f"<untrusted-n0nce>\n{PASTED}\n</untrusted-n0nce>",
                "qualifiers": ["guard_content"],
            }
        }
    }
    assert first["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["name"] == "analysis"
    assistant, results = second["messages"][1:]
    assert assistant["role"] == "assistant"
    assert results["role"] == "user"
    link_result, url_result = (b["toolResult"] for b in results["content"])
    assert link_result["toolUseId"] == "t1"
    assert link_result["status"] == "success"
    assert link_result["content"][0]["json"]["links"][0]["mismatch"] is True
    assert url_result["content"][0]["json"]["registrableDomain"] == "evil.test"


def test_analyzer_reports_bad_tool_calls_back_to_the_model(bedrock: Bedrock) -> None:
    model, stubber, calls = bedrock
    stubber.add_response(
        "converse",
        tool_use_response(
            ("t1", "fetch_url", {"url": "https://evil.test"}), ("t2", "parse_url", ["x"])
        ),
    )
    stubber.add_response("converse", text_response(ANALYSIS))
    _analyzer(model).analyze(MessageKind.URL, "https://evil.test")
    results = calls[1]["messages"][2]["content"]
    assert [r["toolResult"]["status"] for r in results] == ["error", "error"]
    assert results[0]["toolResult"]["content"] == [{"text": "unknown tool"}]


def test_analyzer_stops_at_the_turn_cap(bedrock: Bedrock) -> None:
    model, stubber, calls = bedrock
    for i in range(MAX_ANALYZER_TURNS):
        stubber.add_response("converse", tool_use_response((f"t{i}", "extract_urls", {})))
    with pytest.raises(ModelOutputError, match="turn"):
        _analyzer(model).analyze(MessageKind.SMS, PASTED)
    assert len(calls) == MAX_ANALYZER_TURNS
    stubber.assert_no_pending_responses()


def test_tool_use_without_tool_calls_is_rejected(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", converse_response([{"text": "thinking"}], "tool_use"))
    with pytest.raises(ModelOutputError):
        _analyzer(model).analyze(MessageKind.SMS, PASTED)


def test_analyzer_guardrail_intervention_is_blocked(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response("blocked", "guardrail_intervened"))
    with pytest.raises(ModelBlockedError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED)


def test_analyzer_rejects_invalid_final_output(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", text_response({**ANALYSIS, "verdict": "phishing"}))
    with pytest.raises(ModelOutputError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED)


def test_analyzer_throttling_is_model_unavailable(bedrock: Bedrock) -> None:
    model, stubber, _ = bedrock
    stubber.add_client_error(
        "converse", service_error_code="ThrottlingException", http_status_code=429
    )
    with pytest.raises(ModelUnavailableError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED)


def test_pasted_content_is_never_logged(bedrock: Bedrock, log_records: list[str]) -> None:
    model, stubber, _ = bedrock
    stubber.add_response("converse", tool_use_response(("t1", "extract_urls", {})))
    stubber.add_response("converse", text_response({**ANALYSIS, "verdict": "nope"}))
    with pytest.raises(ModelOutputError):
        _analyzer(model).analyze(MessageKind.EMAIL, PASTED)
    assert log_records  # usage and the validation failure are logged...
    assert not [r for r in log_records if "SECRET-MARKER-7731" in r]  # ...the content is not
