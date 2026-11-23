"""Grading a learner's verdict. Pure and deterministic; never calls a model."""

from phishai.domain.models import AttemptResult, Scenario, Verdict


def grade(scenario: Scenario, verdict: Verdict) -> AttemptResult:
    return AttemptResult(
        correct=verdict is scenario.answer,
        answer=scenario.answer,
        red_flags=scenario.red_flags,
        explanation=scenario.explanation,
    )
