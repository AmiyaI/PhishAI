"""RFC 9457 problem details. Responses never carry internal error text or request content."""

import json
from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from types import MappingProxyType

from aws_lambda_powertools.event_handler import Response

PROBLEM_CONTENT_TYPE = "application/problem+json"
PROBLEM_TYPE_PREFIX = "urn:phishai:problem:"


class ProblemCode(StrEnum):
    """The contract's Problem.code. Clients branch on it; each code has one HTTP status."""

    VALIDATION_ERROR = "validation_error"
    UNAUTHENTICATED = "unauthenticated"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    CONTENT_BLOCKED = "content_blocked"
    QUOTA_EXCEEDED = "quota_exceeded"
    UPSTREAM_ERROR = "upstream_error"
    INTERNAL_ERROR = "internal_error"
    SERVICE_UNAVAILABLE = "service_unavailable"
    POOL_EXHAUSTED = "pool_exhausted"
    OUT_OF_PRACTICE = "out_of_practice"
    CORRECTIONS_PENDING = "corrections_pending"
    ATTEMPT_OUT_OF_STEP = "attempt_out_of_step"
    OPEN_ROUND_MISMATCH = "open_round_mismatch"
    SIGNUP_OPEN = "signup_open"
    WAITLIST_FULL = "waitlist_full"
    ALREADY_IN_TEAM = "already_in_team"
    TEAM_FULL = "team_full"
    INVITATION_NOT_VALID = "invitation_not_valid"


STATUS: Mapping[ProblemCode, HTTPStatus] = MappingProxyType(
    {
        ProblemCode.VALIDATION_ERROR: HTTPStatus.BAD_REQUEST,
        ProblemCode.UNAUTHENTICATED: HTTPStatus.UNAUTHORIZED,
        ProblemCode.NOT_FOUND: HTTPStatus.NOT_FOUND,
        ProblemCode.CONFLICT: HTTPStatus.CONFLICT,
        ProblemCode.CONTENT_BLOCKED: HTTPStatus.UNPROCESSABLE_CONTENT,
        ProblemCode.QUOTA_EXCEEDED: HTTPStatus.TOO_MANY_REQUESTS,
        ProblemCode.UPSTREAM_ERROR: HTTPStatus.BAD_GATEWAY,
        ProblemCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
        ProblemCode.SERVICE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
        ProblemCode.POOL_EXHAUSTED: HTTPStatus.CONFLICT,
        ProblemCode.OUT_OF_PRACTICE: HTTPStatus.CONFLICT,
        ProblemCode.CORRECTIONS_PENDING: HTTPStatus.CONFLICT,
        ProblemCode.ATTEMPT_OUT_OF_STEP: HTTPStatus.CONFLICT,
        ProblemCode.OPEN_ROUND_MISMATCH: HTTPStatus.CONFLICT,
        ProblemCode.SIGNUP_OPEN: HTTPStatus.CONFLICT,
        ProblemCode.WAITLIST_FULL: HTTPStatus.CONFLICT,
        ProblemCode.ALREADY_IN_TEAM: HTTPStatus.CONFLICT,
        ProblemCode.TEAM_FULL: HTTPStatus.CONFLICT,
        ProblemCode.INVITATION_NOT_VALID: HTTPStatus.NOT_FOUND,
    }
)


class ProblemError(Exception):
    """Raised by request handling to answer with a specific problem response."""

    def __init__(self, code: ProblemCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def problem(
    code: ProblemCode,
    detail: str,
    request_id: str | None,
    headers: Mapping[str, str] | None = None,
    extensions: Mapping[str, object] | None = None,
) -> Response[str]:
    """A problem response. `extensions` are the contract's extension members for the code,
    such as `quota` on quota_exceeded; they never override the standard members."""
    status = STATUS[code]
    body: dict[str, object] = {
        "type": f"{PROBLEM_TYPE_PREFIX}{code.value}",
        "title": status.phrase,
        "status": status.value,
        "code": code.value,
        "detail": detail,
    }
    if extensions:
        clash = body.keys() & extensions.keys()
        if clash or "requestId" in extensions:
            raise ValueError(f"extension members may not replace standard ones: {sorted(clash)}")
        body.update(extensions)
    if request_id:
        body["requestId"] = request_id
    return Response(
        status_code=status.value,
        content_type=PROBLEM_CONTENT_TYPE,
        body=json.dumps(body, separators=(",", ":")),
        headers=dict(headers) if headers else None,
    )
