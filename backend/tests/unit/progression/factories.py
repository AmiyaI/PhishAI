"""Small builders shared by the progression tests."""

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import AnsweredItem, PoolItem

PHISHING = Verdict.PHISHING
LEGITIMATE = Verdict.LEGITIMATE


def other(verdict: Verdict) -> Verdict:
    return LEGITIMATE if verdict is PHISHING else PHISHING


def item(
    item_id: str = "s1",
    *,
    answer: Verdict = PHISHING,
    channel: ScenarioType = ScenarioType.EMAIL,
    tier: int = 1,
    categories: tuple[IndicatorCategory, ...] = (),
) -> PoolItem:
    return PoolItem(id=item_id, channel=channel, answer=answer, tier=tier, categories=categories)


def answered(
    answer: Verdict,
    *,
    correct: bool = True,
    tier: int = 1,
    channel: ScenarioType = ScenarioType.EMAIL,
    categories: tuple[IndicatorCategory, ...] = (),
    too_fast: bool = False,
    item_id: str = "s1",
) -> AnsweredItem:
    pool_item = item(item_id, answer=answer, channel=channel, tier=tier, categories=categories)
    verdict = answer if correct else other(answer)
    return AnsweredItem(item=pool_item, verdict=verdict, too_fast=too_fast)


def round_of(phishing: tuple[bool, ...], legitimate: tuple[bool, ...]) -> list[AnsweredItem]:
    """A round with one answer per flag: True when that item was answered correctly."""
    return [answered(PHISHING, correct=c, item_id=f"p{i}") for i, c in enumerate(phishing)] + [
        answered(LEGITIMATE, correct=c, item_id=f"l{i}") for i, c in enumerate(legitimate)
    ]
