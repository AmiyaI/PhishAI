"""The learner profile: running aggregates updated on every graded attempt."""

from typing import Annotated, Self

from pydantic import AwareDatetime, Field, model_validator

from phishai.domain.difficulty import INITIAL_DIFFICULTY, next_difficulty
from phishai.domain.models import (
    RETIRED_CATEGORIES,
    Difficulty,
    DomainModel,
    IndicatorCategory,
    Scenario,
    ScenarioType,
)

MAX_RECENT = 20

Count = Annotated[int, Field(ge=0)]


class TypeProgress(DomainModel):
    attempts: Count = 0
    correct: Count = 0
    difficulty: Difficulty = INITIAL_DIFFICULTY
    window: tuple[bool, ...] = ()


class IndicatorStats(DomainModel):
    seen: Count = 0
    missed: Count = 0


class AttemptRecord(DomainModel):
    scenario_id: str
    type: ScenarioType
    correct: bool
    attempted_at: AwareDatetime


def _empty_by_type() -> dict[ScenarioType, TypeProgress]:
    return {t: TypeProgress() for t in ScenarioType}


class LearnerProfile(DomainModel):
    version: Count = 0
    total_attempts: Count = 0
    correct_attempts: Count = 0
    current_streak: Count = 0
    by_type: dict[ScenarioType, TypeProgress] = Field(default_factory=_empty_by_type)
    indicators: dict[IndicatorCategory, IndicatorStats] = Field(default_factory=dict)
    recent: tuple[AttemptRecord, ...] = Field(default=(), max_length=MAX_RECENT)

    @model_validator(mode="after")
    def _all_types(self) -> Self:
        if set(self.by_type) != set(ScenarioType):
            raise ValueError("a profile tracks every scenario type")
        return self


class TypeStats(DomainModel):
    attempts: int
    correct: int
    difficulty: Difficulty


class ByType(DomainModel):
    email: TypeStats
    voice: TypeStats
    web: TypeStats


class IndicatorProgress(DomainModel):
    category: IndicatorCategory
    missed: int
    seen: int


class Progress(DomainModel):
    total_attempts: int
    correct_attempts: int
    current_streak: int
    by_type: ByType
    weakest_indicators: tuple[IndicatorProgress, ...]
    recent: tuple[AttemptRecord, ...]


def apply_attempt(
    profile: LearnerProfile, scenario: Scenario, *, correct: bool, attempted_at: AwareDatetime
) -> LearnerProfile:
    """Return the profile after one graded attempt, with its version advanced by one."""
    current = profile.by_type[scenario.type]
    difficulty, window = next_difficulty(current.difficulty, current.window, correct=correct)
    by_type = dict(profile.by_type)
    by_type[scenario.type] = TypeProgress(
        attempts=current.attempts + 1,
        correct=current.correct + int(correct),
        difficulty=difficulty,
        window=window,
    )
    indicators = dict(profile.indicators)
    for category in {flag.category for flag in scenario.red_flags}:
        stats = indicators.get(category, IndicatorStats())
        indicators[category] = IndicatorStats(
            seen=stats.seen + 1, missed=stats.missed + int(not correct)
        )
    record = AttemptRecord.model_validate(
        {
            "scenario_id": scenario.id,
            "type": scenario.type,
            "correct": correct,
            "attempted_at": attempted_at,
        }
    )
    return LearnerProfile(
        version=profile.version + 1,
        total_attempts=profile.total_attempts + 1,
        correct_attempts=profile.correct_attempts + int(correct),
        current_streak=profile.current_streak + 1 if correct else 0,
        by_type=by_type,
        indicators=indicators,
        recent=(record, *profile.recent)[:MAX_RECENT],
    )


def _type_stats(progress: TypeProgress) -> TypeStats:
    return TypeStats(
        attempts=progress.attempts, correct=progress.correct, difficulty=progress.difficulty
    )


def to_progress(profile: LearnerProfile) -> Progress:
    """Project the profile onto the contract's Progress shape."""
    order = list(IndicatorCategory)
    # A retired category stays in the stored statistics but is no current weakness: it is
    # no longer taught, so a learner could never improve on it.
    missed = [
        (c, s)
        for c, s in profile.indicators.items()
        if s.missed > 0 and c not in RETIRED_CATEGORIES
    ]
    missed.sort(key=lambda i: (-i[1].missed, -i[1].missed / i[1].seen, order.index(i[0])))
    return Progress(
        total_attempts=profile.total_attempts,
        correct_attempts=profile.correct_attempts,
        current_streak=profile.current_streak,
        by_type=ByType(
            email=_type_stats(profile.by_type[ScenarioType.EMAIL]),
            voice=_type_stats(profile.by_type[ScenarioType.VOICE]),
            web=_type_stats(profile.by_type[ScenarioType.WEB]),
        ),
        weakest_indicators=tuple(
            IndicatorProgress(category=c, missed=s.missed, seen=s.seen) for c, s in missed
        ),
        recent=profile.recent,
    )
