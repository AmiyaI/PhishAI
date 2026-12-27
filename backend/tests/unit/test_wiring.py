"""Client timeouts and retries fit the function's time budget and never pay twice."""

import time
from collections.abc import Callable
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ReadTimeoutError

from phishai.adapters.bedrock import BedrockScenarioGenerator
from phishai.domain.waitlist import SignupMode
from phishai.settings import Settings
from phishai.wiring import (
    AWS_CONFIG,
    REGENERATION_CONFIG,
    REGENERATION_LATEST_START_SECONDS,
    REGENERATION_MAX_ATTEMPTS,
    REGENERATION_WORST_CASE_SECONDS,
    S3_CONFIG,
    UPSTREAM_BUDGET_SECONDS,
    UPSTREAM_CONFIG,
    build_services,
)
from tests.unit.test_settings import TEAM, VALID

LAMBDA_TIMEOUT_SECONDS = 29


def _option(config: Config, name: str) -> Any:
    return vars(config)[name]


def test_one_paid_upstream_attempt_fits_inside_its_budget() -> None:
    # Bedrock and Polly bill a request they processed even when the answer never arrives,
    # so a paid call is made exactly once and gets the whole budget for that one attempt.
    assert _option(UPSTREAM_CONFIG, "retries") == {"mode": "standard", "total_max_attempts": 1}
    one_attempt = _option(UPSTREAM_CONFIG, "connect_timeout") + _option(
        UPSTREAM_CONFIG, "read_timeout"
    )
    assert one_attempt <= UPSTREAM_BUDGET_SECONDS < LAMBDA_TIMEOUT_SECONDS


def test_storage_clients_use_standard_retries_and_short_timeouts() -> None:
    for config in (AWS_CONFIG, S3_CONFIG):
        assert _option(config, "retries") == {"mode": "standard", "total_max_attempts": 3}
        assert _option(config, "read_timeout") <= 5
    assert _option(S3_CONFIG, "signature_version") == "s3v4"


def _converse() -> tuple[Any, str, Callable[[], object]]:
    client = boto3.client("bedrock-runtime", region_name="us-east-1", config=UPSTREAM_CONFIG)
    return (
        client,
        "before-send.bedrock-runtime.Converse",
        lambda: client.converse(
            modelId="m", messages=[{"role": "user", "content": [{"text": "x"}]}]
        ),
    )


def _synthesize() -> tuple[Any, str, Callable[[], object]]:
    client = boto3.client("polly", region_name="us-east-1", config=UPSTREAM_CONFIG)
    return (
        client,
        "before-send.polly.SynthesizeSpeech",
        lambda: client.synthesize_speech(
            Engine="generative", VoiceId="Ruth", OutputFormat="mp3", Text="x"
        ),
    )


@pytest.mark.parametrize("paid_call", [_converse, _synthesize], ids=["bedrock", "polly"])
def test_a_paid_call_whose_answer_timed_out_is_not_sent_again(
    paid_call: Callable[[], tuple[Any, str, Callable[[], object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read timeout means the upstream may have run, and billed, the request.

    botocore's standard mode retries ReadTimeoutError (an HTTPClientError), which would pay
    for the abandoned invocation and a second one while the quota counts one call.
    """
    monkeypatch.setattr(time, "sleep", lambda _: None)
    client, event, call = paid_call()
    attempts: list[int] = []

    def time_out(**_: Any) -> None:
        attempts.append(1)
        raise ReadTimeoutError(endpoint_url=client.meta.endpoint_url)

    client.meta.events.register(event, time_out)
    with pytest.raises(ReadTimeoutError):
        call()
    assert len(attempts) == 1


def test_a_regeneration_after_the_first_call_still_ends_inside_the_budget() -> None:
    """Generation may call the model twice; together the calls fit the same budget.

    The first call alone has the upstream worst case. The regeneration makes one attempt,
    so its worst case is one connect plus one read timeout, and it only starts while that
    still fits: latest start + its worst case = the budget.
    """
    per_attempt = _option(REGENERATION_CONFIG, "connect_timeout") + _option(
        REGENERATION_CONFIG, "read_timeout"
    )
    retries = _option(REGENERATION_CONFIG, "retries")
    assert retries == {"mode": "standard", "total_max_attempts": 1}
    assert REGENERATION_WORST_CASE_SECONDS == per_attempt * retries["total_max_attempts"] == 12
    assert REGENERATION_LATEST_START_SECONDS == 13
    total = REGENERATION_LATEST_START_SECONDS + REGENERATION_WORST_CASE_SECONDS
    assert total == UPSTREAM_BUDGET_SECONDS < LAMBDA_TIMEOUT_SECONDS


def test_a_client_built_from_the_regeneration_config_makes_one_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)
    client = boto3.client("bedrock-runtime", region_name="us-east-1", config=REGENERATION_CONFIG)
    attempts: list[int] = []

    def time_out(**_: Any) -> None:
        attempts.append(1)
        raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com")

    client.meta.events.register("before-send.bedrock-runtime.Converse", time_out)
    with pytest.raises(ReadTimeoutError):
        client.converse(modelId="m", messages=[{"role": "user", "content": [{"text": "x"}]}])
    assert len(attempts) == REGENERATION_MAX_ATTEMPTS == 1
    assert delays == []


def test_the_service_regenerates_through_the_single_attempt_client() -> None:
    services = build_services(Settings.from_env(VALID))
    training, progression = services.training, services.progression
    generator = training._generator
    # Pool fills generate through the very same single attempt clients.
    assert progression._generator is generator
    assert isinstance(generator, BedrockScenarioGenerator)
    regeneration = generator._regeneration
    assert regeneration is not None
    assert regeneration.latest_start_seconds == REGENERATION_LATEST_START_SECONDS
    for model in (generator._model, regeneration.model):
        retries = _option(model._client.meta.config, "retries")
        assert retries == {"mode": "standard", "total_max_attempts": 1}


@pytest.mark.parametrize("mode", ["open", "waitlist"])
def test_the_waitlist_takes_its_mode_and_size_from_the_settings(mode: str) -> None:
    settings = Settings.from_env({**VALID, "SIGNUP_MODE": mode, "WAITLIST_MAX_ENTRIES": "77"})
    waitlist = build_services(settings).waitlist
    assert waitlist._mode == SignupMode(mode)
    assert waitlist._max_entries == 77
    # The waitlist counts through the same quota policy as every other kind.
    assert waitlist._quota._quotas == settings.quota_policy()


def test_without_team_mode_nothing_looks_for_a_team() -> None:
    services = build_services(Settings.from_env(VALID))
    assert services.teams is None
    assert services.progression._teams is None
    assert services.progression._quota._teams is None
    assert services.training._quota._teams is None


def test_team_mode_reaches_every_service_a_team_concerns() -> None:
    services = build_services(Settings.from_env({**VALID, **TEAM}))
    assert services.teams is not None
    assert services.teams._seat_limit == 25
    store = services.teams._store
    assert services.progression._teams is store
    for quota in (services.progression._quota, services.training._quota):
        assert quota._teams is not None
        assert quota._teams.teams is store
        assert quota._teams.share.percent == 50
    # The waitlist counts networks, which are in no team.
    assert services.waitlist._quota._teams is None
