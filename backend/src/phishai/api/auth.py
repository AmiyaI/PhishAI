"""The caller's identity, taken from the claims the HTTP API JWT authorizer verified."""

import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from phishai.api.problems import ProblemError

# Cognito subjects are UUIDs; the pattern also keeps the id safe inside keys and S3 paths.
_SUBJECT = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def user_id(event: Mapping[str, Any]) -> str:
    """The JWT "sub" claim. Anything missing or malformed is a 401."""
    context = _mapping(event.get("requestContext"))
    claims = _mapping(_mapping(_mapping(context.get("authorizer")).get("jwt")).get("claims"))
    subject = claims.get("sub")
    if not isinstance(subject, str) or not _SUBJECT.fullmatch(subject):
        raise ProblemError(HTTPStatus.UNAUTHORIZED, "Sign in to use this operation.")
    return subject
