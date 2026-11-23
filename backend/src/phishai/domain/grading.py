"""Grading a learner's verdict. Pure and deterministic; never calls a model."""

from pydantic import AwareDatetime

from phishai.domain.models import AttemptResult, DomainModel, Scenario, ScenarioType, Verdict


class Attempt(DomainModel):
    """The first verdict a learner submitted for one of their scenarios."""

    scenario_id: str
    type: ScenarioType
    verdict: Verdict
    correct: bool
    attempted_at: AwareDatetime


def grade(scenario: Scenario, verdict: Verdict) -> AttemptResult:
    """Grade one verdict. The result echoes that verdict, so callers pass the recorded one."""
    return AttemptResult(
        verdict=verdict,
        correct=verdict is scenario.answer,
        answer=scenario.answer,
        red_flags=scenario.red_flags,
        explanation=scenario.explanation,
    )
