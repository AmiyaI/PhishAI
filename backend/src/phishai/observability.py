"""The service's structured JSON logger. The handler sets its level from LOG_LEVEL."""

import traceback

from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError

logger = Logger(service="phishai")


def _type_name(error: BaseException) -> str:
    kind = type(error)
    return (
        kind.__qualname__
        if kind.__module__ == "builtins"
        else f"{kind.__module__}.{kind.__qualname__}"
    )


def _error_code(error: BaseException) -> str | None:
    """AWS's error code (such as "AccessDenied"): fixed strings, never request data."""
    if isinstance(error, ClientError):
        code = error.response.get("Error", {}).get("Code")
        return code or None
    return None


def error_fields(error: BaseException) -> dict[str, str]:
    """Log fields that locate an unexpected error without any of its message text.

    Exception messages can carry request data (a pasted message, a body, a parameter
    value), and docs/architecture.md keeps submitted content out of application logs. So
    this logs, for the error and every cause, its type, the AWS error code if it has one,
    and the stack frames (file, line, function and source line), never str(error).
    """
    blocks: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)
        code = _error_code(current)
        blocks.append(
            "Traceback (most recent call last):\n"
            + "".join(traceback.format_list(frames))
            + _type_name(current)
            + (f" [{code}]" if code else "")
        )
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    fields = {"error": type(error).__name__, "stack": "\n\nCaused by:\n".join(blocks)}
    if code := _error_code(error):
        fields["error_code"] = code
    return fields
