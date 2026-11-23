"""The Lambda entry point: cold start configuration and a request through lambda_handler."""

import importlib
import json
import logging
import sys
from types import ModuleType

import pytest

from phishai.observability import logger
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
