"""Helpers for driving a real bedrock-runtime client through botocore's Stubber."""

import copy
import json
from typing import Any

import boto3
from botocore.stub import Stubber
from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

from tests.conftest import REGION

MODEL_ID = "global.anthropic.claude-haiku-5-5"
GUARDRAIL_ID = "gr-test123"
GUARDRAIL_VERSION = "3"
MAX_TOKENS = 2048


def bedrock_client() -> tuple[BedrockRuntimeClient, Stubber, list[dict[str, Any]]]:
    """A client, its stubber, and a list that records every Converse request."""
    client = boto3.client("bedrock-runtime", region_name=REGION)
    calls: list[dict[str, Any]] = []

    def record(params: dict[str, Any], **_: Any) -> None:
        calls.append(copy.deepcopy(params))

    client.meta.events.register("provide-client-params.bedrock-runtime.Converse", record)
    stubber = Stubber(client)
    stubber.activate()
    return client, stubber, calls


def converse_response(
    content: list[dict[str, Any]], stop_reason: str = "end_turn"
) -> dict[str, Any]:
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": stop_reason,
        "usage": {"inputTokens": 100, "outputTokens": 50, "totalTokens": 150},
        "metrics": {"latencyMs": 420},
    }


def text_response(payload: object, stop_reason: str = "end_turn") -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return converse_response([{"text": text}], stop_reason)


def tool_use_response(*uses: tuple[str, str, object]) -> dict[str, Any]:
    blocks = [
        {"toolUse": {"toolUseId": use_id, "name": name, "input": tool_input}}
        for use_id, name, tool_input in uses
    ]
    return converse_response(blocks, "tool_use")
