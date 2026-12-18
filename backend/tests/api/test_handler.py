"""The Lambda entry point: cold start configuration and a request through lambda_handler."""

import importlib
import json
import logging
import sys
from types import ModuleType

import pytest

from phishai.observability import logger
from phishai.progression_service import StockOutcome, StockResult
from phishai.settings import ConfigurationError
from tests.api.harness import FakeLambdaContext, http_event
from tests.unit.test_settings import VALID


def _import_handler(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> ModuleType:
    for name in VALID:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delitem(sys.modules, "phishai.handler", raising=False)
    return importlib.import_module("phishai.handler")


def test_handler_serves_the_demo_from_the_package(monkeypatch: pytest.MonkeyPatch) -> None:
    """No table exists here: the demo is served from memory and touches no AWS service."""
    handler = _import_handler(monkeypatch, VALID)
    event = http_event("GET", "/v1/demo/scenarios", query={"type": "web"})
    response = handler.lambda_handler(event, FakeLambdaContext())
    assert response["statusCode"] == 200
    assert len(json.loads(response["body"])["scenarios"]) == 5


def test_the_scheduled_filler_event_runs_one_stock_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The filler's fixed EventBridge input reaches stock_pool, never the HTTP app."""
    handler = _import_handler(monkeypatch, VALID)
    runs: list[object] = []

    def stock_pool() -> StockResult:
        runs.append(None)
        return StockResult(StockOutcome.STOCKED, adopted=2)

    monkeypatch.setattr(handler.progression, "stock_pool", stock_pool)
    event = {"phishai": {"task": "stock-practice-pool"}}
    assert handler.lambda_handler(event, FakeLambdaContext()) == {
        "outcome": "stocked",
        "adopted": 2,
    }
    assert len(runs) == 1


def test_the_health_canary_event_answers_without_running_anything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The canary's fixed input (infra/scheduler.tf) needs only a function that started:
    no stock run, no HTTP app, no AWS call (no table or bucket exists here)."""
    handler = _import_handler(monkeypatch, VALID)
    monkeypatch.setattr(handler.progression, "stock_pool", lambda: pytest.fail("ran"))
    monkeypatch.setattr(handler.app, "resolve", lambda *_: pytest.fail("resolved"))
    event = {"phishai": {"task": "health-check"}}
    assert handler.lambda_handler(event, FakeLambdaContext()) == {"status": "ok"}


def test_the_health_canary_fails_when_the_configuration_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The failure the canary exists to catch: a function without its environment cannot
    import, so every canary run is a function error the error alarm counts."""
    without_pool_quota = {k: v for k, v in VALID.items() if k != "GLOBAL_DAILY_POOL_QUOTA"}
    with pytest.raises(ConfigurationError):
        _import_handler(monkeypatch, without_pool_quota)


def test_an_unknown_internal_task_fails_and_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    handler = _import_handler(monkeypatch, VALID)
    monkeypatch.setattr(handler.progression, "stock_pool", lambda: pytest.fail("ran"))
    with pytest.raises(ValueError, match="unknown internal task"):
        handler.lambda_handler({"phishai": {"task": "drop-tables"}}, FakeLambdaContext())


def test_an_http_event_is_never_an_internal_task(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever a request carries is under "body", never the filler's top level key."""
    handler = _import_handler(monkeypatch, VALID)
    body = json.dumps({"phishai": {"task": "stock-practice-pool"}})
    assert handler.internal_task(http_event("POST", "/v1/practice-pool/items", body=body)) is None


@pytest.mark.parametrize(
    "event",
    [
        {"phishai": {"task": 3}},
        {"phishai": "stock-practice-pool"},
        {"phishai": {"task": "stock-practice-pool", "extra": 1}},
        # A mixed envelope: HTTP fields beside the internal task.
        {
            **http_event("POST", "/v1/practice-pool/items"),
            "phishai": {"task": "stock-practice-pool"},
        },
    ],
)
def test_a_malformed_or_mixed_internal_event_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, event: dict[str, object]
) -> None:
    """Only the filler's exact input is an internal task. Anything else that carries the
    key is refused before it reaches the app or the filler."""
    handler = _import_handler(monkeypatch, VALID)
    monkeypatch.setattr(handler.progression, "stock_pool", lambda: pytest.fail("ran"))
    with pytest.raises(ValueError, match="malformed internal event"):
        handler.lambda_handler(event, FakeLambdaContext())


def test_log_level_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    previous = logger.log_level
    try:
        _import_handler(monkeypatch, {**VALID, "LOG_LEVEL": "WARNING"})
        assert logger.log_level == logging.WARNING
    finally:
        logger.setLevel(previous)


def test_custom_log_keys_never_leak_into_the_next_invocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The logger is module global and survives warm starts; clear_state resets its keys."""
    handler = _import_handler(monkeypatch, VALID)
    logger.append_keys(left_over="from an earlier request")
    try:
        event = http_event("GET", "/v1/demo/scenarios", query={"type": "web"})
        handler.lambda_handler(event, FakeLambdaContext())
        assert "left_over" not in logger.get_current_keys()
    finally:
        logger.remove_keys(["left_over"])


def test_missing_configuration_fails_at_cold_start(monkeypatch: pytest.MonkeyPatch) -> None:
    env = {k: v for k, v in VALID.items() if k != "GUARDRAIL_ID"}
    with pytest.raises(ConfigurationError, match="GUARDRAIL_ID"):
        _import_handler(monkeypatch, env)


def test_unknown_polly_voice_fails_at_cold_start(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigurationError, match="POLLY_VOICE_ID"):
        _import_handler(monkeypatch, {**VALID, "POLLY_VOICE_ID": "Robotron"})
