"""What progression knows about a training item and an answer to it, independent of storage.

A pool item is a scenario described abstractly: its id, the template it was generated from,
its channel, answer, difficulty tier, red flag categories and whether it is reserved for
assessments. For a phishing item the categories are its red flags; for a legitimate item
they are the warning signs it resembles without being one (an urgent but genuine notice),
which is what makes a legitimate item hard. Rounds, the skill estimate, achievements and
assessments all work on these, never on the scenario text.

An answered item carries everything the rules need to judge it: whether it was fresh (the
learner had never been served this scenario or any scenario of its template), the verdict
(or none, when the round closed before it was answered) and the answer time the server
measured, which is validated here: a negative, infinite or NaN time is refused, never paid.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict

MIN_TIER = 1
MAX_TIER = 3
TIERS: tuple[int, ...] = tuple(range(MIN_TIER, MAX_TIER + 1))

Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER)]
Count = Annotated[int, Field(ge=0)]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]

# Scenario difficulty (1 to 5, phishai.domain.difficulty) folded into the three tiers that
# progression rewards and selects by: the two easiest levels, the middle one, the two hardest.
_TIER_OF_DIFFICULTY = {1: 1, 2: 1, 3: 2, 4: 3, 5: 3}


def tier_for_difficulty(difficulty: int) -> int:
    """The progression tier of a scenario difficulty from 1 to 5."""
    if difficulty not in _TIER_OF_DIFFICULTY:
        raise ValueError("difficulty must be between 1 and 5")
    return _TIER_OF_DIFFICULTY[difficulty]


class ItemUse(StrEnum):
    """Practice items are served in rounds, with instant feedback that reveals the answer.
    Assessment items are kept apart and only ever appear on certificate forms, so no
    learner can have met an assessment item, or its template, in practice."""

    PRACTICE = "practice"
    ASSESSMENT = "assessment"


class PoolItem(DomainModel):
    id: Text
    template_id: Text
    channel: ScenarioType
    answer: Verdict
    tier: Tier
    categories: tuple[IndicatorCategory, ...] = ()
    use: ItemUse = ItemUse.PRACTICE


@dataclass(frozen=True, slots=True)
class AnswerTimeRules:
    # Answers faster than reading allows earn nothing and count as not credited. The time
    # required is the content length at 100 characters a second (about 1,000 words a
    # minute, four times the average adult silent reading speed of about 240 and beyond
    # skimming, so no one who read the item is caught), never under 2 seconds (seeing the
    # item and pressing a button) and never over 8 (an expert can spot a lookalike sender
    # without reading a long body). Measured by the server, from serving the item to
    # receiving the answer.
    chars_per_second: int = 100
    floor_seconds: float = 2.0
    ceiling_seconds: float = 8.0

    def __post_init__(self) -> None:
        if self.chars_per_second < 1:
            raise ValueError("the reading speed is at least 1 character a second")
        if not 0 < self.floor_seconds <= self.ceiling_seconds:
            raise ValueError("the answer time floor is positive and at most the ceiling")


DEFAULT_ANSWER_TIME_RULES = AnswerTimeRules()


def required_answer_seconds(
    content_chars: int, rules: AnswerTimeRules = DEFAULT_ANSWER_TIME_RULES
) -> float:
    """The shortest plausible answer time for content of this many characters."""
    if content_chars < 0:
        raise ValueError("content length cannot be negative")
    reading = content_chars / rules.chars_per_second
    return min(rules.ceiling_seconds, max(rules.floor_seconds, reading))


class AnsweredItem(DomainModel):
    """One served item as it stood when its round closed."""

    item: PoolItem
    fresh: bool  # never served to this learner before, by scenario or by template
    content_chars: Count  # the length the reading time is judged against
    verdict: Verdict | None = None  # None: not answered before the round closed
    seconds_taken: Seconds | None = None  # set exactly when answered

    @model_validator(mode="after")
    def _timed_when_answered(self) -> Self:
        if (self.verdict is None) != (self.seconds_taken is None):
            raise ValueError("an answer has a time exactly when it has a verdict")
        return self

    @property
    def answered(self) -> bool:
        return self.verdict is not None

    @property
    def correct(self) -> bool:
        return self.verdict is self.item.answer

    @property
    def too_fast(self) -> bool:
        return self.seconds_taken is not None and self.seconds_taken < required_answer_seconds(
            self.content_chars
        )

    @property
    def credited(self) -> bool:
        """Correct and answered at a plausible speed. Freshness is the caller's to check."""
        return self.correct and not self.too_fast

    @property
    def false_alarm(self) -> bool:
        return self.item.answer is Verdict.LEGITIMATE and self.verdict is Verdict.PHISHING
