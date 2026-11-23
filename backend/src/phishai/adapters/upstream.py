"""How failures of the paid upstream services (Bedrock, Polly) become domain errors.

Throttling, transient service faults, timeouts and dropped connections mean the upstream
did not produce a result: the API answers 502 and the client may retry. Anything else,
such as AccessDenied or a validation error in our own request, is a defect or a
misconfiguration and propagates unchanged to the generic 500 handler, which logs it.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from botocore.exceptions import ClientError, HTTPClientError
from botocore.exceptions import ConnectionError as BotoConnectionError

from phishai.domain.errors import UpstreamUnavailableError
from phishai.observability import logger

TRANSIENT_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "ServiceUnavailableException",
        "ServiceUnavailable",
        "InternalServerException",
        "InternalFailure",
        "RequestTimeout",
        "RequestTimeoutException",
    }
)


@contextmanager
def upstream_call(service: str, also_unavailable: frozenset[str] = frozenset()) -> Iterator[None]:
    """Translate the upstream's transient failures into UpstreamUnavailableError."""
    try:
        yield
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "")
        if code in TRANSIENT_ERROR_CODES or code in also_unavailable:
            logger.warning("upstream unavailable", extra={"service": service, "error_code": code})
            raise UpstreamUnavailableError(f"{service} unavailable") from error
        raise
    except (BotoConnectionError, HTTPClientError) as error:  # timeouts, resets, DNS
        logger.warning(
            "upstream unreachable", extra={"service": service, "error": type(error).__name__}
        )
        raise UpstreamUnavailableError(f"{service} unreachable") from error
