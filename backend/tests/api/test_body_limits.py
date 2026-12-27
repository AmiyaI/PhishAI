"""Every request body is bounded before it is parsed, by the largest body its model can
accept, on every route that reads one.

Codex's review of the waitlist: a valid request behind 5 MB of whitespace was accepted,
because the field limits apply only after the whole body is parsed. The bound lives in the
shared reader (api/requests.py, parse_body), so the public demo and the signed in routes
have it too.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

import base64
import json

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.api.problems import ProblemError
from phishai.api.requests import (
    MAX_ANALYSIS_CHARS,
    MAX_LINK_TOKEN_CHARS,
    MAX_ROUND_ID_CHARS,
    MAX_TIME_ZONE_CHARS,
    AnalyzeRequest,
    AttemptRequest,
    CompleteRoundRequest,
    CorrectionRequest,
    CreateTeamAssignmentRequest,
    CreateTeamInvitationRequest,
    CreateTeamRequest,
    GenerateRequest,
    JoinTeamRequest,
    RenameTeamRequest,
    RequestBody,
    ReviewAnswerRequest,
    SetTeamRoleRequest,
    StartRoundRequest,
    TeamDisplayNameRequest,
    TeamInvitationTokenRequest,
    TransferTeamRequest,
    WaitlistJoinRequest,
    parse_body,
)
from phishai.domain.teams.names import MAX_NAME_CHARS
from phishai.domain.waitlist import MAX_HONEYPOT_CHARS, MAX_LOCAL_PART_CHARS
from tests.api.harness import Api, build_api
from tests.conftest import TABLE

FIVE_MB = 5 * 1024 * 1024


def _escaped(text: str) -> str:
    """Every character as JSON's longest form: \\uXXXX, or a surrogate pair of them."""
    out = []
    for char in text:
        point = ord(char)
        if point > 0xFFFF:
            point -= 0x10000
            out.append(f"\\u{0xD800 + (point >> 10):04x}\\u{0xDC00 + (point & 0x3FF):04x}")
        else:
            out.append(f"\\u{point:04x}")
    return "".join(out)


def _largest(fields: dict[str, str]) -> str:
    return "{" + ",".join(f'"{k}":"{_escaped(v)}"' for k, v in fields.items()) + "}"


WIDE = "\U0001f600"  # one character, twelve bytes escaped
LONGEST_EMAIL = f"{'a' * MAX_LOCAL_PART_CHARS}@{'b' * 63}.{'c' * 63}.{'d' * 57}.com"

DISCLOSURE = "2026-12-27"

# The largest body each model accepts: every string at its maximum length, in its longest
# JSON form, and no whitespace.
LARGEST: list[tuple[type[RequestBody], str]] = [
    (GenerateRequest, _largest({"type": "email"})),
    (AttemptRequest, _largest({"verdict": "legitimate"})),
    (AnalyzeRequest, _largest({"kind": "email", "content": WIDE * MAX_ANALYSIS_CHARS})),
    (
        StartRoundRequest,
        # With PR #23's fields (contract 1.7.0): every string field at its longest, which
        # the model's bound now counts (it named roundId and timeZone only).
        _largest(
            {
                "roundId": "r" * MAX_ROUND_ID_CHARS,
                "timeZone": "A" * MAX_TIME_ZONE_CHARS,
                "fixItId": "f" * MAX_ROUND_ID_CHARS,
                "ifOpenRound": "o" * MAX_ROUND_ID_CHARS,
            }
        )[:-1]
        + ',"corrections":false,"fixItCheck":false}',
    ),
    (CompleteRoundRequest, '{"corrections":false}'),
    # The attempt numbers have no upper bound; a 300 digit number still fits the overhead.
    (ReviewAnswerRequest, '{"verdict":"legitimate","attempt":' + "9" * 300 + "}"),
    (CorrectionRequest, '{"verdict":"legitimate","attempt":' + "9" * 300 + "}"),
    (
        WaitlistJoinRequest,
        _largest(
            {
                "email": LONGEST_EMAIL,
                "consentVersion": "2026-11-25",
                "source": "referral",
                "website": WIDE * MAX_HONEYPOT_CHARS,
            }
        ),
    ),
    (
        CreateTeamRequest,
        _largest(
            {
                "name": WIDE * MAX_NAME_CHARS,
                "displayName": WIDE * MAX_NAME_CHARS,
                "timeZone": "A" * MAX_TIME_ZONE_CHARS,
                "disclosureVersion": DISCLOSURE,
            }
        ),
    ),
    (TeamInvitationTokenRequest, _largest({"token": "t" * MAX_LINK_TOKEN_CHARS})),
    (
        JoinTeamRequest,
        _largest(
            {
                "token": "t" * MAX_LINK_TOKEN_CHARS,
                "displayName": WIDE * MAX_NAME_CHARS,
                "disclosureVersion": DISCLOSURE,
            }
        ),
    ),
    (TeamDisplayNameRequest, _largest({"displayName": WIDE * MAX_NAME_CHARS})),
    (RenameTeamRequest, _largest({"name": WIDE * MAX_NAME_CHARS})),
    (
        CreateTeamInvitationRequest,
        _largest({"label": WIDE * MAX_NAME_CHARS})[:-1] + ',"expiresInDays":30,"maxUses":250}',
    ),
    (CreateTeamAssignmentRequest, '{"rounds":20,"dueOn":"2027-01-31","repeat":"quarterly"}'),
    (SetTeamRoleRequest, _largest({"role": "manager"})),
    (TransferTeamRequest, _largest({"memberId": "m" * MAX_ROUND_ID_CHARS})),
]


def test_every_body_model_is_covered() -> None:
    assert {m for m, _ in LARGEST} == set(RequestBody.__subclasses__())


@pytest.mark.parametrize(("model", "body"), LARGEST, ids=lambda v: getattr(v, "__name__", ""))
def test_the_largest_valid_body_fits_and_one_more_byte_of_padding_does_not(
    model: type[RequestBody], body: str
) -> None:
    assert len(body.encode()) <= model.max_body_bytes
    parse_body(model, body, base64_encoded=False)
    padded = " " * (model.max_body_bytes - len(body.encode()) + 1) + body
    with pytest.raises(ProblemError, match="too large"):
        parse_body(model, padded, base64_encoded=False)
    encoded = base64.b64encode(padded.encode()).decode()
    with pytest.raises(ProblemError, match="too large"):
        parse_body(model, encoded, base64_encoded=True)


def test_a_huge_body_is_refused_before_it_is_decoded() -> None:
    huge = "A" * (FIVE_MB * 2)  # valid base64 of 7.5 MB
    with pytest.raises(ProblemError, match="too large"):
        parse_body(WaitlistJoinRequest, huge, base64_encoded=True)


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb)


def test_a_valid_join_behind_5_mb_of_whitespace_is_refused_and_stores_nothing(api: Api) -> None:
    body = " " * FIVE_MB + json.dumps({"email": "ada@example.com", "consentVersion": "2026-11-25"})
    response = api.call("joinWaitlist", user=None, raw_body=body)
    assert response.status == 400
    assert response.body["code"] == "validation_error"
    assert "too large" in response.body["detail"]
    assert api.dynamodb.scan(TableName=TABLE)["Items"] == []


@pytest.mark.parametrize(
    ("operation", "user", "params", "payload"),
    [
        ("submitDemoAttempt", None, {"scenarioId": "demo-email-01"}, {"verdict": "phishing"}),
        ("analyzeMessage", "default", {}, {"kind": "sms", "content": "hello"}),
    ],
)
def test_the_other_routes_have_the_same_bound(
    api: Api, operation: str, user: str | None, params: dict[str, str], payload: object
) -> None:
    body = " " * FIVE_MB + json.dumps(payload)
    kwargs: dict[str, object] = {} if user == "default" else {"user": user}
    response = api.call(operation, raw_body=body, **kwargs, **params)  # type: ignore[arg-type]
    assert response.status == 400
    assert "too large" in response.body["detail"]
