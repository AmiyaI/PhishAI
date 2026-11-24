"""The schema sent to the model is never looser than the validation of its reply, unless
it says so (tests/schema_rules.py: schema_gaps). The live evaluation of PR 17 failed web
pages whose submitLabel was empty: the model's schema allowed it, validation did not."""

import pytest

from phishai.domain.analysis import Analysis, analysis_schema
from phishai.domain.generation import (
    OPTIONAL_CONTENT_FIELDS,
    GeneratedScenario,
    generation_schema,
)
from phishai.domain.models import ScenarioType
from tests.schema_rules import schema_gaps

_VALIDATOR = GeneratedScenario.model_json_schema(by_alias=True)


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_the_generation_schema_states_every_rule_validation_enforces(
    channel: ScenarioType,
) -> None:
    gaps = schema_gaps(
        generation_schema(channel), _VALIDATOR, empty_means_absent=OPTIONAL_CONTENT_FIELDS
    )
    assert gaps == [], gaps


def test_the_analysis_schema_states_every_rule_validation_enforces() -> None:
    gaps = schema_gaps(analysis_schema(), Analysis.model_json_schema(by_alias=True))
    assert gaps == [], gaps


def test_the_walk_finds_a_gap() -> None:
    """The guard itself: an unstated non-empty rule and an unknown enum value are gaps."""
    loose = generation_schema(ScenarioType.WEB)
    loose["properties"]["content"]["properties"]["submitLabel"] = {"type": "string"}
    loose["properties"]["redFlags"]["items"]["properties"]["category"]["enum"].append("other")
    gaps = schema_gaps(loose, _VALIDATOR, empty_means_absent=OPTIONAL_CONTENT_FIELDS)
    assert any(g.startswith("content.submitLabel: must be non-empty") for g in gaps), gaps
    assert any("redFlags[].category" in g and "other" in g for g in gaps), gaps
