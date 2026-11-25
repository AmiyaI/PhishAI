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
measured. Speed is never judged (a quick expert is not penalised); the time is kept for
feedback and validated here, so a negative, infinite or NaN time is refused.
"""

from collections.abc import Collection, Sequence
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


class AnsweredItem(DomainModel):
    """One served item as it stood when its round closed."""

    item: PoolItem
    fresh: bool  # never served to this learner before, by scenario or by template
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
    def false_alarm(self) -> bool:
        return self.item.answer is Verdict.LEGITIMATE and self.verdict is Verdict.PHISHING


def new_to_learner(
    pool: Sequence[PoolItem], seen_ids: Collection[str], seen_templates: Collection[str]
) -> tuple[PoolItem, ...]:
    """The practice items this learner may be served as new: never served to them by
    scenario or by template. Every path that picks an item for a learner (rounds, fix-it
    checks and the items held for them, practice status, fills) reads new items through
    this one function, so a rule about what may be served changes in one place."""
    return tuple(
        i
        for i in pool
        if i.use is ItemUse.PRACTICE
        and i.id not in seen_ids
        and i.template_id not in seen_templates
    )
