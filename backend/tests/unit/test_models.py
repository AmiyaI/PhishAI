import pytest
from pydantic import ValidationError

from phishai.domain.models import (
    CONTENT_MODELS,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Scenario,
    ScenarioType,
    ScenarioView,
    Verdict,
    VoiceContent,
    WebContent,
)

EMAIL = EmailContent(
    from_name="Brightbook Security",
    from_address="security@brightb00k.example",
    subject="Account alert",
    body="Verify within 24 hours or your account will be suspended.",
    link_text="Verify",
    link_url="https://brightb00k.example/verify",
)


def _scenario(**overrides: object) -> Scenario:
    fields: dict[str, object] = {
        "id": "demo-email-99",
        "type": ScenarioType.EMAIL,
        "difficulty": 2,
        "content": EMAIL,
        "answer": Verdict.PHISHING,
        "red_flags": (
            RedFlag(category=IndicatorCategory.LOOKALIKE_DOMAIN, evidence="brightb00k.example"),
        ),
        "explanation": "The domain imitates the real one.",
    }
    fields.update(overrides)
    return Scenario.model_validate(fields)


def test_valid_scenario_round_trips_through_camel_case_json() -> None:
    scenario = _scenario()
    dumped = scenario.model_dump(mode="json")
    assert dumped["content"]["fromAddress"] == "security@brightb00k.example"
    assert dumped["redFlags"][0]["category"] == "lookalike_domain"
    assert Scenario.model_validate(dumped) == scenario


def test_view_withholds_the_answer() -> None:
    view = _scenario().view().model_dump(mode="json", exclude_none=True)
    assert set(view) == {"id", "type", "difficulty", "content"}
    assert view["type"] == "email"
    assert "kind" not in view["content"]


def test_content_must_match_type() -> None:
    with pytest.raises(ValidationError, match="not voice content"):
        _scenario(type=ScenarioType.VOICE)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_type_selects_the_content_shape_when_parsing(scenario_type: ScenarioType) -> None:
    content = {
        ScenarioType.EMAIL: EMAIL.model_dump(mode="json", exclude_none=True),
        ScenarioType.VOICE: {
            "callerId": "(202) 555-0100",
            "claimedIdentity": "x",
            "transcript": "y",
        },
        ScenarioType.WEB: {
            "url": "https://a.test",
            "pageTitle": "t",
            "brandName": "b",
            "formFields": [],
            "submitLabel": "s",
        },
    }[scenario_type]
    view = ScenarioView.model_validate(
        {"id": "demo-x-0001", "type": scenario_type, "difficulty": 1, "content": content}
    )
    assert isinstance(view.content, CONTENT_MODELS[scenario_type])


def test_content_with_a_kind_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        EmailContent.model_validate({**EMAIL.model_dump(), "kind": "email"})


def test_phishing_scenario_needs_a_red_flag() -> None:
    with pytest.raises(ValidationError, match="at least one red flag"):
        _scenario(red_flags=())


def test_legitimate_scenario_has_no_red_flags() -> None:
    with pytest.raises(ValidationError, match="no red flags"):
        _scenario(answer=Verdict.LEGITIMATE)


def test_red_flag_evidence_must_quote_the_scenario() -> None:
    bad = RedFlag(category=IndicatorCategory.URGENCY_OR_THREAT, evidence="act now or else")
    with pytest.raises(ValidationError, match="evidence"):
        _scenario(red_flags=(bad,))


def test_evidence_match_ignores_case_and_whitespace() -> None:
    flag = RedFlag(
        category=IndicatorCategory.URGENCY_OR_THREAT,
        evidence="VERIFY   within 24 hours",
    )
    assert _scenario(red_flags=(flag,)).red_flags == (flag,)


@pytest.mark.parametrize("difficulty", [0, 6])
def test_difficulty_is_bounded(difficulty: int) -> None:
    with pytest.raises(ValidationError):
        _scenario(difficulty=difficulty)


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        EmailContent.model_validate({**EMAIL.model_dump(), "html": "<b>x</b>"})


def test_empty_strings_are_rejected() -> None:
    with pytest.raises(ValidationError):
        EmailContent.model_validate({**EMAIL.model_dump(), "subject": ""})


def test_voice_transcript_is_capped_below_polly_limit() -> None:
    with pytest.raises(ValidationError):
        VoiceContent(caller_id="(202) 555-0100", claimed_identity="x", transcript="a" * 2801)


def test_web_content_needs_form_fields_as_strings() -> None:
    web = WebContent(
        url="https://login.tesseracloud.example/",
        page_title="Sign in",
        brand_name="Tessera",
        form_fields=("Email", "Password"),
        submit_label="Sign in",
    )
    assert web.model_dump(mode="json", exclude_none=True)["formFields"] == ["Email", "Password"]
