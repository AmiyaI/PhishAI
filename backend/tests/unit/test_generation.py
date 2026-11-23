import json
from datetime import UTC, datetime, timedelta, timezone
from random import Random

import pytest
from pydantic import ValidationError

from phishai.domain.generation import (
    GENERATION_SYSTEM_PROMPT,
    SCENARIO_RETENTION,
    TYPE_INDICATORS,
    GeneratedScenario,
    GenerationPlan,
    build_generation_prompt,
    build_scenario,
    generation_schema,
    plan_generation,
    scenario_expiry,
    target_indicators,
)
from phishai.domain.models import CONTENT_MODELS, IndicatorCategory, ScenarioType, Verdict
from phishai.domain.profile import IndicatorStats, LearnerProfile, TypeProgress
from tests.schema_rules import assert_structured_output_schema

PHISHING_EMAIL = {
    "content": {
        "fromName": "Northwind Payroll",
        "fromAddress": "payroll@northwind-hr.test",
        "subject": "Update your direct deposit today",
        "body": "Your salary will be held unless you confirm your bank login today. "
        "Call 555-0142 with questions.",
        "linkText": "Confirm now",
        "linkUrl": "https://northwind-hr.test/deposit",
    },
    "redFlags": [
        {"category": "urgency_or_threat", "evidence": "Your salary will be held"},
        {"category": "credential_request", "evidence": "confirm your bank login"},
    ],
    "explanation": "The payroll team never asks for your bank login by email.",
}
PLAN = GenerationPlan(
    scenario_type=ScenarioType.EMAIL,
    difficulty=3,
    verdict=Verdict.PHISHING,
    targets=(IndicatorCategory.URGENCY_OR_THREAT, IndicatorCategory.CREDENTIAL_REQUEST),
)


def _generated(**changes: object) -> GeneratedScenario:
    data = json.loads(json.dumps(PHISHING_EMAIL))
    data.update(changes)
    return GeneratedScenario.model_validate(data)


def _fullwidth(text: str) -> str:
    """The same ASCII letters as their fullwidth forms (U+FF01 to U+FF5E)."""
    return "".join(chr(ord(c) + 0xFEE0) for c in text)


def test_every_type_has_applicable_indicators() -> None:
    assert set(TYPE_INDICATORS) == set(ScenarioType)
    assert IndicatorCategory.UNEXPECTED_ATTACHMENT not in TYPE_INDICATORS[ScenarioType.VOICE]
    assert TYPE_INDICATORS[ScenarioType.EMAIL] == tuple(IndicatorCategory)


def test_targets_prefer_most_missed_then_unexplored_over_mastered() -> None:
    profile = LearnerProfile(
        indicators={
            IndicatorCategory.LOOKALIKE_DOMAIN: IndicatorStats(seen=10, missed=0),
            IndicatorCategory.IMPERSONATION: IndicatorStats(seen=4, missed=3),
        }
    )
    targets = target_indicators(profile, ScenarioType.EMAIL)
    assert targets[0] is IndicatorCategory.IMPERSONATION
    assert targets[1] is IndicatorCategory.SUSPICIOUS_LINK  # unseen, first in taxonomy order
    assert IndicatorCategory.LOOKALIKE_DOMAIN not in targets


def test_targets_only_use_indicators_that_fit_the_channel() -> None:
    profile = LearnerProfile(
        indicators={IndicatorCategory.UNEXPECTED_ATTACHMENT: IndicatorStats(seen=9, missed=9)}
    )
    assert IndicatorCategory.UNEXPECTED_ATTACHMENT not in target_indicators(
        profile, ScenarioType.VOICE
    )


def test_plan_uses_the_type_difficulty_and_random_verdict() -> None:
    by_type = {t: TypeProgress() for t in ScenarioType}
    by_type[ScenarioType.WEB] = TypeProgress(difficulty=4)
    profile = LearnerProfile(by_type=by_type)
    plan = plan_generation(profile, ScenarioType.WEB, Random(1))
    assert plan.difficulty == 4
    assert plan.scenario_type is ScenarioType.WEB
    verdicts = {plan_generation(profile, ScenarioType.WEB, Random(s)).verdict for s in range(30)}
    assert verdicts == {Verdict.PHISHING, Verdict.LEGITIMATE}


def test_system_prompt_requires_invented_brands_reserved_domains_and_training_use() -> None:
    for phrase in ("invented", "example.com", ".test", "555-01", "training"):
        assert phrase in GENERATION_SYSTEM_PROMPT


def test_user_prompt_names_channel_difficulty_verdict_and_targets() -> None:
    prompt = build_generation_prompt(PLAN)
    assert "email" in prompt
    assert "3 of 5" in prompt
    assert "phishing" in prompt
    assert "urgency_or_threat" in prompt
    assert "credential_request" in prompt


def test_legitimate_prompt_asks_for_no_red_flags() -> None:
    prompt = build_generation_prompt(
        GenerationPlan(ScenarioType.VOICE, 1, Verdict.LEGITIMATE, PLAN.targets)
    )
    assert "legitimate" in prompt
    assert "redFlags must be an empty array" in prompt


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_generation_schema_satisfies_structured_output_rules(scenario_type: ScenarioType) -> None:
    schema = generation_schema(scenario_type)
    assert_structured_output_schema(schema)
    content = schema["properties"]["content"]
    assert "kind" not in content["properties"]
    assert "audioUrl" not in content["properties"]
    aliases = {f.alias for f in CONTENT_MODELS[scenario_type].model_fields.values()}
    assert set(content["properties"]) == aliases - {"audioUrl"}


def test_build_scenario_sets_answer_difficulty_and_id() -> None:
    scenario = build_scenario(_generated(), PLAN, "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10")
    assert scenario.answer is Verdict.PHISHING
    assert scenario.difficulty == 3
    assert scenario.id == "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10"


def test_build_scenario_rejects_content_of_another_type() -> None:
    plan = GenerationPlan(ScenarioType.WEB, 3, Verdict.PHISHING, PLAN.targets)
    with pytest.raises(ValueError, match="not web content"):
        build_scenario(_generated(), plan, "id-12345678")


def test_build_scenario_rejects_evidence_not_in_content() -> None:
    flags = [{"category": "impersonation", "evidence": "the CEO himself"}]
    with pytest.raises(ValueError, match="evidence"):
        build_scenario(_generated(redFlags=flags), PLAN, "id-12345678")


def test_build_scenario_rejects_red_flags_on_legitimate_plan() -> None:
    plan = GenerationPlan(ScenarioType.EMAIL, 3, Verdict.LEGITIMATE, PLAN.targets)
    with pytest.raises(ValueError, match="no red flags"):
        build_scenario(_generated(), plan, "id-12345678")


@pytest.mark.parametrize(
    "field_value",
    [
        {"linkUrl": "https://northwind-hr.com/deposit"},
        {"fromAddress": "payroll@realbank.com"},
        {"body": "Your salary will be held unless you confirm your bank login at www.bank.co"},
        {"body": "Your salary will be held unless you confirm your bank login at bank.com/x"},
        {"body": "Your salary will be held unless you confirm your bank login at bank.com."},
        {"linkUrl": "https://192.0.2.10/deposit"},
        {
            "body": "Your salary will be held unless you confirm your bank login at http://[2001:db8::1]/"
        },
    ],
    ids=["link", "address", "www", "bare-path", "bare-dot", "ipv4", "ipv6"],
)
def test_build_scenario_rejects_hosts_that_are_not_reserved_names(
    field_value: dict[str, str],
) -> None:
    content = {**PHISHING_EMAIL["content"], **field_value}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="reserved"):
        build_scenario(_generated(content=content), PLAN, "id-12345678")


@pytest.mark.parametrize(
    "mention",
    [
        "\u0440\u0430ypal.com/login",  # Cyrillic er and a: an IDN lookalike under a real TLD
        "visit \u0440\u0430ypal.com today",
        "\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444",  # IDN name under an IDN TLD
        "xn--e1afmkfd.xn--p1ai",  # the same name in punycode
        "1.2.3.4/login",
        "go to 192.0.2.10.",
        "[2001:db8::1]/login",
        "2001:db8::1",
        "paypal\u3002com/login",  # ideographic full stop, a label separator under IDNA
        "paypal\uff0ecom",  # fullwidth full stop
        "paypal\uff61com",  # halfwidth ideographic full stop
        f"{_fullwidth('paypal')}.{_fullwidth('com')}",
        "https://paypal\u3002com/login",  # a URL whose host does not parse as written
        "help@paypal\u3002com",
        "https://bad^host.test/login",  # a URL that does not parse is not let through
    ],
)
def test_bare_hosts_in_any_script_or_notation_must_be_reserved(mention: str) -> None:
    body = f"Your salary will be held unless you confirm your bank login at {mention}"
    content = {**PHISHING_EMAIL["content"], "body": body}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="reserved"):
        build_scenario(_generated(content=content), PLAN, "id-12345678")


@pytest.mark.parametrize(
    "mention",
    [
        "\u043f\u0440\u0438\u043c\u0435\u0440.test/login",
        "northwind\u3002example",
        f"{_fullwidth('northwind')}.{_fullwidth('example')}",
        "meet at 10:30:00 today",
        "version 2.0.1 notes",
        "ticket 1.2.3",
        "ratio 3:2",
    ],
)
def test_reserved_names_and_non_hosts_in_any_notation_are_accepted(mention: str) -> None:
    body = f"Your salary will be held unless you confirm your bank login at {mention}"
    content = {**PHISHING_EMAIL["content"], "body": body}  # type: ignore[dict-item]
    assert build_scenario(_generated(content=content), PLAN, "id-12345678")


@pytest.mark.parametrize(
    "field_value",
    [
        {"linkUrl": "ftp://northwind-hr.test/deposit"},
        {"linkUrl": "northwind-hr.test/deposit"},
        {"body": "Your salary will be held unless you confirm your bank login at ftp://a.test/"},
    ],
    ids=["ftp-link", "schemeless-link", "ftp-in-body"],
)
def test_build_scenario_rejects_urls_that_are_not_http_or_https(
    field_value: dict[str, str],
) -> None:
    content = {**PHISHING_EMAIL["content"], **field_value}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="http or https"):
        build_scenario(_generated(content=content), PLAN, "id-12345678")


def test_scenarios_expire_ninety_days_after_creation() -> None:
    created = datetime(2026, 11, 23, 22, 0, tzinfo=timezone(timedelta(hours=-5)))
    assert scenario_expiry(created) == datetime(2027, 2, 22, 3, 0, tzinfo=UTC)
    assert timedelta(days=90) == SCENARIO_RETENTION
    with pytest.raises(ValueError, match="timezone"):
        scenario_expiry(datetime(2026, 11, 23))  # noqa: DTZ001


def test_file_names_and_abbreviations_are_not_mistaken_for_domains() -> None:
    body = (
        "Your salary will be held unless you confirm your bank login. "
        "See Q3-budget-final.xlsx and v2.0 notes, e.g. from the U.S. office at 9 a.m. "
        "Ask dave.bunson.support@mailbox.test."
    )
    content = {**PHISHING_EMAIL["content"], "body": body}  # type: ignore[dict-item]
    assert build_scenario(_generated(content=content), PLAN, "id-12345678")


def test_build_scenario_accepts_example_com_family() -> None:
    content = {**PHISHING_EMAIL["content"], "linkUrl": "https://login.example.org/x"}  # type: ignore[dict-item]
    assert build_scenario(_generated(content=content), PLAN, "id-12345678")


def test_build_scenario_rejects_real_looking_phone_numbers() -> None:
    body = "Your salary will be held unless you confirm your bank login. Call (212) 736-5000."
    content = {**PHISHING_EMAIL["content"], "body": body}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="555-01"):
        build_scenario(_generated(content=content), PLAN, "id-12345678")


def test_generated_voice_may_not_carry_audio() -> None:
    plan = GenerationPlan(ScenarioType.VOICE, 2, Verdict.LEGITIMATE, PLAN.targets)
    generated = GeneratedScenario.model_validate(
        {
            "content": {
                "callerId": "(503) 555-0129",
                "claimedIdentity": "Clinic",
                "transcript": "Reminder of your appointment tomorrow.",
                "audioUrl": "https://evil.test/a.mp3",
            },
            "redFlags": [],
            "explanation": "A plain reminder that asks for nothing.",
        }
    )
    with pytest.raises(ValueError, match="audio"):
        build_scenario(generated, plan, "id-12345678")


def test_generated_output_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        GeneratedScenario.model_validate({**PHISHING_EMAIL, "answer": "legitimate"})
