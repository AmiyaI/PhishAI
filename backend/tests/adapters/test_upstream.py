import pytest
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)

from phishai.adapters.upstream import upstream_call
from phishai.domain.errors import UpstreamUnavailableError


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "Converse")


@pytest.mark.parametrize(
    "error",
    [
        _client_error("ThrottlingException"),
        _client_error("ServiceUnavailableException"),
        _client_error("InternalServerException"),
        ReadTimeoutError(endpoint_url="https://example.invalid"),
        ConnectTimeoutError(endpoint_url="https://example.invalid"),
        EndpointConnectionError(endpoint_url="https://example.invalid"),
    ],
    ids=["throttled", "unavailable", "internal", "read-timeout", "connect-timeout", "no-route"],
)
def test_transient_failures_become_upstream_unavailable(error: Exception) -> None:
    with pytest.raises(UpstreamUnavailableError), upstream_call("bedrock"):
        raise error


def test_service_specific_codes_can_be_added() -> None:
    with pytest.raises(UpstreamUnavailableError), upstream_call("polly", frozenset({"Nope"})):
        raise _client_error("Nope")


@pytest.mark.parametrize("code", ["AccessDeniedException", "ValidationException", ""])
def test_other_client_errors_propagate_unchanged(code: str) -> None:
    with pytest.raises(ClientError), upstream_call("bedrock"):
        raise _client_error(code)


def test_unrelated_exceptions_are_not_translated() -> None:
    with pytest.raises(KeyError), upstream_call("bedrock"):
        raise KeyError("x")
