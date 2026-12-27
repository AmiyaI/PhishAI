"""The backend and api/openapi.yaml agree: routes, status codes, enums, limits and payloads."""

import json
import re
from datetime import UTC, date, datetime
from typing import Any

import pytest
from jsonschema import ValidationError
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.api.problems import PROBLEM_TYPE_PREFIX, STATUS, ProblemCode
from phishai.api.requests import (
    ANALYSIS_CONTENT_PATTERN,
    LINK_TOKEN_PATTERN,
    MAX_ANALYSIS_CHARS,
    MAX_INVITATION_DAYS,
    MAX_INVITATION_USES,
    MAX_TEAM_ROUNDS,
    MAX_TIME_ZONE_CHARS,
    ROUND_ID_PATTERN,
    SCENARIO_ID,
    TIME_ZONE_PATTERN,
)
from phishai.domain.analysis import AnalysisVerdict, Level, MessageKind
from phishai.domain.demo import load_demo_pool
from phishai.domain.generation import plan_generation
from phishai.domain.grading import grade
from phishai.domain.models import (
    CONTENT_MODELS,
    MAX_TRANSCRIPT_CHARS,
    IndicatorCategory,
    Scenario,
    ScenarioType,
    Verdict,
)
from phishai.domain.pretext_model import ASK_CATEGORY
from phishai.domain.profile import MAX_RECENT, LearnerProfile
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import modules as md
from phishai.domain.progression.achievements import ACHIEVEMENTS, AchievementId
from phishai.domain.progression.items import Revisit
from phishai.domain.progression.learner import RECENT_CALLS, REVIEW_PAGE, RoundKind
from phishai.domain.progression.levels import MAX_LEVEL
from phishai.domain.progression.records import AnswerPhase, ModuleEventKind
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, Bias, RoundStatus
from phishai.domain.progression.streak import MILESTONES, StreakChange, StreakStatus
from phishai.domain.progression.views import GradedView, PracticeStatus, PracticeView
from phishai.domain.quota import QuotaKind, QuotaScope
from phishai.domain.teams.accuracy import MONTHS_SHOWN
from phishai.domain.teams.model import (
    TeamActivityKind,
    TeamDisclosureVersion,
    TeamRepeat,
    TeamRole,
)
from phishai.domain.teams.names import MAX_NAME_CHARS
from phishai.domain.teams.schedule import TrainingStatus
from phishai.domain.teams.views import (
    TeamMemberRecordView,
    TeamReportView,
    TeamTrainingPeriodView,
    TeamTrainingRecordView,
)
from phishai.domain.waitlist import (
    MAX_EMAIL_CHARS,
    MAX_HONEYPOT_CHARS,
    MIN_EMAIL_CHARS,
    ConsentVersion,
    WaitlistSource,
)
from phishai.team_service import ACTIVITY_PAGE
from tests.api.harness import NOW, USER, AlwaysPhishing, build_api, http_event, invoke
from tests.bedrock_stubs import text_response
from tests.contract.openapi import (
    CONTRACT_VERSION,
    SPEC_PATH,
    documented_statuses,
    has_default_response,
    operations,
    spec,
    validate_response,
    validate_schema,
)

SCHEMAS = spec()["components"]["schemas"]

# Statuses the Lambda itself returns, per operation. Every pair is exercised in tests/api
# (enforced by the last test in tests/api/test_routes.py). Unexpected failures are a 500
# under each operation's `default` response.
LAMBDA_STATUSES = {
    "listDemoScenarios": {200, 400},
    "submitDemoAttempt": {200, 400, 404},
    "generateScenario": {201, 400, 401, 422, 429, 502, 503},
    "submitAttempt": {200, 400, 401, 404, 503},
    "createScenarioAudio": {200, 401, 404, 409, 429, 502, 503},
    "getProgress": {200, 401},
    "analyzeMessage": {200, 400, 401, 422, 429, 502, 503},
    "startRound": {200, 201, 400, 401, 409, 503},
    "getCurrentRound": {200, 401, 404},
    "answerRoundItem": {200, 400, 401, 404, 409, 503},
    "answerRoundItemCorrection": {200, 400, 401, 404, 409, 503},
    "completeRound": {200, 400, 401, 404, 409, 503},
    "addPracticePoolItem": {201, 401, 409, 422, 429, 502, 503},
    "createPoolItemAudio": {200, 400, 401, 404, 409, 429, 502, 503},
    "getProgression": {200, 401},
    "listReviewItems": {200, 401},
    "answerReviewItem": {200, 400, 401, 404, 409, 503},
    "getFixIts": {200, 401},
    "acknowledgeFixIt": {200, 400, 401, 404, 503},
    "getLearnerRecords": {200, 400, 401},
    "joinWaitlist": {202, 400, 409, 429, 503},
    "getTeam": {200, 401},
    "createTeam": {201, 400, 401, 409, 503},
    "previewTeamInvitation": {200, 400, 401, 404},
    "joinTeam": {200, 400, 401, 404, 409, 503},
    "leaveTeam": {200, 401, 404, 409, 503},
    "setTeamDisplayName": {200, 400, 401, 404, 409, 503},
    "renameTeam": {200, 400, 401, 404, 503},
    "getTeamReport": {200, 401, 404, 503},
    "listTeamInvitations": {200, 401, 404},
    "createTeamInvitation": {201, 400, 401, 404, 409, 503},
    "revokeTeamInvitation": {200, 400, 401, 404, 503},
    "createTeamAssignment": {201, 400, 401, 404, 409, 503},
    "endTeamAssignment": {200, 400, 401, 404, 503},
    "removeTeamMember": {200, 400, 401, 404, 503},
    "setTeamMemberRole": {200, 400, 401, 404, 503},
    "transferTeam": {200, 400, 401, 404, 409, 503},
    "deleteTeam": {200, 400, 401, 404, 503},
    "getTeamActivity": {200, 400, 401, 404},
}
# The operations of team mode (docs/architecture.md, Team mode), which exist only in an
# environment where it is on: exactly those the contract marks, and exactly those under
# /v1/team, so Terraform's filter (infra/main.tf) and create_app agree on them.
TEAM_OPERATIONS = {
    operation["operationId"]
    for item in spec()["paths"].values()
    for operation in item.values()
    if operation.get("x-feature") == "team"
}
# The operations that write to the table, and the team report, which must be of one moment.
# Contention that outlasts the retries is a 503 service_unavailable with Retry-After on
# each of them.
CONTENDED_OPERATIONS = {
    "generateScenario",
    "submitAttempt",
    "createScenarioAudio",
    "analyzeMessage",
    "startRound",
    "answerRoundItem",
    "answerRoundItemCorrection",
    "completeRound",
    "addPracticePoolItem",
    "createPoolItemAudio",
    "answerReviewItem",
    "acknowledgeFixIt",
    "joinWaitlist",
    "createTeam",
    "joinTeam",
    "leaveTeam",
    "setTeamDisplayName",
    "renameTeam",
    "createTeamInvitation",
    "revokeTeamInvitation",
    "createTeamAssignment",
    "endTeamAssignment",
    "removeTeamMember",
    "setTeamMemberRole",
    "transferTeam",
    "deleteTeam",
    "getTeamReport",
}
# Answered by API Gateway before the Lambda runs: stage throttling on every route, and
# the JWT authorizer on every route except the public demo and the waitlist.
PUBLIC = {"listDemoScenarios", "submitDemoAttempt", "joinWaitlist"}
GATEWAY_STATUSES = {op: {429} if op in PUBLIC else {401, 429} for op in LAMBDA_STATUSES}


def test_contract_version_is_the_one_this_backend_implements() -> None:
    assert spec()["info"]["version"] == CONTRACT_VERSION


def test_each_contract_version_is_one_changelog_section_newest_first() -> None:
    """Two pull requests once both took 1.7.0 (PR #23 and the waitlist): a merge that
    keeps both entries under one heading fails here, and so does a version bump without
    its section (api/CHANGELOG.md)."""
    changelog = (SPEC_PATH.parent / "CHANGELOG.md").read_text()
    headings = re.findall(r"^## (\d+)\.(\d+)\.(\d+)$", changelog, re.MULTILINE)
    versions = [tuple(int(part) for part in heading) for heading in headings]
    assert versions, "no version sections"
    assert ".".join(map(str, versions[0])) == spec()["info"]["version"]
    assert versions == sorted(set(versions), reverse=True), "duplicate or out of order"


def test_every_documented_status_is_produced_by_the_lambda_or_the_gateway() -> None:
    assert set(operations()) == set(LAMBDA_STATUSES)
    for operation_id in operations():
        produced = LAMBDA_STATUSES[operation_id] | GATEWAY_STATUSES[operation_id]
        assert produced == documented_statuses(operation_id), operation_id
        assert has_default_response(operation_id), operation_id


@pytest.mark.parametrize("operation_id", sorted(LAMBDA_STATUSES))
def test_every_operation_has_a_route(dynamodb: DynamoDBClient, operation_id: str) -> None:
    api = build_api(dynamodb, team_mode=True)
    response = invoke(api.app, _probe(operation_id))
    assert response.body.get("detail") != "No such route."


def _probe(operation_id: str, user_id: str | None = None) -> dict[str, Any]:
    method, template = operations()[operation_id]
    path = re.sub(r"\{[A-Za-z]+\}", "contract-probe", template)
    return http_event(method, path, body="{}", user_id=user_id)


def test_the_team_operations_are_the_marked_ones_under_their_own_path() -> None:
    under = {op for op, (_, path) in operations().items() if path.split("/")[2] == "team"}
    assert under == TEAM_OPERATIONS
    assert len(TEAM_OPERATIONS) == 18


@pytest.mark.parametrize("operation_id", sorted(TEAM_OPERATIONS))
@pytest.mark.parametrize("user_id", [None, USER])
def test_with_team_mode_off_a_team_operation_is_any_unknown_path(
    dynamodb: DynamoDBClient, operation_id: str, user_id: str | None
) -> None:
    api = build_api(dynamodb)
    unknown = invoke(api.app, http_event("GET", "/v1/no-such-thing", user_id=user_id))
    assert invoke(api.app, _probe(operation_id, user_id)) == unknown
    assert unknown.status == 404


@pytest.mark.parametrize(
    ("schema", "values"),
    [
        ("ScenarioType", [t.value for t in ScenarioType]),
        ("Verdict", [v.value for v in Verdict]),
        ("IndicatorCategory", [c.value for c in IndicatorCategory]),
        ("RoundStatus", [s.value for s in RoundStatus]),
        ("AchievementId", [a.id.value for a in ACHIEVEMENTS]),
        ("WaitlistSource", [s.value for s in WaitlistSource]),
        ("WaitlistConsentVersion", [v.value for v in ConsentVersion]),
        ("TeamRole", [r.value for r in TeamRole]),
        ("TeamRepeat", [r.value for r in TeamRepeat]),
        ("TeamTrainingStatus", [s.value for s in TrainingStatus]),
        ("TeamDisclosureVersion", [v.value for v in TeamDisclosureVersion]),
    ],
)
def test_domain_enums_match_the_contract(schema: str, values: list[str]) -> None:
    assert SCHEMAS[schema]["enum"] == values


OPEN_ENUMS = {
    "IndicatorCategory": IndicatorCategory,
    # 1.7.0: what the scoring's next releases add values to (docs/progression.md).
    "RoundKind": RoundKind,
    "ModuleStatus": md.ModuleStatus,
    "CapReason": md.CapReason,
    "FixItCause": fx.FixItCause,
    "FixItState": fx.FixItState,
    "AnswerPhase": AnswerPhase,
    "ModuleEventKind": ModuleEventKind,
    # 1.8.0: problem codes and quota kinds, so a new operation can add its own.
    "ProblemCode": ProblemCode,
    "QuotaKind": QuotaKind,
    # 1.12.0: whose limit, and what a team's log records.
    "QuotaScope": QuotaScope,
    "TeamActivityKind": TeamActivityKind,
}


def test_the_open_enums_are_exactly_the_ones_meant_to_grow() -> None:
    # A client accepts an unknown value of an open enum by its pattern, so every known
    # value must match it too; every other enum stays closed (docs/architecture.md).
    # Exactly these: a new open enum is a reviewed change to this list.
    open_enums = {name for name, schema in SCHEMAS.items() if schema.get("x-open-enum")}
    assert open_enums == set(OPEN_ENUMS)
    for name, values in OPEN_ENUMS.items():
        schema = SCHEMAS[name]
        assert schema["x-open-enum"] is True
        assert schema["enum"] == [v.value for v in values], name
        assert all(re.fullmatch(schema["pattern"], v.value) for v in values), name


def test_problem_codes_match_the_contract() -> None:
    assert SCHEMAS["Problem"]["properties"]["code"] == {"$ref": "#/components/schemas/ProblemCode"}
    assert SCHEMAS["ProblemCode"]["enum"] == [c.value for c in ProblemCode]
    assert set(STATUS) == set(ProblemCode)
    assert SCHEMAS["Problem"]["required"] == ["type", "title", "status", "code"]
    assert PROBLEM_TYPE_PREFIX == "urn:phishai:problem:"


def test_quota_member_enums_match_the_domain() -> None:
    quota = SCHEMAS["Problem"]["properties"]["quota"]
    assert quota["required"] == ["kind", "scope"]
    assert quota["properties"]["kind"] == {"$ref": "#/components/schemas/QuotaKind"}
    assert SCHEMAS["QuotaKind"]["enum"] == [k.value for k in QuotaKind]
    assert quota["properties"]["scope"] == {"$ref": "#/components/schemas/QuotaScope"}


def test_scenario_is_discriminated_on_type_with_one_shape_per_type() -> None:
    mapping = SCHEMAS["Scenario"]["discriminator"]["mapping"]
    assert set(mapping) == {t.value for t in ScenarioType}
    for scenario_type, model in CONTENT_MODELS.items():
        variant = mapping[scenario_type.value].rsplit("/", 1)[1]
        assert SCHEMAS[variant]["properties"]["type"] == {"const": scenario_type.value}
        content = SCHEMAS[variant]["properties"]["content"]["$ref"].rsplit("/", 1)[1]
        aliases = {f.alias for f in model.model_fields.values()}
        assert aliases == set(SCHEMAS[content]["properties"]), content
        assert "kind" not in SCHEMAS[content]["properties"]


def test_analysis_enums_and_request_limits_match_the_contract() -> None:
    analysis = SCHEMAS["Analysis"]["properties"]
    assert analysis["verdict"]["enum"] == [v.value for v in AnalysisVerdict]
    assert analysis["confidence"]["enum"] == [lvl.value for lvl in Level]
    request = spec()["paths"]["/v1/analyses"]["post"]["requestBody"]["content"]
    properties = request["application/json"]["schema"]["properties"]
    assert properties["kind"]["enum"] == [k.value for k in MessageKind]
    assert properties["content"]["maxLength"] == MAX_ANALYSIS_CHARS
    assert properties["content"]["minLength"] == 1


def test_backend_requires_a_non_whitespace_character_in_analyzer_content() -> None:
    assert re.search(ANALYSIS_CONTENT_PATTERN, "  x ")
    assert not re.search(ANALYSIS_CONTENT_PATTERN, " \t\n")


def test_contract_content_pattern_means_a_non_whitespace_character() -> None:
    request = spec()["paths"]["/v1/analyses"]["post"]["requestBody"]["content"]
    pattern = request["application/json"]["schema"]["properties"]["content"]["pattern"]
    assert pattern == ANALYSIS_CONTENT_PATTERN


def test_contended_operations_document_service_unavailable_with_retry_after() -> None:
    assert {op for op, statuses in LAMBDA_STATUSES.items() if 503 in statuses} == (
        CONTENDED_OPERATIONS
    )
    for operation_id in CONTENDED_OPERATIONS:
        method, path = operations()[operation_id]
        response = spec()["paths"][path][method.lower()]["responses"]["503"]
        assert response == {"$ref": "#/components/responses/ServiceUnavailable"}
    unavailable = spec()["components"]["responses"]["ServiceUnavailable"]
    assert unavailable["headers"]["Retry-After"]["schema"] == {"type": "integer", "minimum": 1}
    assert STATUS[ProblemCode.SERVICE_UNAVAILABLE] == 503


def test_waitlist_request_limits_match_the_contract() -> None:
    request = SCHEMAS["WaitlistRequest"]
    assert request["required"] == ["email", "consentVersion"]
    assert request["additionalProperties"] is False
    email = request["properties"]["email"]
    assert (email["minLength"], email["maxLength"]) == (MIN_EMAIL_CHARS, MAX_EMAIL_CHARS)
    assert request["properties"]["website"]["maxLength"] == MAX_HONEYPOT_CHARS
    assert SCHEMAS["WaitlistReceipt"]["properties"]["status"]["enum"] == ["received"]
    method, path = operations()["joinWaitlist"]
    operation = spec()["paths"][path][method.lower()]
    assert operation["security"] == []
    assert STATUS[ProblemCode.SIGNUP_OPEN] == STATUS[ProblemCode.WAITLIST_FULL] == 409


def test_limits_match_the_contract() -> None:
    assert SCHEMAS["ScenarioId"]["pattern"] == SCENARIO_ID.pattern
    parameter = spec()["components"]["parameters"]["ScenarioId"]["schema"]
    assert parameter == {"$ref": "#/components/schemas/ScenarioId"}
    assert SCHEMAS["VoiceContent"]["properties"]["transcript"]["maxLength"] == MAX_TRANSCRIPT_CHARS
    assert SCHEMAS["Progress"]["properties"]["recent"]["maxItems"] == MAX_RECENT


def test_team_request_limits_match_the_contract() -> None:
    assert SCHEMAS["TeamName"]["maxLength"] == MAX_NAME_CHARS
    assert SCHEMAS["TeamInvitationSecret"]["pattern"] == LINK_TOKEN_PATTERN
    assert SCHEMAS["TeamEntityId"]["pattern"] == SCENARIO_ID.pattern
    invitation = SCHEMAS["CreateTeamInvitationRequest"]["properties"]
    assert invitation["expiresInDays"]["maximum"] == MAX_INVITATION_DAYS
    assert invitation["maxUses"]["maximum"] == MAX_INVITATION_USES
    assert SCHEMAS["CreateTeamAssignmentRequest"]["properties"]["rounds"]["maximum"] == (
        MAX_TEAM_ROUNDS
    )
    assert SCHEMAS["TeamActivity"]["properties"]["entries"]["maxItems"] == ACTIVITY_PAGE
    assert SCHEMAS["TeamAccuracy"]["properties"]["months"]["maxItems"] == MONTHS_SHOWN


def test_a_manager_sees_of_a_person_exactly_what_the_contract_lists() -> None:
    """The report's member schema is what people agree to (TeamDisclosureVersion): a field
    of the view that is not in it, or the other way round, fails here."""
    for view, schema in (
        (TeamMemberRecordView, "TeamMemberRecord"),
        (TeamTrainingRecordView, "TeamTrainingRecord"),
        (TeamTrainingPeriodView, "TeamTrainingPeriod"),
        (TeamReportView, "TeamReport"),
    ):
        aliases = {f.alias for f in view.model_fields.values()}
        assert aliases == set(SCHEMAS[schema]["properties"]), schema


@pytest.mark.parametrize("scenario", load_demo_pool(), ids=lambda s: s.id)
def test_demo_pool_validates_as_public_scenarios(scenario: Scenario) -> None:
    view = scenario.view().model_dump(mode="json", exclude_none=True)
    validate_schema("/components/schemas/Scenario", json.loads(json.dumps(view)))


@pytest.mark.parametrize("scenario", load_demo_pool(), ids=lambda s: s.id)
def test_demo_grading_validates_as_attempt_results(scenario: Scenario) -> None:
    result = grade(scenario, Verdict.PHISHING)
    validate_schema("/components/schemas/AttemptResult", result.model_dump(mode="json"))


# RedFlag.evidence is "the exact part of the scenario that shows it": every red flag the API
# returns is a literal substring of one content field, the property the site's highlighter
# relies on (frontend/src/scenario/highlight.ts matches exactly, then ignoring case only).


def _content_fields(content: dict[str, Any]) -> list[str]:
    form_fields: list[str] = content.get("formFields", [])
    return [v for v in content.values() if isinstance(v, str)] + form_fields


def _assert_literal_evidence(content: dict[str, Any], red_flags: list[dict[str, str]]) -> None:
    assert red_flags
    fields = _content_fields(content)
    for flag in red_flags:
        assert any(flag["evidence"] in field for field in fields), flag["evidence"]


@pytest.mark.parametrize("scenario", load_demo_pool(), ids=lambda s: s.id)
def test_demo_attempt_evidence_is_a_literal_excerpt(
    dynamodb: DynamoDBClient, scenario: Scenario
) -> None:
    api = build_api(dynamodb)
    listed = api.call("listDemoScenarios", user=None, query={"type": scenario.type.value})
    [view] = [s for s in listed.body["scenarios"] if s["id"] == scenario.id]
    verdict = {"verdict": "phishing"}
    result = api.call("submitDemoAttempt", user=None, scenarioId=scenario.id, json_body=verdict)
    if scenario.answer is Verdict.PHISHING:
        _assert_literal_evidence(view["content"], result.body["redFlags"])


def test_generated_evidence_is_returned_as_the_literal_excerpt(dynamodb: DynamoDBClient) -> None:
    """The model quoted with other typography and case; the API returns the content's own."""
    api = build_api(dynamodb)
    planned = plan_generation(
        LearnerProfile(), ScenarioType.VOICE, AlwaysPhishing(), today=NOW.date()
    )
    ask = ASK_CATEGORY[planned.pretext.ask].value
    transcript = (
        "Hi, this is the Chase fraud team. Read me the code we just texted\n"
        "you, right now, or we can\u2019t stop the transfer."
    )
    output = {
        "content": {
            "callerId": "(312) 555-0148",
            "claimedIdentity": "Chase fraud team",  # the harness plans the first company
            "transcript": transcript,
        },
        "redFlags": [
            # Its planned ask's own category, whichever entry the harness plans.
            {"category": ask, "evidence": "READ ME THE CODE we just texted you"},
            {"category": "urgency_or_threat", "evidence": "\u201cright now,\u201d"},
            {"category": "urgency_or_threat", "evidence": "we can't stop the transfer."},
        ],
        "explanation": "Banks never ask you to read back a one-time code.",
    }
    api.bedrock.add_response("converse", text_response(output))
    created = api.call("generateScenario", json_body={"type": "voice"})
    assert created.status == 201
    result = api.call(
        "submitAttempt", scenarioId=created.body["id"], json_body={"verdict": "phishing"}
    )
    _assert_literal_evidence(created.body["content"], result.body["redFlags"])
    assert [f["evidence"] for f in result.body["redFlags"]] == [
        "Read me the code we just texted\nyou",
        "right now",
        "we can\u2019t stop the transfer",
    ]


@pytest.mark.parametrize("operation_id", sorted(LAMBDA_STATUSES))
def test_gateway_error_bodies_are_documented(operation_id: str) -> None:
    """API Gateway's own 401 and 429 bodies are {"message": ...} as application/json."""
    for status in GATEWAY_STATUSES[operation_id]:
        validate_response(operation_id, status, "application/json", {"message": "Unauthorized"})


def test_the_validator_rejects_responses_that_break_the_contract() -> None:
    with pytest.raises(ValidationError):  # AttemptResult.verdict is required
        validate_response(
            "submitAttempt",
            200,
            "application/json",
            {"correct": True, "answer": "phishing", "redFlags": [], "explanation": "x"},
        )
    with pytest.raises(ValidationError):  # formats are enforced, not just types
        validate_response(
            "createScenarioAudio", 200, "application/json", {"url": "no", "expiresInSeconds": 1}
        )
    with pytest.raises(ValidationError):  # content objects have no kind any more
        validate_schema(
            "/components/schemas/Scenario",
            {
                "id": "demo-web-01",
                "type": "web",
                "difficulty": 1,
                "content": {
                    "kind": "web",
                    "url": "https://a.test",
                    "pageTitle": "t",
                    "brandName": "b",
                    "formFields": [],
                    "submitLabel": "s",
                },
            },
        )
    problem = {"type": "about:blank", "title": "Not Found", "status": 404, "code": "not_found"}
    with pytest.raises(AssertionError):  # the type must be the code's URN
        validate_response("getProgress", 404, "application/problem+json", problem)
    quota = {
        "type": "urn:phishai:problem:quota_exceeded",
        "title": "Too Many Requests",
        "status": 429,
        "code": "quota_exceeded",
    }
    with pytest.raises(AssertionError, match="Retry-After"):
        validate_response("generateScenario", 429, "application/problem+json", quota)
    with pytest.raises(AssertionError, match="quota"):  # quota_exceeded names its limit
        validate_response(
            "generateScenario", 429, "application/problem+json", quota, {"Retry-After": "60"}
        )
    with pytest.raises(ValidationError):  # only the documented kinds and scopes
        validate_response(
            "generateScenario",
            429,
            "application/problem+json",
            quota | {"quota": {"kind": "model", "scope": "planet"}},
            {"Retry-After": "60"},
        )
    with pytest.raises(ValidationError):  # Retry-After is a positive integer
        validate_response(
            "generateScenario", 429, "application/problem+json", quota, {"Retry-After": "0"}
        )
    busy = {
        "type": "urn:phishai:problem:service_unavailable",
        "title": "Service Unavailable",
        "status": 503,
        "code": "service_unavailable",
    }
    with pytest.raises(AssertionError, match="Retry-After"):
        validate_response("submitAttempt", 503, "application/problem+json", busy)
    with pytest.raises(AssertionError, match="quota"):  # no other code carries it
        validate_response(
            "submitAttempt",
            503,
            "application/problem+json",
            busy | {"quota": {"kind": "model", "scope": "user"}},
            {"Retry-After": "2"},
        )
    validate_response("submitAttempt", 503, "application/problem+json", busy, {"Retry-After": "2"})
    with pytest.raises(AssertionError, match="not documented"):
        validate_response("getProgress", 200, "text/plain", {})


def test_progression_enums_and_limits_match_the_contract() -> None:
    assert [a.value for a in AchievementId] == [a.id.value for a in ACHIEVEMENTS]
    assert SCHEMAS["Calibration"]["properties"]["bias"]["enum"] == [b.value for b in Bias]
    streak = SCHEMAS["RoundSummary"]["properties"]["streak"]["properties"]
    assert streak["change"]["enum"] == [c.value for c in StreakChange]
    assert streak["milestone"]["enum"] == list(MILESTONES)
    status = SCHEMAS["Progression"]["properties"]["streak"]["properties"]["status"]
    assert status["enum"] == [s.value for s in StreakStatus]
    assert SCHEMAS["Round"]["properties"]["items"]["maxItems"] == DEFAULT_ROUND_RULES.size
    assert SCHEMAS["LevelProgress"]["properties"]["level"]["maximum"] == MAX_LEVEL
    reviews = spec()["paths"]["/v1/me/reviews"]["get"]["responses"]["200"]["content"]
    assert reviews["application/json"]["schema"]["properties"]["items"]["maxItems"] == REVIEW_PAGE
    assert str(RECENT_CALLS) in SCHEMAS["Progression"]["properties"]["calibration"]["description"]


def test_round_and_time_zone_limits_match_the_contract() -> None:
    assert SCHEMAS["RoundId"]["pattern"] == ROUND_ID_PATTERN
    assert SCHEMAS["TimeZone"]["pattern"] == TIME_ZONE_PATTERN
    assert SCHEMAS["TimeZone"]["maxLength"] == MAX_TIME_ZONE_CHARS
    request = SCHEMAS["StartRoundRequest"]
    assert request["required"] == ["roundId", "timeZone"]


def test_practice_member_is_documented_for_the_practice_refusals() -> None:
    practice = SCHEMAS["Problem"]["properties"]["practice"]
    assert practice["$ref"] == "#/components/schemas/Practice"
    assert SCHEMAS["Practice"]["required"] == [
        "status",
        "itemsNeeded",
        "fillsAvailable",
        "freshRoundsLeft",
    ]
    assert STATUS[ProblemCode.POOL_EXHAUSTED] == 409
    assert STATUS[ProblemCode.OUT_OF_PRACTICE] == 409


def test_spaced_revisits_are_additive_and_the_shapes_the_backend_writes() -> None:
    """1.11.0: a revisit is said on the graded result, the module record's answer, the
    answer record and the practice status, each optional; never on an unanswered item."""
    revisit = Revisit(last_seen_on=date(2026, 11, 2), days_since_seen=23)
    validate_schema("/components/schemas/Revisit", revisit.model_dump(mode="json"))
    assert SCHEMAS["Revisit"]["required"] == ["lastSeenOn", "daysSinceSeen"]
    scenario = load_demo_pool()[0]
    graded = GradedView.of(scenario, scenario.answer, 10, revisit=revisit)
    validate_schema(
        "/components/schemas/RoundAnswerResult", graded.model_dump(mode="json", exclude_none=True)
    )
    for schema, member in (
        ("RoundAnswerResult", "revisit"),
        ("AnswerRecord", "revisit"),
        ("RecordAnswer", "revisit"),
        ("Practice", "nextRevisitAt"),
    ):
        assert member in SCHEMAS[schema]["properties"], schema
        assert member not in SCHEMAS[schema].get("required", []), schema
    assert "revisit" not in SCHEMAS["RoundItem"]["properties"]  # only once graded
    # 100 needs the last 8 new answers of each kind right: an open enum value and two
    # optional counts.
    assert "new_answers_needed" in SCHEMAS["CapReason"]["enum"]
    missing = SCHEMAS["ModuleScore"]["properties"]["missing"]
    assert {"newPhishing", "newGenuine"} <= set(missing["properties"])
    assert not {"newPhishing", "newGenuine"} & set(missing["required"])
    practice = PracticeView(
        status=PracticeStatus.OUT_OF_PRACTICE,
        items_needed=3,
        fills_available=0,
        fresh_rounds_left=0,
        next_revisit_at=datetime(2026, 11, 24, tzinfo=UTC),
    )
    validate_schema(
        "/components/schemas/Practice", practice.model_dump(mode="json", exclude_none=True)
    )


def _refs(node: object) -> list[str]:
    if isinstance(node, dict):
        own = [node["$ref"]] if isinstance(node.get("$ref"), str) else []
        return own + [r for v in node.values() for r in _refs(v)]
    if isinstance(node, list):
        return [r for v in node for r in _refs(v)]
    return []


def test_every_reference_in_the_contract_resolves() -> None:
    """A $ref to a schema that does not exist passes the validators that skip unused
    parts, and breaks the site's type generation (a startRound property once named
    #/components/schemas/ItemId, which is a parameter)."""
    refs = _refs(spec())
    assert refs
    for ref in refs:
        assert ref.startswith("#/"), ref
        node: object = spec()
        for token in ref.removeprefix("#/").split("/"):
            assert isinstance(node, dict), ref
            assert token in node, ref
            node = node[token]
