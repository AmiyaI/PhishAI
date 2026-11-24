import pytest
from pydantic import ValidationError

from phishai.domain.models import (
    CONTENT_MODELS,
    REQUEST_CATEGORIES,
    EmailContent,
    IndicatorCategory,
    OrganizationView,
    RedFlag,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    ScenarioView,
    Verdict,
    VoiceContent,
    WebContent,
    evidence_in_content,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID

EMAIL = EmailContent(
    from_name="Brightbook Security",
    from_address="security@brightb00k.example",
    subject="Account alert",
    body="Verify within 24 hours or your account will be suspended.",
    link_text="Verify",
    link_url="https://brightb00k.example/verify",
)


PAYPAL = ScenarioOrganization(id="paypal", slug="paypal")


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
        "organization": PAYPAL,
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
    assert set(view) == {"id", "type", "difficulty", "organization", "content"}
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
        {
            "id": "demo-x-0001",
            "type": scenario_type,
            "difficulty": 1,
            "organization": OrganizationView.of(ORGANIZATIONS_BY_ID["paypal"]),
            "content": content,
        }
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


CURLY = "\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}"


def test_red_flag_evidence_must_quote_the_scenario() -> None:
    bad = RedFlag(category=IndicatorCategory.URGENCY_OR_THREAT, evidence="act now or else")
    with pytest.raises(ValidationError, match="evidence"):
        _scenario(red_flags=(bad,))


def test_evidence_match_ignores_case_and_whitespace() -> None:
    flag = RedFlag(
        category=IndicatorCategory.URGENCY_OR_THREAT,
        evidence="VERIFY   within 24 hours",
    )
    # Accepted, and kept as the scenario's own words so the site can highlight them.
    [kept] = _scenario(red_flags=(flag,)).red_flags
    assert kept == flag.model_copy(update={"evidence": "Verify within 24 hours"})


@pytest.mark.parametrize(
    ("body", "evidence", "excerpt"),
    [
        ("Verify now!", '"Verify now."', "Verify now"),
        (f"Don{CURLY[1]}t wait", "don't WAIT", f"Don{CURLY[1]}t wait"),
        ("Act\n  within 24\u00a0hours.", "act within 24 hours", "Act\n  within 24\u00a0hours"),
        ("Call 555\N{NON-BREAKING HYPHEN}0142", "555-0142", "555\N{NON-BREAKING HYPHEN}0142"),
        (
            "\N{FULLWIDTH LATIN CAPITAL LETTER V}erify now",
            "verify",
            "\N{FULLWIDTH LATIN CAPITAL LETTER V}erify",
        ),
        ("Stra\u00dfe 5", "STRASSE", "Stra\u00dfe"),
        ("Cafe\u0301 today", "caf\u00e9", "Cafe\u0301"),
    ],
)
def test_stored_evidence_is_the_exact_excerpt_of_one_field(
    body: str, evidence: str, excerpt: str
) -> None:
    content = EMAIL.model_copy(update={"body": body})
    flag = RedFlag(category=IndicatorCategory.URGENCY_OR_THREAT, evidence=evidence)
    [stored] = _scenario(content=content, red_flags=(flag,)).red_flags
    assert stored.evidence == excerpt
    assert excerpt in body


def test_evidence_spanning_two_fields_is_not_an_excerpt() -> None:
    # The subject ends "Account alert", the body starts "Verify within": no single field.
    bad = RedFlag(category=IndicatorCategory.URGENCY_OR_THREAT, evidence="alert Verify")
    with pytest.raises(ValidationError, match="evidence"):
        _scenario(red_flags=(bad,))


def test_a_stored_scenario_reads_back_with_exact_evidence() -> None:
    flag = RedFlag(category=IndicatorCategory.URGENCY_OR_THREAT, evidence="your ACCOUNT")
    stored = _scenario(red_flags=(flag,)).model_dump(mode="json")
    stored["redFlags"][0]["evidence"] = "your ACCOUNT"  # as an older version stored it
    [read] = Scenario.model_validate(stored).red_flags
    assert read.evidence == "your account"


@pytest.mark.parametrize(
    ("content_text", "evidence"),
    [
        ("Don't wait", f"Don{CURLY[1]}t wait"),  # curly apostrophe in the evidence
        (f"Don{CURLY[1]}t wait", "Don't wait"),  # ...or in the content
        ("Open 9\N{EN DASH}5 today", "Open 9-5"),
        ("Call 555\N{NON-BREAKING HYPHEN}0142", "555-0142"),
        ("Verify\N{NO-BREAK SPACE}now", "Verify now"),
        ("Pay\N{ZERO WIDTH SPACE}ment due", "Payment due"),
        ("\N{FULLWIDTH LATIN CAPITAL LETTER V}erify now", "Verify now"),
        ("Verify now!", '"Verify now."'),
    ],
)
def test_evidence_match_ignores_typography(content_text: str, evidence: str) -> None:
    content = EMAIL.model_copy(update={"body": content_text})
    assert evidence_in_content(evidence, content)


@pytest.mark.parametrize("evidence", ["Verify now please", "", "...", "Verify nov"])
def test_evidence_match_still_needs_the_words(evidence: str) -> None:
    assert not evidence_in_content(evidence, EMAIL.model_copy(update={"body": "Verify now!"}))


def test_the_organization_is_stored_as_a_reference() -> None:
    scenario = _scenario()
    dumped = scenario.model_dump(mode="json")
    assert dumped["organization"] == {"id": "paypal", "slug": "paypal"}
    assert Scenario.model_validate(dumped) == scenario
    assert _scenario(organization=None).organization is None  # stored before organizations


def test_the_view_shows_the_company_from_organizations_not_from_storage() -> None:
    # A slug stored by an older release does not reach the response: the id is resolved.
    stale = _scenario(organization=ScenarioOrganization(id="paypal", slug="oldpaypal"))
    assert stale.view().model_dump(mode="json", exclude_none=True)["organization"] == {
        "id": "paypal",
        "name": "PayPal",
        "logo": "paypal",
        "color": "#002991",
    }


def test_a_company_without_an_icon_keeps_a_null_logo_in_the_response() -> None:
    view = _scenario(organization=ScenarioOrganization(id="amazon")).view()
    dumped = view.model_dump(mode="json", exclude_none=True)
    assert dumped["organization"] == {
        "id": "amazon",
        "name": "Amazon",
        "logo": None,
        "color": "#FF9900",
    }


@pytest.mark.parametrize(
    ("organization", "reason"),
    [(None, "has no organization"), (ScenarioOrganization(id="nosuchco"), "unknown organization")],
)
def test_a_scenario_without_a_known_company_is_never_shown(
    organization: ScenarioOrganization | None, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        _scenario(organization=organization).view()


def test_the_organization_view_rejects_a_colour_outside_the_contract() -> None:
    with pytest.raises(ValidationError):
        OrganizationView(id="x", name="X", logo=None, color="002991")


def test_a_scenario_organization_takes_its_facts_from_organizations() -> None:
    assert ScenarioOrganization.of(ORGANIZATIONS_BY_ID["paypal"]) == ScenarioOrganization(
        id="paypal", slug="paypal"
    )
    assert ScenarioOrganization.of(ORGANIZATIONS_BY_ID["amazon"]).slug is None  # no icon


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


def test_request_categories_are_the_asks() -> None:
    i = IndicatorCategory
    assert {i.CODE_REQUEST, i.MONEY_TRANSFER_REQUEST, i.CALLBACK_REQUEST} <= REQUEST_CATEGORIES
    assert i.CREDENTIAL_REQUEST in REQUEST_CATEGORIES
    assert all(c.value.endswith("_request") for c in REQUEST_CATEGORIES - {i.UNEXPECTED_ATTACHMENT})
    assert not REQUEST_CATEGORIES & {i.LOOKALIKE_DOMAIN, i.POOR_GRAMMAR_OR_FORMATTING}
