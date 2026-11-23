"""What progression needs to know about a training item, independent of how it is stored.

A pool item is a scenario described abstractly: its id, channel, answer, difficulty tier and
red flag categories. For a phishing item the categories are its red flags; for a legitimate
item they are the warning signs it resembles without being one (an urgent but genuine
notice), which is what makes a legitimate item hard. Rounds, the skill estimate,
achievements and assessments all work on these, never on the scenario text.
"""

from typing import Annotated

from pydantic import Field

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict

MIN_TIER = 1
MAX_TIER = 3
TIERS: tuple[int, ...] = tuple(range(MIN_TIER, MAX_TIER + 1))

Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER)]

# Scenario difficulty (1 to 5, phishai.domain.difficulty) folded into the three tiers that
# progression rewards and selects by: the two easiest levels, the middle one, the two hardest.
_TIER_OF_DIFFICULTY = {1: 1, 2: 1, 3: 2, 4: 3, 5: 3}


def tier_for_difficulty(difficulty: int) -> int:
    """The progression tier of a scenario difficulty from 1 to 5."""
    if difficulty not in _TIER_OF_DIFFICULTY:
        raise ValueError("difficulty must be between 1 and 5")
    return _TIER_OF_DIFFICULTY[difficulty]


class PoolItem(DomainModel):
    id: Text
    channel: ScenarioType
    answer: Verdict
    tier: Tier
    categories: tuple[IndicatorCategory, ...] = ()


class AnsweredItem(DomainModel):
    """One graded answer. `too_fast` comes from the XP rules (phishai.domain.progression.xp)."""

    item: PoolItem
    verdict: Verdict
    too_fast: bool = False

    @property
    def correct(self) -> bool:
        return self.verdict is self.item.answer

    @property
    def credited(self) -> bool:
        """Correct and answered at a plausible speed: what XP bonuses and achievements count."""
        return self.correct and not self.too_fast

    @property
    def false_alarm(self) -> bool:
        return self.item.answer is Verdict.LEGITIMATE and self.verdict is Verdict.PHISHING
