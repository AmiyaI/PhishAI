"""Bedrock Converse adapter: one call per request, guardrail, schema-shaped JSON output."""

import json
import secrets
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ValidationError

from phishai.adapters.upstream import upstream_call
from phishai.domain.analysis import (
    ANALYSIS_MAX_TOKENS,
    ANALYSIS_SYSTEM_PROMPT,
    Analysis,
    MessageKind,
    analysis_instructions,
    analysis_schema,
    check_results_text,
)
from phishai.domain.analyzer.checks import CheckReport
from phishai.domain.errors import (
    ContentBlockedError,
    ModelOutputError,
    UpstreamError,
    UpstreamUnavailableError,
)
from phishai.domain.generation import (
    GENERATION_MAX_TOKENS,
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
        ConverseRequestTypeDef,
        MessageOutputTypeDef,
        MessageTypeDef,
    )

# Bedrock reports a failure inside the model run itself with this code; it is not ours.
_MODEL_FAULTS = frozenset(
    {"ModelErrorException", "ModelNotReadyException", "ModelTimeoutException"}
)
_BLOCKED = frozenset({"guardrail_intervened", "content_filtered"})
# Message of the record written for every failed model call. The stack counts these records
# with a log metric filter and alarms on them (infra/function-contract.json, logMetrics), so
# a retired, renamed or inaccessible model is noticed, not just a busy one.
UPSTREAM_MODEL_FAILURE = "upstream model failure"


class BedrockModel:
    """One configured model behind a guardrail, always asked for schema-shaped JSON."""

    def __init__(
        self,
        client: BedrockRuntimeClient,
        model_id: str,
        guardrail_id: str,
        guardrail_version: str,
    ) -> None:
        self._client = client
        self._model_id = model_id
        self._guardrail = {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": guardrail_version,
        }

    def converse[M: BaseModel](
        self,
        *,
        system: str,
        messages: Sequence[MessageTypeDef],
        schema: Mapping[str, Any],
        schema_name: str,
        max_tokens: int,
        result: type[M],
    ) -> M:
        """Exactly one Converse call. No tools are offered, so the model can only answer."""
        request: ConverseRequestTypeDef = {
            "modelId": self._model_id,
            "system": [{"text": system}],
            "messages": list(messages),
            "inferenceConfig": {"maxTokens": max_tokens},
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
        try:
            with upstream_call("bedrock", also_unavailable=_MODEL_FAULTS):
                response = self._client.converse(**request)
            stop_reason = response["stopReason"]
            logger.info(
                "bedrock converse",
                extra={
                    "schema": schema_name,
                    "stop_reason": stop_reason,
                    "usage": response["usage"],
                },
            )
            if stop_reason in _BLOCKED:
                raise ContentBlockedError
            if stop_reason != "end_turn":
                raise ModelOutputError(f"unexpected stop reason {stop_reason}")
            return _parse(result, response["output"]["message"])
        except (UpstreamError, ClientError, BotoCoreError) as error:
            self._report_failure(error, schema_name)
            raise

    def _report_failure(self, error: Exception, schema_name: str) -> None:
        """One record per failed call: the model id, the error type and AWS's error code.

        Fixed strings only, never the error message, which may echo request content.
        """
        # A transient failure wraps the botocore error that names what happened.
        cause = error.__cause__ if isinstance(error, UpstreamUnavailableError) else error
        if cause is None:
            cause = error
        fields = {"model_id": self._model_id, "schema": schema_name, "error": type(cause).__name__}
        if isinstance(cause, ClientError):
            fields["error_code"] = cause.response.get("Error", {}).get("Code", "")
        logger.error(UPSTREAM_MODEL_FAILURE, extra=fields)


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
        return self._model.converse(
            system=GENERATION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": build_generation_prompt(plan)}]}],
            schema=generation_schema(plan.scenario_type),
            schema_name="scenario",
            max_tokens=GENERATION_MAX_TOKENS,
            result=GeneratedScenario,
        )


class BedrockMessageAnalyzer:
    """Explains a pasted message and its check results. Never logs or stores the content."""

    def __init__(
        self, model: BedrockModel, nonce_factory: Callable[[], str] = lambda: secrets.token_hex(8)
    ) -> None:
        self._model = model
        self._nonce = nonce_factory

    def analyze(self, kind: MessageKind, content: str, checks: CheckReport) -> Analysis:
        delimiter = self._nonce()
        guarded = f"<untrusted-{delimiter}>\n{content}\n</untrusted-{delimiter}>"
        return self._model.converse(
            system=ANALYSIS_SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"text": analysis_instructions(kind, delimiter)},
                        # Only guardContent is evaluated by the guardrail as user input.
                        {
                            "guardContent": {
                                "text": {"text": guarded, "qualifiers": ["guard_content"]}
                            }
                        },
                        {"text": check_results_text(checks.model_dump_json())},
                    ],
                }
            ],
            schema=analysis_schema(),
            schema_name="analysis",
            max_tokens=ANALYSIS_MAX_TOKENS,
            result=Analysis,
        )
