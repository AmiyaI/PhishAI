"""The Lambda entry point: cold start configuration and a request through lambda_handler."""

import importlib
import json
import sys
from types import ModuleType

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.seed import sync_demo_pool
from phishai.settings import ConfigurationError
from tests.api.harness import FakeLambdaContext, http_event
from tests.conftest import BUCKET, TABLE
from tests.unit.test_settings import VALID


def _import_handler(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> ModuleType:
    for name in VALID:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delitem(sys.modules, "phishai.handler", raising=False)
    return importlib.import_module("phishai.handler")


def test_handler_serves_requests(monkeypatch: pytest.MonkeyPatch, dynamodb: DynamoDBClient) -> None:
    sync_demo_pool(DynamoRepository(dynamodb, TABLE), load_demo_pool())
    handler = _import_handler(monkeypatch, {**VALID, "TABLE_NAME": TABLE, "AUDIO_BUCKET": BUCKET})
    event = http_event("GET", "/v1/demo/scenarios", query={"type": "web"})
    response = handler.lambda_handler(event, FakeLambdaContext())
    assert response["statusCode"] == 200
    assert len(json.loads(response["body"])["scenarios"]) == 5


def test_missing_configuration_fails_at_cold_start(monkeypatch: pytest.MonkeyPatch) -> None:
    env = {k: v for k, v in VALID.items() if k != "BEDROCK_GUARDRAIL_ID"}
    with pytest.raises(ConfigurationError, match="BEDROCK_GUARDRAIL_ID"):
        _import_handler(monkeypatch, env)


def test_unknown_polly_voice_fails_at_cold_start(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigurationError, match="POLLY_VOICE_ID"):
        _import_handler(monkeypatch, {**VALID, "POLLY_VOICE_ID": "Robotron"})
