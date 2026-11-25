"""Request bodies and parameters, validated exactly as the contract defines them."""

import base64
import binascii
import re
from typing import Annotated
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
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.learner import MAX_ATTEMPTS

SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
_ROUND_ID = r"[a-z0-9-]{8,64}"
ROUND_ID_PATTERN = rf"^{_ROUND_ID}$"
# The contract's TimeZone: IANA names are slash separated words. The pattern alone keeps
# a name from reaching the file system as a path; zoneinfo then decides whether it exists.
TIME_ZONE_PATTERN = r"^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$"
MAX_TIME_ZONE_CHARS = 64
MAX_ANALYSIS_CHARS = 20_000
# The contract's pattern for analyzer content: at least one non whitespace character.
ANALYSIS_CONTENT_PATTERN = r"\S"
_MAX_REPORTED_ERRORS = 5


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GenerateRequest(RequestBody):
    type: ScenarioType


class AttemptRequest(RequestBody):
    verdict: Verdict


class AnalyzeRequest(RequestBody):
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
    # Numbered as corrections are, with the same bound (learner.MAX_ATTEMPTS).
    attempt: Annotated[StrictInt, Field(ge=1, le=MAX_ATTEMPTS)] | None = None


# A records cursor: the answer and module event offsets the previous page ended at.
RECORDS_CURSOR = re.compile(r"^[0-9]{1,9}\.[0-9]{1,9}$")


class CorrectionRequest(RequestBody):
    verdict: Verdict
    # Tries at correcting one item, each shown the answer: a bound on what one item can log.
    attempt: Annotated[StrictInt, Field(ge=1, le=MAX_ATTEMPTS)]


def _describe(error: ErrorDetails) -> str:
    """One validation error as text without request content. Locations are our own field
    names, except for an unknown property, whose name is the client's: it is not repeated."""
    if error["type"] == "extra_forbidden":
        parent = ".".join(str(p) for p in error["loc"][:-1]) or "body"
        return f"{parent}: unknown property"
    return f"{'.'.join(str(p) for p in error['loc']) or 'body'}: {error['msg']}"


def parse_body[M: RequestBody](model: type[M], body: str | None, *, base64_encoded: bool) -> M:
    """Validate a JSON body as API Gateway delivers it, plain or base64 encoded.

    API Gateway base64 encodes payloads it does not treat as text, so the body may be any
    bytes. Undecodable base64 and bytes that are not UTF-8 JSON are client errors (400),
    never a crash. Error details name fields and rules, never submitted values.
    """
    if not body:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
    try:
        # Bytes go to pydantic undecoded: it rejects invalid UTF-8 as invalid JSON.
        raw: str | bytes = base64.b64decode(body, validate=True) if base64_encoded else body
    except binascii.Error:
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR, "The request body is not valid base64."
        ) from None
    if not raw:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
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
