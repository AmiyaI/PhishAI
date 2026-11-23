"""Bedrock Converse adapter: structured output, guardrail, and the analyzer's tool loop."""

import json
import secrets
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

from botocore.exceptions import ClientError
from pydantic import BaseModel, ValidationError

from phishai.domain.analysis import (
    ANALYSIS_SYSTEM_PROMPT,
    MAX_ANALYZER_TURNS,
    Analysis,
    MessageKind,
    analysis_instructions,
    analysis_schema,
)
from phishai.domain.analyzer.tools import TOOL_SPECS, ToolInputError, ToolSpec, run_tool
from phishai.domain.errors import ModelBlockedError, ModelOutputError, ModelUnavailableError
from phishai.domain.generation import (
    GENERATION_SYSTEM_PROMPT,
    GeneratedScenario,
    GenerationPlan,
    build_generation_prompt,
    generation_schema,
)
from phishai.observability import logger

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient
    from mypy_boto3_bedrock_runtime.type_defs import (
        ContentBlockOutputTypeDef,
        ContentBlockTypeDef,
        ConverseRequestTypeDef,
        ConverseResponseTypeDef,
        MessageOutputTypeDef,
        MessageTypeDef,
        ToolTypeDef,
    )

_TRANSIENT_ERRORS = frozenset(
    {
        "ThrottlingException",
        "ServiceUnavailableException",
        "ModelNotReadyException",
        "ModelTimeoutException",
        "InternalServerException",
    }
)
_BLOCKED = frozenset({"guardrail_intervened", "content_filtered"})
_ACCEPTED = frozenset({"end_turn", "tool_use"})


class BedrockModel:
    """One configured model behind a guardrail, always asked for schema-shaped JSON."""

    def __init__(
        self,
        client: BedrockRuntimeClient,
        model_id: str,
        guardrail_id: str,
        guardrail_version: str,
        max_tokens: int,
    ) -> None:
        self._client = client
        self._model_id = model_id
        self._guardrail = {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": guardrail_version,
        }
        self._max_tokens = max_tokens

    def converse(
        self,
        *,
        system: str,
        messages: Sequence[MessageTypeDef],
        schema: Mapping[str, Any],
        schema_name: str,
        tools: Sequence[ToolSpec] = (),
    ) -> ConverseResponseTypeDef:
        request: ConverseRequestTypeDef = {
            "modelId": self._model_id,
            "system": [{"text": system}],
            "messages": list(messages),
            "inferenceConfig": {"maxTokens": self._max_tokens},
            "guardrailConfig": cast(Any, self._guardrail),
            "outputConfig": {
                "textFormat": {
                    "type": "json_schema",
                    "structure": {
                        "jsonSchema": {"name": schema_name, "schema": json.dumps(schema)}
                    },
                }
            },
        }
        if tools:
            request["toolConfig"] = {"tools": [_tool(spec) for spec in tools]}
        try:
            response = self._client.converse(**request)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            if code in _TRANSIENT_ERRORS:
                logger.warning("bedrock unavailable", extra={"error_code": code})
                raise ModelUnavailableError from error
            raise
        stop_reason = response["stopReason"]
        logger.info(
            "bedrock converse",
            extra={"schema": schema_name, "stop_reason": stop_reason, "usage": response["usage"]},
        )
        if stop_reason in _BLOCKED:
            raise ModelBlockedError
        if stop_reason not in _ACCEPTED:
            raise ModelOutputError(f"unexpected stop reason {stop_reason}")
        return response


def _tool(spec: ToolSpec) -> ToolTypeDef:
    return {
        "toolSpec": {
            "name": spec.name,
            "description": spec.description,
            "inputSchema": {"json": cast(Any, spec.input_schema)},
        }
    }


def _final_text(message: MessageOutputTypeDef) -> str:
    texts = [block["text"] for block in message["content"] if "text" in block]
    if not texts:
        raise ModelOutputError("model returned no text")
    return "".join(texts)


def _parse[M: BaseModel](model: type[M], message: MessageOutputTypeDef) -> M:
    try:
        return model.model_validate_json(_final_text(message))
    except ValidationError as error:
        logger.warning(
            "model output failed validation",
            extra={
                "schema": model.__name__,
                "errors": [{"loc": e["loc"], "type": e["type"]} for e in error.errors()],
            },
        )
        raise ModelOutputError("model output failed validation") from error


class BedrockScenarioGenerator:
    def __init__(self, model: BedrockModel) -> None:
        self._model = model

    def generate(self, plan: GenerationPlan) -> GeneratedScenario:
        response = self._model.converse(
            system=GENERATION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": build_generation_prompt(plan)}]}],
            schema=generation_schema(plan.scenario_type),
            schema_name="scenario",
        )
        if response["stopReason"] != "end_turn":
            raise ModelOutputError("generation asked for a tool it was not offered")
        return _parse(GeneratedScenario, response["output"]["message"])


def _error_result(tool_use_id: str, message: str) -> ContentBlockTypeDef:
    logger.info("analyzer tool call rejected")
    return {
        "toolResult": {"toolUseId": tool_use_id, "content": [{"text": message}], "status": "error"}
    }


def _tool_result(block: ContentBlockOutputTypeDef, content: str) -> ContentBlockTypeDef:
    use = block["toolUse"]
    tool_input: object = use["input"]  # any JSON value; the stubs claim a dict
    if not isinstance(tool_input, dict):
        return _error_result(use["toolUseId"], "tool input must be an object")
    try:
        output = run_tool(use["name"], tool_input, content)
    except ToolInputError as error:
        return _error_result(use["toolUseId"], str(error))
    return {
        "toolResult": {
            "toolUseId": use["toolUseId"],
            "content": [{"json": output}],
            "status": "success",
        }
    }


class BedrockMessageAnalyzer:
    """Runs the Converse tool loop over pasted content. Never logs or stores the content."""

    def __init__(
        self, model: BedrockModel, nonce_factory: Callable[[], str] = lambda: secrets.token_hex(8)
    ) -> None:
        self._model = model
        self._nonce = nonce_factory

    def analyze(self, kind: MessageKind, content: str) -> Analysis:
        delimiter = self._nonce()
        guarded = f"<untrusted-{delimiter}>\n{content}\n</untrusted-{delimiter}>"
        messages: list[MessageTypeDef] = [
            {
                "role": "user",
                "content": [
                    {"text": analysis_instructions(kind, delimiter)},
                    {"guardContent": {"text": {"text": guarded, "qualifiers": ["guard_content"]}}},
                ],
            }
        ]
        for _ in range(MAX_ANALYZER_TURNS):
            response = self._model.converse(
                system=ANALYSIS_SYSTEM_PROMPT,
                messages=messages,
                schema=analysis_schema(),
                schema_name="analysis",
                tools=TOOL_SPECS,
            )
            message = response["output"]["message"]
            if response["stopReason"] == "end_turn":
                return _parse(Analysis, message)
            results = [_tool_result(b, content) for b in message["content"] if "toolUse" in b]
            if not results:
                raise ModelOutputError("model stopped for tool use without calling a tool")
            messages.append(cast("MessageTypeDef", message))
            messages.append({"role": "user", "content": results})
        logger.warning("analyzer hit its turn limit", extra={"turns": MAX_ANALYZER_TURNS})
        raise ModelOutputError("analyzer exceeded its turn limit")
