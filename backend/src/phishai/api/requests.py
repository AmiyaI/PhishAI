"""Request bodies and parameters, validated exactly as the contract defines them."""

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from phishai.api.problems import ProblemCode, ProblemError
from phishai.domain.analysis import MessageKind
from phishai.domain.models import ScenarioType, Verdict

SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
MAX_ANALYSIS_CHARS = 20_000
# The contract's pattern for analyzer content: at least one non whitespace character.
ANALYSIS_CONTENT_PATTERN = r"\S"
_MAX_REPORTED_ERRORS = 5


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GenerateRequest(_Request):
    type: ScenarioType


class AttemptRequest(_Request):
    verdict: Verdict


class AnalyzeRequest(_Request):
    kind: MessageKind
    content: Annotated[
        str,
        StringConstraints(
            min_length=1, max_length=MAX_ANALYSIS_CHARS, pattern=ANALYSIS_CONTENT_PATTERN
        ),
    ]


def parse_body[M: _Request](model: type[M], raw: str | None) -> M:
    """Validate a JSON body. Error details name fields and rules, never submitted values."""
    if not raw:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
    try:
        return model.model_validate_json(raw)
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(p) for p in e['loc']) or 'body'}: {e['msg']}"
            for e in error.errors(include_input=False, include_url=False)
        ]
        detail = "; ".join(problems[:_MAX_REPORTED_ERRORS])
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR, f"Invalid request body. {detail}"
        ) from None


def parse_scenario_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "scenarioId is not a valid scenario id.")
    return value


def parse_scenario_type(value: str | None) -> ScenarioType:
    allowed = [t.value for t in ScenarioType]
    if value not in allowed:
        raise ProblemError(
            ProblemCode.VALIDATION_ERROR,
            f"Query parameter type must be one of {', '.join(allowed)}.",
        )
    return ScenarioType(value)
