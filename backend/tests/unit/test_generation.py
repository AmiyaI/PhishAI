from datetime import UTC, datetime, timedelta, timezone
from random import Random

import pytest

from phishai.domain.generation import (
    EVIDENCE_FIELDS,
    GENERATION_SYSTEM_PROMPT,
    SCENARIO_RETENTION,
    TYPE_INDICATORS,
    GeneratedScenario,
    GenerationRejectedError,
    build_generation_prompt,
    build_scenario,
    correction_prompt,
    generation_schema,
    make_plan,
    plan_generation,
    scenario_expiry,
    target_indicators,
)
from phishai.domain.models import (
    CONTENT_MODELS,
    IndicatorCategory,
    ScenarioType,
    Verdict,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.profile import IndicatorStats, LearnerProfile, TypeProgress
from tests.plans import (
    LEGITIMATE_EMAIL,
    PHISHING_EMAIL,
    PHISHING_VOICE,
    PHISHING_WEB,
    TARGETS,
    generated,
    plan,
    with_flags,
)
from tests.schema_rules import assert_structured_output_schema

ID = "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10"
PHISHING = plan()
LEGITIMATE = plan(verdict=Verdict.LEGITIMATE)
IDEOGRAPHIC_FULL_STOP = chr(0x3002)
FULLWIDTH_FULL_STOP = chr(0xFF0E)
CYRILLIC_ER, CYRILLIC_A = chr(0x0440), chr(0x0430)
LEFT_QUOTE, RIGHT_QUOTE, EN_DASH = chr(0x201C), chr(0x201D), chr(0x2013)


def _fullwidth(text: str) -> str:
    """The same ASCII letters as their fullwidth forms (U+FF01 to U+FF5E)."""
    return "".join(chr(ord(c) + 0xFEE0) for c in text)


def _rejected(output: GeneratedScenario, scenario_plan: object = PHISHING) -> str:
    with pytest.raises(GenerationRejectedError) as raised:
        build_scenario(output, scenario_plan, ID)  # type: ignore[arg-type]
    return raised.value.code


# Planning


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
    scenario_plan = plan_generation(profile, ScenarioType.WEB, Random(1))
    assert scenario_plan.difficulty == 4
    assert scenario_plan.scenario_type is ScenarioType.WEB
    verdicts = {plan_generation(profile, ScenarioType.WEB, Random(s)).verdict for s in range(30)}
    assert verdicts == {Verdict.PHISHING, Verdict.LEGITIMATE}


def test_the_same_seed_gives_the_same_plan() -> None:
    def make(seed: int) -> object:
        return make_plan(ScenarioType.VOICE, 2, Verdict.PHISHING, TARGETS, Random(seed))

    assert make(7) == make(7)
    assert make(7) != make(8)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
@pytest.mark.parametrize("verdict", list(Verdict))
def test_plans_vary_the_company_story_and_identities(
    scenario_type: ScenarioType, verdict: Verdict
) -> None:
    plans = [make_plan(scenario_type, 3, verdict, TARGETS, Random(s)) for s in range(40)]
    assert len({p.organization.id for p in plans}) >= 20
    assert len({p.pretext for p in plans}) >= 4
    assert len({p.identities.caller_id for p in plans}) >= 30
    assert len({p.identities.sender_local_part for p in plans}) >= 8
    assert len({p.identities.agent_name for p in plans}) >= 30
    for p in plans:
        assert p.identities.learner_name != p.identities.agent_name.split()[0]
        assert (p.lookalike is None) is (verdict is Verdict.LEGITIMATE)
        line = int(p.identities.caller_id.rsplit("-", 1)[1])
        assert p.identities.caller_id[6:10] == "555-"
        assert 100 <= line <= 199


def test_plan_pretext_fits_the_company_channel_and_answer() -> None:
    for seed in range(60):
        p = make_plan(ScenarioType.WEB, 3, Verdict.PHISHING, TARGETS, Random(seed))
        [pretext] = [x for x in PRETEXTS if x.story == p.pretext]
        assert p.organization.sector in pretext.sectors
        assert ScenarioType.WEB in pretext.channels
        assert pretext.verdict is Verdict.PHISHING


def test_phishing_pretexts_prefer_the_learners_weak_indicators() -> None:
    targets = (IndicatorCategory.UNEXPECTED_ATTACHMENT,)
    stories = {
        make_plan(ScenarioType.EMAIL, 3, Verdict.PHISHING, targets, Random(s)).pretext
        for s in range(80)
    }
    carrying = {
        p.story for p in PRETEXTS if IndicatorCategory.UNEXPECTED_ATTACHMENT in p.indicators
    }
    assert stories <= carrying


# Prompts and schema


def test_system_prompt_states_the_real_company_and_safety_rules() -> None:
    for phrase in ("real company", "true domains", "lookalike", "555-01", "training", "plain text"):
        assert phrase in GENERATION_SYSTEM_PROMPT
    assert "invented" not in GENERATION_SYSTEM_PROMPT
    assert "192.0.2.0/24" in GENERATION_SYSTEM_PROMPT


def test_phishing_prompt_names_company_true_domains_story_and_lookalike() -> None:
    prompt = build_generation_prompt(PHISHING)
    for phrase in (
        "Channel: email",
        "3 of 5",
        "Company: PayPal. Its true domains: paypal.com.",
        "Story: an alert about a sign in",
        "must be phishing",
        "as a typosquat",
        "Never write paypal.com or paypal under another ending",
        "misses: urgency_or_threat, lookalike_domain",
        "security-team on the attacker's domain",
        "Marcus Chen",
        "Priya",
    ):
        assert phrase in prompt
    assert EVIDENCE_FIELDS[ScenarioType.EMAIL] in prompt


def test_legitimate_prompt_requires_the_true_domains_and_no_red_flags() -> None:
    prompt = build_generation_prompt(plan(ScenarioType.EMAIL, Verdict.LEGITIMATE, "microsoft"))
    assert "microsoft.com, microsoftonline.com, office.com or a subdomain" in prompt
    assert "redFlags must be an empty array" in prompt
    assert "security-team@microsoft.com" in prompt
    assert "attacker" not in prompt


def test_voice_and_web_prompts_carry_their_identities() -> None:
    voice = build_generation_prompt(plan(ScenarioType.VOICE))
    assert "callerId is (312) 555-0142" in voice
    assert "claimedIdentity names PayPal" in voice
    web = build_generation_prompt(plan(ScenarioType.WEB, Verdict.LEGITIMATE))
    assert "brandName is PayPal. The address bar URL is on paypal.com." in web
    assert "one entry of formFields" in web


def test_correction_prompt_quotes_the_rejection() -> None:
    error = GenerationRejectedError("phone_number", "phone numbers must be in the range")
    assert "rejected: phone numbers must be in the range" in correction_prompt(error)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_generation_schema_satisfies_structured_output_rules(scenario_type: ScenarioType) -> None:
    schema = generation_schema(scenario_type)
    assert_structured_output_schema(schema)
    content = schema["properties"]["content"]
    assert "kind" not in content["properties"]
    assert "audioUrl" not in content["properties"]
    aliases = {f.alias for f in CONTENT_MODELS[scenario_type].model_fields.values()}
    assert set(content["properties"]) == aliases - {"audioUrl"}
    evidence = schema["properties"]["redFlags"]["items"]["properties"]["evidence"]
    assert EVIDENCE_FIELDS[scenario_type] in evidence["description"]


# Building: the plan is respected


def test_build_scenario_sets_answer_difficulty_id_and_organization() -> None:
    scenario = build_scenario(generated(PHISHING_EMAIL), PHISHING, ID)
    assert scenario.answer is Verdict.PHISHING
    assert scenario.difficulty == 3
    assert scenario.id == ID
    assert scenario.organization is not None
    assert (scenario.organization.id, scenario.organization.slug) == ("paypal", "paypal")
    assert "organization" not in scenario.view().model_dump()


def test_an_organization_without_an_icon_is_stored_without_a_slug() -> None:
    output = generated(
        LEGITIMATE_EMAIL,
        fromName="Microsoft account team",
        fromAddress="account-security-noreply@accountprotection.microsoft.com",
        body="Your Microsoft account password was changed. Review activity at "
        "https://account.microsoft.com/security.",
    )
    scenario = build_scenario(
        output, plan(verdict=Verdict.LEGITIMATE, organization="microsoft"), ID
    )
    assert scenario.organization is not None
    assert (scenario.organization.id, scenario.organization.slug) == ("microsoft", None)


def test_build_scenario_rejects_content_of_another_type() -> None:
    assert _rejected(generated(PHISHING_EMAIL), plan(ScenarioType.WEB)) == "scenario_invalid"


def test_build_scenario_rejects_red_flags_on_a_legitimate_plan() -> None:
    output = generated(
        PHISHING_EMAIL, fromAddress="service@paypal.com", linkUrl=None, linkText=None
    )
    with pytest.raises(GenerationRejectedError, match="no red flags"):
        build_scenario(output, plan(verdict=Verdict.LEGITIMATE), ID)


def test_build_scenario_rejects_a_phishing_plan_without_red_flags() -> None:
    assert _rejected(with_flags(PHISHING_EMAIL, [])) == "no_red_flags"


@pytest.mark.parametrize(
    ("content", "organization"),
    [
        ({"fromName": "Account Security"}, "paypal"),  # no company at all
        ({"fromName": "Venmo"}, "paypal"),  # the wrong one
        ({"fromName": "Dropbox"}, "box"),  # "Box" inside a word is not Box
    ],
)
def test_the_sender_must_name_the_planned_company(
    content: dict[str, str], organization: str
) -> None:
    assert _rejected(generated(PHISHING_EMAIL, **content), plan(organization=organization)) in {
        "organization_missing"
    }


def test_another_company_named_beside_the_planned_one_is_rejected() -> None:
    output = generated(PHISHING_EMAIL, fromName="PayPal and Venmo Security")
    with pytest.raises(GenerationRejectedError, match="names Venmo"):
        build_scenario(output, PHISHING, ID)


@pytest.mark.parametrize(
    ("scenario_type", "base", "organization", "field", "value"),
    [
        (ScenarioType.EMAIL, PHISHING_EMAIL, "paypal", "fromName", "paypal service"),
        (ScenarioType.EMAIL, PHISHING_EMAIL, "americanexpress", "fromName", "Amex Alerts"),
        (ScenarioType.EMAIL, PHISHING_EMAIL, "atandt", "fromName", "AT&T Billing"),
        (ScenarioType.VOICE, PHISHING_VOICE, "chase", "claimedIdentity", "JPMorgan Chase"),
        (ScenarioType.WEB, PHISHING_WEB, "netflix", "brandName", _fullwidth("Netflix")),
    ],
)
def test_names_and_aliases_match_whole_words_in_any_case(
    scenario_type: ScenarioType,
    base: dict[str, object],
    organization: str,
    field: str,
    value: str,
) -> None:
    output = generated(base, **{field: value})
    assert build_scenario(output, plan(scenario_type, organization=organization), ID)


def test_dropbox_is_not_mistaken_for_box() -> None:
    output = generated(
        LEGITIMATE_EMAIL,
        fromName="Dropbox",
        fromAddress="no-reply@dropbox.com",
        body="Your Dropbox storage summary for this month is ready.",
    )
    assert build_scenario(output, plan(verdict=Verdict.LEGITIMATE, organization="dropbox"), ID)


# Building: the company's true domains


@pytest.mark.parametrize(
    "content",
    [
        {"fromAddress": "service@paypal.com"},
        {"fromAddress": "alerts@mail.paypal.com"},
        {"linkUrl": "https://www.paypal.com/signin"},
        {"body": "Your account will be limited today. Sign in at paypal.com/limits."},
        {"body": "Your account will be limited today. Visit PAYPAL.COM now."},
        {"body": f"Your account will be limited today. Visit paypal{IDEOGRAPHIC_FULL_STOP}com."},
        {"body": f"Your account will be limited today. See {_fullwidth('paypal.com')}"},
        {"linkUrl": f"https://www.paypal{FULLWIDTH_FULL_STOP}com/x"},
    ],
    ids=["sender", "sender-subdomain", "link", "bare", "caps", "ideographic", "fullwidth", "url"],
)
def test_phishing_may_not_use_the_true_domain_anywhere(content: dict[str, str]) -> None:
    assert _rejected(generated(PHISHING_EMAIL, **content)) == "phishing_true_domain"


@pytest.mark.parametrize("host", ["paypal.net", "paypal.co.uk", "www.paypal.de"])
def test_phishing_may_not_use_the_brand_under_another_ending(host: str) -> None:
    output = generated(PHISHING_EMAIL, linkUrl=f"https://{host}/confirm")
    assert _rejected(output) == "phishing_brand_suffix"


@pytest.mark.parametrize(
    "link",
    [
        "https://paypa1-secure.com/confirm",
        "https://paypal-account-verify.com/login",
        "https://paypal.com.account-review.net/login",  # registrable: account-review.net
        "https://secure-check.net/paypal.com/login",  # the brand only in the path
        f"https://{CYRILLIC_ER}{CYRILLIC_A}ypal.com/login",  # Cyrillic lookalike letters
        "https://xn--ypal-43d9g.com/login",  # punycode
        "http://203.0.113.27/login",  # a documentation address
        "http://[2001:db8::7]/login",
    ],
)
def test_phishing_lookalikes_are_accepted(link: str) -> None:
    assert build_scenario(generated(PHISHING_EMAIL, linkUrl=link), PHISHING, ID)


def test_phishing_may_send_from_a_free_mailbox() -> None:
    output = generated(PHISHING_EMAIL, fromAddress="paypal.security.team@gmail.com")
    assert build_scenario(output, PHISHING, ID)


@pytest.mark.parametrize(
    "content",
    [
        {"fromAddress": "service@paypa1.com"},
        {"fromAddress": "service@gmail.com"},
        {"body": "Questions? Visit paypal-help.com or paypal.com."},
        {"body": "Sign in at https://paypal.com.account-review.net/login"},
        {"body": "Sign in at http://203.0.113.27/login"},
    ],
)
def test_legitimate_scenarios_use_only_the_true_domains(content: dict[str, str]) -> None:
    output = generated(LEGITIMATE_EMAIL, **content)
    assert _rejected(output, LEGITIMATE) == "legitimate_foreign_domain"


def test_legitimate_scenarios_may_use_subdomains_and_any_true_domain() -> None:
    output = generated(
        LEGITIMATE_EMAIL,
        fromName="Steam Support",
        fromAddress="noreply@steampowered.com",
        body="Your purchase receipt. Manage it at https://store.steampowered.com/account "
        "or in help.steamcommunity.com. See receipt.pdf and v2.0 notes, e.g. from 9 a.m.",
    )
    assert build_scenario(output, plan(verdict=Verdict.LEGITIMATE, organization="steam"), ID)


# Building: safe content


@pytest.mark.parametrize(
    "link",
    [
        "http://192.168.1.10/login",
        "http://8.8.8.8/x",
        "http://0x7f.1/login",  # a numeric form browsers accept
        "http://[2001:4860::1]/",
    ],
)
def test_ip_addresses_must_be_documentation_addresses(link: str) -> None:
    assert _rejected(generated(PHISHING_EMAIL, linkUrl=link)) == "ip_address"


def test_bare_ip_addresses_must_be_documentation_addresses() -> None:
    body = "Your account will be limited today. Go to 192.0.2.10/login or 1.2.3.4/login"
    assert _rejected(generated(PHISHING_EMAIL, body=body)) == "ip_address"


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ({"linkUrl": "ftp://paypa1-secure.com/confirm"}, "url_scheme"),
        ({"linkUrl": "paypa1-secure.com/confirm"}, "url_scheme"),
        ({"body": "Your account will be limited today. ftp://a.example/"}, "url_scheme"),
        ({"linkUrl": "https://bad^host.com/login"}, "url_unreadable"),
        ({"body": "Your account will be limited today. Call (212) 736-5000."}, "phone_number"),
        ({"body": "Your account will be limited today. Go to paypa1 dot com."}, "spoken_domain"),
    ],
)
def test_unsafe_or_unreadable_content_is_rejected(content: dict[str, str], code: str) -> None:
    assert _rejected(generated(PHISHING_EMAIL, **content)) == code


def test_ordinary_words_and_numbers_are_not_mistaken_for_hosts_or_phones() -> None:
    body = (
        "Your account will be limited today. Meet at 10:30:00, version 2.0.1, ticket 1.2.3, "
        "ratio 3:2, a polka dot dress, file Q3-budget-final.xlsx, the U.S. office."
    )
    assert build_scenario(generated(PHISHING_EMAIL, body=body), PHISHING, ID)


def test_generated_voice_may_not_carry_audio() -> None:
    output = generated(PHISHING_VOICE, audioUrl="https://evil.test/a.mp3")
    assert _rejected(output, plan(ScenarioType.VOICE, organization="chase")) == "voice_audio"


# Building: red flag evidence


def test_evidence_that_is_not_in_the_content_is_rejected_with_the_quote() -> None:
    output = with_flags(
        PHISHING_EMAIL, [{"category": "impersonation", "evidence": "the CEO himself"}]
    )
    with pytest.raises(GenerationRejectedError, match="'the CEO himself' does not appear"):
        build_scenario(output, PHISHING, ID)


def test_web_evidence_that_describes_the_form_is_rejected() -> None:
    flags = [{"category": "credential_request", "evidence": "The form asks for a password"}]
    output = with_flags(PHISHING_WEB, flags)
    assert _rejected(output, plan(ScenarioType.WEB, organization="netflix")) == (
        "evidence_not_quoted"
    )


@pytest.mark.parametrize(
    "evidence",
    [
        f"{LEFT_QUOTE}Your account will be limited today{RIGHT_QUOTE}",
        "your account will be LIMITED today.",
        "Your account\nwill be limited today",
        f"(312) 555{EN_DASH}0142",
        "'paypa1-secure.com'",
    ],
)
def test_evidence_matches_despite_quotes_dashes_case_and_line_breaks(evidence: str) -> None:
    output = with_flags(PHISHING_EMAIL, [{"category": "urgency_or_threat", "evidence": evidence}])
    assert build_scenario(output, PHISHING, ID)


def test_web_evidence_may_quote_any_one_field() -> None:
    flags = [
        {"category": "lookalike_domain", "evidence": "netflix-billing-update.com"},
        {"category": "credential_request", "evidence": "Card number"},
        {"category": "urgency_or_threat", "evidence": "membership is on hold"},
    ]
    assert build_scenario(
        with_flags(PHISHING_WEB, flags), plan(ScenarioType.WEB, organization="netflix"), ID
    )


@pytest.mark.parametrize("evidence", ["...", "  ", "'\""])
def test_evidence_of_only_punctuation_is_rejected(evidence: str) -> None:
    output = with_flags(PHISHING_EMAIL, [{"category": "urgency_or_threat", "evidence": evidence}])
    assert _rejected(output) == "evidence_not_quoted"


# Every organization and channel can produce a valid scenario.


@pytest.mark.parametrize("organization", ORGANIZATIONS, ids=lambda o: o.id)
def test_every_company_has_a_story_for_every_channel_and_answer(organization: object) -> None:
    for scenario_type in ScenarioType:
        for verdict in Verdict:
            assert any(
                organization.sector in p.sectors  # type: ignore[attr-defined]
                and scenario_type in p.channels
                and p.verdict is verdict
                for p in PRETEXTS
            )


def test_scenarios_expire_ninety_days_after_creation() -> None:
    created = datetime(2026, 11, 23, 22, 0, tzinfo=timezone(timedelta(hours=-5)))
    assert scenario_expiry(created) == datetime(2027, 2, 22, 3, 0, tzinfo=UTC)
    assert timedelta(days=90) == SCENARIO_RETENTION
    with pytest.raises(ValueError, match="timezone"):
        scenario_expiry(datetime(2026, 11, 23))  # noqa: DTZ001


def test_generated_output_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError, match="answer"):
        GeneratedScenario.model_validate({**PHISHING_EMAIL, "answer": "legitimate"})


@pytest.mark.parametrize("value", ["", "   "])
def test_an_empty_optional_field_is_read_as_absent(value: str) -> None:
    output = GeneratedScenario.model_validate(
        {**PHISHING_WEB, "content": {**PHISHING_WEB["content"], "notice": value}}
    )
    assert isinstance(output.content, WebContent)
    assert output.content.notice is None


def test_output_that_is_not_an_object_is_still_rejected() -> None:
    for data in ("scenario", {**PHISHING_EMAIL, "content": "an email"}):
        with pytest.raises(ValueError, match="validation error"):
            GeneratedScenario.model_validate(data)


def test_an_empty_required_field_is_still_rejected() -> None:
    with pytest.raises(ValueError, match="subject"):
        GeneratedScenario.model_validate(
            {**PHISHING_EMAIL, "content": {**PHISHING_EMAIL["content"], "subject": ""}}
        )


def test_attacker_domains_are_described_with_drawn_words_and_endings() -> None:
    lookalikes = [
        make_plan(ScenarioType.EMAIL, 3, Verdict.PHISHING, TARGETS, Random(s)).lookalike
        for s in range(60)
    ]
    assert all(text and "{" not in text for text in lookalikes)
    assert len(set(lookalikes)) >= 40  # all but the IP address technique vary
