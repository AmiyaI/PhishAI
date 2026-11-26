"""Bedrock Converse adapter: one call per request, guardrail, schema-shaped JSON output."""

import json
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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
    InvalidModelOutputError,
    ModelOutputError,
    UpstreamError,
    UpstreamUnavailableError,
)
from phishai.domain.generation import (
    GENERATION_MAX_TOKENS,
    GENERATION_SYSTEM_PROMPT,
    GeneratedScenario,
    GenerationPlan,
    GenerationRejectedError,
    build_generation_prompt,
    build_scenario,
    correction_prompt,
    generation_schema,
    planned_register,
    schema_rejection,
)
from phishai.domain.models import Scenario, ScenarioReview
from phishai.domain.output_schema import field_names, safe_location
from phishai.domain.pretexts import Pretext
from phishai.domain.review import (
    REVIEW_MAX_TOKENS,
    REVIEW_SYSTEM_PROMPT,
    ReviewOutput,
    brief_for,
    review_prompt,
    review_schema,
    reviewed,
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
# Message of the record written for every failed model call, and for every generation whose
# output validation rejected on its last attempt. The stack counts these records with a log
# metric filter and alarms on them (infra/function-contract.json, logMetrics), so a retired,
# renamed or inaccessible model is noticed, not just a busy one, and so is a model that
# keeps answering with scenarios that cannot be shown.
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
        self.model_id = model_id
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
        except InvalidModelOutputError:
            raise  # the caller may correct it, and reports it if it cannot
        except (UpstreamError, ClientError, BotoCoreError) as error:
            self.report_failure(error, schema_name)
            raise

    def report_failure(self, error: Exception, schema_name: str) -> None:
        """One record per failure: the model id, the error type and a fixed error code.

        The code is AWS's error code, or the rejection reason for output that validation
        rejected. Fixed strings only, never the error message, which may echo content.
        """
        # A transient failure wraps the botocore error that names what happened.
        cause = error.__cause__ if isinstance(error, UpstreamUnavailableError) else error
        if cause is None:
            cause = error
        fields = {"model_id": self._model_id, "schema": schema_name, "error": type(cause).__name__}
        if isinstance(cause, ClientError):
            fields["error_code"] = cause.response.get("Error", {}).get("Code", "")
        if isinstance(cause, GenerationRejectedError):
            fields["error_code"] = cause.code
        if isinstance(cause, InvalidModelOutputError):
            fields["error_code"] = "schema_invalid"
        logger.error(UPSTREAM_MODEL_FAILURE, extra=fields)


def _final_text(message: MessageOutputTypeDef) -> str:
    texts = [block["text"] for block in message["content"] if "text" in block]
    if not texts:
        raise ModelOutputError("model returned no text")
    return "".join(texts)


def _parse[M: BaseModel](model: type[M], message: MessageOutputTypeDef) -> M:
    """The output as the result model. JSON that breaks the schema is an
    InvalidModelOutputError, which a caller can correct; text that is not JSON at all is a
    plain ModelOutputError (structured output never produces it unless decoding broke)."""
    text = _final_text(message)
    try:
        return model.model_validate_json(text)
    except ValidationError as error:
        # Locations name only fields of `model`: an extra key is the model's own text.
        known = field_names(model)
        problems = tuple((safe_location(e["loc"], known), e["type"]) for e in error.errors())
        logger.warning(
            "model output failed validation",
            extra={
                "schema": model.__name__,
                "errors": [{"loc": loc, "type": rule} for loc, rule in problems],
            },
        )
        if any(rule == "json_invalid" for _, rule in problems):
            raise ModelOutputError("model output is not JSON") from error
        raise InvalidModelOutputError(text, problems) from error


@dataclass(frozen=True, slots=True)
class Regeneration:
    """One corrected retry of output that domain validation rejected.

    `model` must make a single attempt per call (no SDK retries), so the retry's worst case
    is one connect plus one read timeout. It is only started while at most
    `latest_start_seconds` have passed since the first call began, which keeps both calls
    together inside the upstream time budget (see phishai.wiring).
    """

    model: BedrockModel
    latest_start_seconds: float
    monotonic: Callable[[], float] = time.monotonic


class _Unusable(Exception):  # noqa: N818 (internal signal, never raised out of the adapter)
    """One attempt's output that cannot be shown, with the text to send back."""

    def __init__(self, rejection: GenerationRejectedError, output: str) -> None:
        super().__init__(rejection.code)
        self.rejection, self.output = rejection, output


class BedrockScenarioGenerator:
    """Generates a scenario for a plan and validates it against the plan.

    Output that fails validation, the schema or the domain's content rules, is sent back
    once with the reason, as a follow-up turn, when a Regeneration is configured and there
    is time left. Both calls are covered by the one quota unit the caller charged. Output
    that is still unusable on the last attempt is a model failure like any other and is
    reported for the alarm.
    """

    def __init__(self, model: BedrockModel, regeneration: Regeneration | None = None) -> None:
        self._model = model
        self._regeneration = regeneration

    def _attempt(
        self,
        model: BedrockModel,
        plan: GenerationPlan,
        messages: list[MessageTypeDef],
        scenario_id: str,
    ) -> Scenario:
        try:
            generated = model.converse(
                system=GENERATION_SYSTEM_PROMPT,
                messages=messages,
                schema=generation_schema(plan.scenario_type, planned_register(plan)),
                schema_name="scenario",
                max_tokens=GENERATION_MAX_TOKENS,
                result=GeneratedScenario,
            )
        except InvalidModelOutputError as error:
            rejection = schema_rejection(plan.scenario_type, error.problems)
            raise _Unusable(rejection, error.output) from error
        try:
            return build_scenario(generated, plan, scenario_id)
        except GenerationRejectedError as error:
            raise _Unusable(error, generated.model_dump_json(exclude_none=True)) from error

    def generate(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        retry = self._regeneration
        return self._generate(plan, scenario_id, retry.monotonic() if retry else 0.0)

    def generate_reviewed(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        """A scenario for the shared pool: generated as `generate` does, then judged by the
        publish review (phishai.domain.review) in the same time budget and under the same
        quota unit. The review starts only while a regeneration still could (it is one
        call of the same worst case), so every call of a fill ends within the upstream
        budget; when it cannot start, or it refuses the scenario, or its reply is
        unusable, the fill fails closed with ModelOutputError and nothing is published."""
        retry = self._regeneration
        started = retry.monotonic() if retry else 0.0
        scenario = self._generate(plan, scenario_id, started)
        model = self._model
        if retry is not None:
            elapsed = retry.monotonic() - started
            if elapsed > retry.latest_start_seconds:
                logger.warning("no time to review", extra={"elapsed_seconds": elapsed})
                raise ModelOutputError("no time left to review the scenario")
            model = retry.model
        review = self._review(model, scenario, plan.pretext)
        if review.rejected is not None:
            logger.warning(
                "generated scenario refused by review", extra={"reason": review.rejected}
            )
            model.report_failure(GenerationRejectedError(review.rejected, ""), "review")
            raise ModelOutputError("the publish review refused the scenario")
        return scenario.model_copy(update={"review": review})

    def review(self, scenario: Scenario, pretext: Pretext) -> ScenarioReview:
        """The publish review of a stored scenario of this entry, passed or not (the owner's
        capped run stores it either way). One paid call; output that breaks the schema
        raises ModelOutputError (fail closed: the item stays unverified)."""
        return self._review(self._model, scenario, pretext)

    @staticmethod
    def _review(model: BedrockModel, scenario: Scenario, pretext: Pretext) -> ScenarioReview:
        prompt = review_prompt(scenario, brief_for(scenario, pretext))
        try:
            output = model.converse(
                system=REVIEW_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                schema=review_schema(scenario.answer),
                schema_name="review",
                max_tokens=REVIEW_MAX_TOKENS,
                result=ReviewOutput,
            )
        except InvalidModelOutputError as error:
            model.report_failure(error, "review")
            raise
        return reviewed(scenario, output, model_id=model.model_id)

    def _generate(self, plan: GenerationPlan, scenario_id: str, started: float) -> Scenario:
        retry = self._regeneration
        messages: list[MessageTypeDef] = [
            {"role": "user", "content": [{"text": build_generation_prompt(plan)}]}
        ]
        try:
            return self._attempt(self._model, plan, messages, scenario_id)
        except _Unusable as unusable:
            error = unusable.rejection
            _log_rejection(error, attempt=1)
            if retry is None:
                self._model.report_failure(error, "scenario")
                raise ModelOutputError("generated scenario failed validation") from error
            elapsed = retry.monotonic() - started
            if elapsed > retry.latest_start_seconds:
                logger.warning("no time to regenerate", extra={"elapsed_seconds": elapsed})
                self._model.report_failure(error, "scenario")
                raise ModelOutputError("generated scenario failed validation") from error
            messages += [
                {"role": "assistant", "content": [{"text": unusable.output}]},
                {"role": "user", "content": [{"text": correction_prompt(error)}]},
            ]
        try:
            return self._attempt(retry.model, plan, messages, scenario_id)
        except _Unusable as unusable:
            error = unusable.rejection
            _log_rejection(error, attempt=2)
            retry.model.report_failure(error, "scenario")
            raise ModelOutputError("regenerated scenario failed validation") from error


def _log_rejection(error: GenerationRejectedError, attempt: int) -> None:
    # The code is a fixed identifier; the message is not logged.
    logger.warning("generated scenario rejected", extra={"reason": error.code, "attempt": attempt})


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
        try:
            return self._analyze(kind, guarded, delimiter, checks)
        except InvalidModelOutputError as error:
            # One call per analysis: invalid output is final, and a failure for the alarm.
            self._model.report_failure(error, "analysis")
            raise

    def _analyze(
        self, kind: MessageKind, guarded: str, delimiter: str, checks: CheckReport
    ) -> Analysis:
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
                        {"text": check_results_text(checks.for_model())},
                    ],
                }
            ],
            schema=analysis_schema(),
            schema_name="analysis",
            max_tokens=ANALYSIS_MAX_TOKENS,
            result=Analysis,
        )
