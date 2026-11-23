"""Client timeouts and retries fit the function's time budget."""

import time
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ReadTimeoutError

from phishai.wiring import (
    AWS_CONFIG,
    S3_CONFIG,
    STANDARD_MODE_FIRST_BACKOFF_MAX,
    UPSTREAM_BUDGET_SECONDS,
    UPSTREAM_CONFIG,
    UPSTREAM_MAX_ATTEMPTS,
)

LAMBDA_TIMEOUT_SECONDS = 29


def _option(config: Config, name: str) -> Any:
    return vars(config)[name]


def test_an_upstream_call_with_one_retry_fits_inside_its_budget() -> None:
    retries = _option(UPSTREAM_CONFIG, "retries")
    assert retries == {"mode": "standard", "total_max_attempts": 2}  # one attempt, one retry
    per_attempt = _option(UPSTREAM_CONFIG, "connect_timeout") + _option(
        UPSTREAM_CONFIG, "read_timeout"
    )
    worst_case = retries["total_max_attempts"] * per_attempt + STANDARD_MODE_FIRST_BACKOFF_MAX
    assert worst_case <= UPSTREAM_BUDGET_SECONDS < LAMBDA_TIMEOUT_SECONDS


def test_storage_clients_use_standard_retries_and_short_timeouts() -> None:
    for config in (AWS_CONFIG, S3_CONFIG):
        assert _option(config, "retries") == {"mode": "standard", "total_max_attempts": 3}
        assert _option(config, "read_timeout") <= 5
    assert _option(S3_CONFIG, "signature_version") == "s3v4"


def test_a_client_built_from_the_upstream_config_makes_at_most_two_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)  # botocore sleeps between attempts
    client = boto3.client("bedrock-runtime", region_name="us-east-1", config=UPSTREAM_CONFIG)
    attempts: list[int] = []

    def time_out(**_: Any) -> None:
        attempts.append(1)
        raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com")

    client.meta.events.register("before-send.bedrock-runtime.Converse", time_out)
    with pytest.raises(ReadTimeoutError):
        client.converse(modelId="m", messages=[{"role": "user", "content": [{"text": "x"}]}])
    assert len(attempts) == UPSTREAM_MAX_ATTEMPTS
    assert len(delays) == 1
    assert delays[0] <= STANDARD_MODE_FIRST_BACKOFF_MAX
