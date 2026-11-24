"""What the API returns for rounds and reviews (contract: Round, RoundAnswerResult,
ReviewItem, ReviewResult). An item's answer appears only in a result, after grading."""

from enum import StrEnum
from typing import Self

from phishai.domain.analysis import Analysis
from phishai.domain.grading import grade
from phishai.domain.models import (
    DomainModel,
    RedFlag,
    Scenario,
    ScenarioView,
    Text,
    Verdict,
)
from phishai.domain.progression.days import Instant
from phishai.domain.progression.items import Count
from phishai.domain.progression.learner import AnalysisAward, RoundSummary


class GradedView(DomainModel):
    """A graded verdict with the XP it earned (RoundAnswerResult, ReviewResult)."""

    verdict: Verdict
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
    xp_awarded: Count

    @classmethod
    def of(cls, scenario: Scenario, verdict: Verdict, xp: int) -> Self:
        graded = grade(scenario, verdict)
        return cls(
            verdict=graded.verdict,
            correct=graded.correct,
            answer=graded.answer,
            red_flags=graded.red_flags,
            explanation=graded.explanation,
            xp_awarded=xp,
        )


class RoundItemView(DomainModel):
    scenario: ScenarioView
    result: GradedView | None = None


class RoundState(StrEnum):
    OPEN = "open"  # answers are accepted
    EXPIRED = "expired"  # still the learner's open round, but past expiresAt: answers refused
    CLOSED = "closed"


class RoundView(DomainModel):
    id: Text
    status: RoundState
    opened_at: Instant
    expires_at: Instant
    time_zone: Text
    items: tuple[RoundItemView, ...]


class RoundStartView(DomainModel):
    round: RoundView
    closed_round: RoundSummary | None = None


class ReviewItemView(DomainModel):
    scenario: ScenarioView
    missed_at: Instant


class PoolFillView(DomainModel):
    items_needed: Count


class AnalysisResult(Analysis):
    """The analysis response: the model's analysis (parsed as Analysis, which has no room
    for anything else) and the XP the service recorded for it, or None when storage stayed
    busy and the award was not recorded."""

    progression: AnalysisAward | None = None
