import pytest
from pydantic import ValidationError

from phishai.domain.analysis import (
    ANALYSIS_SYSTEM_PROMPT,
    MAX_ANALYZER_TURNS,
    Analysis,
    MessageKind,
    analysis_instructions,
    analysis_schema,
)
from tests.schema_rules import assert_structured_output_schema

VALID = {
    "verdict": "likely_phishing",
    "confidence": "high",
    "summary": "The link text and target disagree.",
    "indicators": [
        {"category": "suspicious_link", "evidence": "https://evil.test", "severity": "high"}
    ],
    "recommendedActions": ["Do not click the link.", "Report the message."],
}


def test_analysis_parses_contract_shape() -> None:
    analysis = Analysis.model_validate(VALID)
    assert analysis.model_dump(mode="json") == VALID


@pytest.mark.parametrize(
    "change",
    [
        {"verdict": "phishing"},
        {"confidence": "certain"},
        {"summary": ""},
        {"indicators": [{"category": "malware", "evidence": "x", "severity": "high"}]},
        {"extra": True},
    ],
)
def test_analysis_rejects_invalid_values(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Analysis.model_validate({**VALID, **change})


def test_schema_satisfies_structured_output_rules() -> None:
    schema = analysis_schema()
    assert_structured_output_schema(schema)
    assert schema["properties"]["verdict"]["enum"] == [
        "likely_phishing",
        "suspicious",
        "likely_legitimate",
    ]


def test_system_prompt_treats_content_as_untrusted_and_forbids_visiting() -> None:
    assert "untrusted" in ANALYSIS_SYSTEM_PROMPT
    assert "never visit" in ANALYSIS_SYSTEM_PROMPT


@pytest.mark.parametrize("kind", list(MessageKind))
def test_instructions_name_the_kind_and_the_delimiter(kind: MessageKind) -> None:
    text = analysis_instructions(kind, "abc123")
    assert kind.value in text
    assert "<untrusted-abc123>" in text


def test_turn_cap_is_small() -> None:
    assert 2 <= MAX_ANALYZER_TURNS <= 6
