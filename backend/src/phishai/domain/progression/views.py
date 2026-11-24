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
from phishai.domain.progression.learner import AnalysisAward, Progression, RoundSummary
from phishai.domain.progression.levels import LevelProgress, level_progress, levels_gained


class XpChange(DomainModel):
    """A request's XP as the learner sees it: their level after it, and the levels it
    reached (empty when none, or for a repeat that earned nothing)."""

    level: LevelProgress
    levels_gained: tuple[int, ...]

    @classmethod
    def of(cls, before_xp: int, after_xp: int) -> Self:
        return cls(level=level_progress(after_xp), levels_gained=levels_gained(before_xp, after_xp))


class GradedView(DomainModel):
    """A graded verdict with the XP it earned (RoundAnswerResult, ReviewResult), and the
    level change when it answers the request that paid it (absent on a round's items)."""

    verdict: Verdict
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
    xp_awarded: Count
    level: LevelProgress | None = None
    levels_gained: tuple[int, ...] | None = None

    @classmethod
    def of(
        cls, scenario: Scenario, verdict: Verdict, xp: int, change: XpChange | None = None
    ) -> Self:
        graded = grade(scenario, verdict)
        return cls(
            verdict=graded.verdict,
            correct=graded.correct,
            answer=graded.answer,
            red_flags=graded.red_flags,
            explanation=graded.explanation,
            xp_awarded=xp,
            level=change.level if change else None,
            levels_gained=change.levels_gained if change else None,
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


class PracticeStatus(StrEnum):
    READY = "ready"  # startRound serves a round now
    PREPARING = "preparing"  # items_needed new scenarios first (addPracticePoolItem)
    OUT_OF_PRACTICE = "out_of_practice"  # nothing new can be made for a class a round needs


class PracticeView(DomainModel):
    """Whether the learner can start a round that counts, in aggregate counts only."""

    status: PracticeStatus
    items_needed: Count
    fills_available: Count
    fresh_rounds_left: Count


class OpenRoundView(DomainModel):
    """The learner's open round without its items (getCurrentRound has them)."""

    id: Text
    status: RoundState
    opened_at: Instant
    expires_at: Instant
    item_count: Count
    answered: Count


class ProgressionView(Progression):
    """getProgression: the progress page, whether a round can start, and the open round."""

    practice: PracticeView
    open_round: OpenRoundView | None = None


class AnalysisResult(Analysis):
    """The analysis response: the model's analysis (parsed as Analysis, which has no room
    for anything else) and the XP the service recorded for it, or None when storage stayed
    busy and the award was not recorded."""

    progression: AnalysisAward | None = None
