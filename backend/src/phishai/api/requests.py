"""Request bodies and parameters, validated exactly as the contract defines them."""

import base64
import binascii
import math
import re
from typing import Annotated, ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    ValidationError,
)
from pydantic_core import ErrorDetails

from phishai.api.problems import ProblemCode, ProblemError
from phishai.domain.analysis import MessageKind
from phishai.domain.b2b import (
    MAX_DISPLAY_LABEL_CHARS,
    MAX_INVITE_DAYS,
    MAX_INVITE_USES,
    MAX_ORG_NAME_CHARS,
    MAX_RECIPIENT_LABEL_CHARS,
    PaidPlanTier,
)
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.waitlist import (
    MAX_EMAIL_CHARS,
    MAX_HONEYPOT_CHARS,
    MIN_EMAIL_CHARS,
    ConsentVersion,
    WaitlistSource,
    normalise_email,
)

SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
MAX_ROUND_ID_CHARS = 64
_ROUND_ID = rf"[a-z0-9-]{{8,{MAX_ROUND_ID_CHARS}}}"
ROUND_ID_PATTERN = rf"^{_ROUND_ID}$"
# The contract's TimeZone: IANA names are slash separated words. The pattern alone keeps
# a name from reaching the file system as a path; zoneinfo then decides whether it exists.
TIME_ZONE_PATTERN = r"^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$"
MAX_TIME_ZONE_CHARS = 64
MAX_ANALYSIS_CHARS = 20_000
# The contract's pattern for analyzer content: at least one non whitespace character.
ANALYSIS_CONTENT_PATTERN = r"\S"
_MAX_REPORTED_ERRORS = 5
# The most bytes one character of a JSON string can take: a character outside the Basic
# Multilingual Plane written as an escaped surrogate pair (\ud83d\ude00).
_MAX_JSON_BYTES_PER_CHAR = 12
# Room for field names, punctuation, enum values and some whitespace.
_BODY_OVERHEAD_BYTES = 1024


def body_limit(*string_chars: int) -> int:
    """The largest body a model whose free text fields hold at most these many characters
    accepts: each character in its longest JSON form, plus the overhead."""
    return _BODY_OVERHEAD_BYTES + _MAX_JSON_BYTES_PER_CHAR * sum(string_chars)


class RequestBody(BaseModel):
    """A request body. `max_body_bytes` bounds the body before it is parsed (parse_body):
    field limits apply only to a parsed body, so without it a valid body behind megabytes
    of whitespace is read whole. tests/api/test_body_limits.py checks that the largest
    valid body of every model fits."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    max_body_bytes: ClassVar[int] = body_limit()


class GenerateRequest(RequestBody):
    type: ScenarioType


class AttemptRequest(RequestBody):
    verdict: Verdict


class AnalyzeRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(MAX_ANALYSIS_CHARS)
    kind: MessageKind
    content: Annotated[
        str,
        StringConstraints(
            min_length=1, max_length=MAX_ANALYSIS_CHARS, pattern=ANALYSIS_CONTENT_PATTERN
        ),
    ]


def _known_zone(name: str) -> str | None:
    """The name if the zone database knows it, else None. A browser that cannot tell its
    zone reports one the database does not hold (Chromium sends "Etc/Unknown"); that must
    not block practice, so the round starts and the stored zone is kept, which is UTC until
    a known zone arrives (contract, StartRoundRequest)."""
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        return None
    return name


TimeZoneName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=MAX_TIME_ZONE_CHARS, pattern=TIME_ZONE_PATTERN),
    AfterValidator(_known_zone),
]


NO_OPEN_ROUND = "none"  # startRound's ifOpenRound: no round is open
IF_OPEN_ROUND_PATTERN = (
    f"^(?:{NO_OPEN_ROUND}|{ROUND_ID_PATTERN.removeprefix('^').removesuffix('$')})$"
)


class StartRoundRequest(RequestBody):
    # roundId, timeZone, fixItId and ifOpenRound (a round id or "none").
    max_body_bytes: ClassVar[int] = body_limit(
        MAX_ROUND_ID_CHARS, MAX_TIME_ZONE_CHARS, MAX_ROUND_ID_CHARS, MAX_ROUND_ID_CHARS
    )
    round_id: Annotated[str, StringConstraints(pattern=ROUND_ID_PATTERN)] = Field(alias="roundId")
    # None when the zone is unknown: the stored zone is kept.
    time_zone: TimeZoneName | None = Field(alias="timeZone")
    # A client that shows the correction phase asks for it (contract 1.7.0).
    corrections: StrictBool = False
    # A fix-it check instead of a round: of the fix-it named, or of the oldest ready one.
    fix_it_check: StrictBool = Field(default=False, alias="fixItCheck")
    fix_it_id: Annotated[str, StringConstraints(pattern=ROUND_ID_PATTERN)] | None = Field(
        default=None, alias="fixItId"
    )
    # What the client believes is open: NO_OPEN_ROUND or a round id (contract 1.7.0).
    if_open_round: Annotated[str, StringConstraints(pattern=IF_OPEN_ROUND_PATTERN)] | None = Field(
        default=None, alias="ifOpenRound"
    )


class CompleteRoundRequest(RequestBody):
    """completeRound's optional body: a client that shows the correction phase says so."""

    corrections: StrictBool = False


class ReviewAnswerRequest(RequestBody):
    verdict: Verdict
    # Numbered as corrections are. No upper bound: the next number is always accepted, and
    # what one item logs is bounded instead (learner.LOGGED_WRONG_ATTEMPTS).
    attempt: Annotated[StrictInt, Field(ge=1)] | None = None


# A records cursor: the answer and module event offsets the previous page ended at.
RECORDS_CURSOR = re.compile(r"^[0-9]{1,9}\.[0-9]{1,9}$")


class CorrectionRequest(RequestBody):
    verdict: Verdict
    # Tries at correcting one item, as reviews are numbered (no upper bound).
    attempt: Annotated[StrictInt, Field(ge=1)]


def _email(raw: str) -> str:
    # InvalidEmailError's message is fixed, so the error detail never repeats the address.
    return normalise_email(raw)


class WaitlistJoinRequest(RequestBody):
    """The contract's WaitlistRequest. The address arrives normalised (domain.waitlist)."""

    max_body_bytes: ClassVar[int] = body_limit(MAX_EMAIL_CHARS, MAX_HONEYPOT_CHARS)

    email: Annotated[
        str,
        StringConstraints(min_length=MIN_EMAIL_CHARS, max_length=MAX_EMAIL_CHARS),
        AfterValidator(_email),
    ]
    consent_version: ConsentVersion = Field(alias="consentVersion")
    source: WaitlistSource | None = None
    # The hidden field: people never see it, so anything in it was filled by a program.
    website: Annotated[str, StringConstraints(max_length=MAX_HONEYPOT_CHARS)] = ""


def _describe(error: ErrorDetails) -> str:
    """One validation error as text without request content. Locations are our own field
    names, except for an unknown property, whose name is the client's: it is not repeated."""
    if error["type"] == "extra_forbidden":
        parent = ".".join(str(p) for p in error["loc"][:-1]) or "body"
        return f"{parent}: unknown property"
    return f"{'.'.join(str(p) for p in error['loc']) or 'body'}: {error['msg']}"


def _too_large() -> ProblemError:
    return ProblemError(ProblemCode.VALIDATION_ERROR, "The request body is too large.")


def parse_body[M: RequestBody](model: type[M], body: str | None, *, base64_encoded: bool) -> M:
    """Validate a JSON body as API Gateway delivers it, plain or base64 encoded.

    API Gateway base64 encodes payloads it does not treat as text, so the body may be any
    bytes. Undecodable base64 and bytes that are not UTF-8 JSON are client errors (400),
    never a crash. Error details name fields and rules, never submitted values.
    """
    if not body:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
    # Bounded before anything is decoded or parsed: base64 is 4 characters per 3 bytes,
    # and a character of a plain body is at least one byte.
    limit = model.max_body_bytes
    if len(body) > (4 * math.ceil(limit / 3) if base64_encoded else limit):
        raise _too_large()
    try:
        # Bytes go to pydantic undecoded: it rejects invalid UTF-8 as invalid JSON.
        raw: str | bytes = base64.b64decode(body, validate=True) if base64_encoded else body
    except binascii.Error:
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR, "The request body is not valid base64."
        ) from None
    if not raw:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
    size = len(raw) if isinstance(raw, bytes) else len(raw.encode("utf-8", "surrogatepass"))
    if size > limit:
        raise _too_large()
    try:
        return model.model_validate_json(raw)
    except ValidationError as error:
        problems = [_describe(e) for e in error.errors(include_input=False, include_url=False)]
        detail = "; ".join(problems[:_MAX_REPORTED_ERRORS])
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR, f"Invalid request body. {detail}"
        ) from None


def parse_scenario_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "scenarioId is not a valid scenario id.")
    return value


def parse_scenario_type(value: str | None) -> ScenarioType:
    allowed = [t.value for t in ScenarioType]
    if value not in allowed:
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR,
            f"Query parameter type must be one of {', '.join(allowed)}.",
        )
    return ScenarioType(value)


def parse_round_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "roundId is not a valid round id.")
    return value


def parse_records_cursor(value: str | None) -> str | None:
    if value is not None and not RECORDS_CURSOR.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "cursor is not a records cursor.")
    return value


def parse_item_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "itemId is not a valid item id.")
    return value


_SUBJECT_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_INVITE_CODE_PATTERN = r"^[A-Za-z0-9_-]+$"
_DOMAIN_PATTERN = r"^[A-Za-z0-9.-]+$"


def parse_org_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "orgId is not a valid organization id.")
    return value


def parse_user_id_param(value: str) -> str:
    if not _SUBJECT_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "userId is not a valid user id.")
    return value


def parse_certificate_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR, "certificateId is not a valid certificate id."
        )
    return value


class CreateOrgRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(MAX_ORG_NAME_CHARS, MAX_DISPLAY_LABEL_CHARS)
    name: Annotated[
        str, StringConstraints(min_length=1, max_length=MAX_ORG_NAME_CHARS, pattern=r"\S")
    ]
    display_label: (
        Annotated[
            str, StringConstraints(min_length=1, max_length=MAX_DISPLAY_LABEL_CHARS, pattern=r"\S")
        ]
        | None
    ) = Field(default=None, alias="displayLabel")


class CreateInviteRequest(RequestBody):
    max_uses: Annotated[StrictInt, Field(ge=1, le=MAX_INVITE_USES)] = Field(
        default=10, alias="maxUses"
    )
    expires_in_days: Annotated[StrictInt, Field(ge=1, le=MAX_INVITE_DAYS)] = Field(
        default=7, alias="expiresInDays"
    )


class JoinOrgRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(128, MAX_DISPLAY_LABEL_CHARS)
    code: Annotated[
        str, StringConstraints(min_length=16, max_length=128, pattern=_INVITE_CODE_PATTERN)
    ]
    display_label: (
        Annotated[
            str, StringConstraints(min_length=1, max_length=MAX_DISPLAY_LABEL_CHARS, pattern=r"\S")
        ]
        | None
    ) = Field(default=None, alias="displayLabel")


class IssueCertificateRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(MAX_RECIPIENT_LABEL_CHARS)
    recipient_label: (
        Annotated[
            str,
            StringConstraints(min_length=1, max_length=MAX_RECIPIENT_LABEL_CHARS, pattern=r"\S"),
        ]
        | None
    ) = Field(default=None, alias="recipientLabel")


class CheckoutSessionRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(64, 500, 500)
    plan: PaidPlanTier
    org_id: Annotated[str, StringConstraints(pattern=ROUND_ID_PATTERN)] | None = Field(
        default=None, alias="orgId"
    )
    success_url: Annotated[str, StringConstraints(min_length=1, max_length=500)] = Field(
        alias="successUrl"
    )
    cancel_url: Annotated[str, StringConstraints(min_length=1, max_length=500)] = Field(
        alias="cancelUrl"
    )


class PortalSessionRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(64, 500)
    org_id: Annotated[str, StringConstraints(pattern=ROUND_ID_PATTERN)] = Field(alias="orgId")
    return_url: Annotated[str, StringConstraints(min_length=1, max_length=500)] = Field(
        alias="returnUrl"
    )


class AddBrandWatchDomainRequest(RequestBody):
    max_body_bytes: ClassVar[int] = body_limit(253)
    domain: Annotated[str, StringConstraints(min_length=4, max_length=253, pattern=_DOMAIN_PATTERN)]
