"""Small builders shared by the progression tests."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.days import utc
from phishai.domain.progression.items import AnsweredItem, ItemUse, PoolItem
from phishai.domain.progression.rounds import ClosedRound
from phishai.domain.progression.standing import current_premise, template_companies
from phishai.domain.review import REVIEW_RUBRIC

PHISHING = Verdict.PHISHING
LEGITIMATE = Verdict.LEGITIMATE
T0 = datetime(2026, 11, 23, 12, tzinfo=UTC)
SLOW = 30.0  # seconds taken to answer
ROUND_MINUTES = 30


def other(verdict: Verdict) -> Verdict:
    return LEGITIMATE if verdict is PHISHING else PHISHING


def item(
    item_id: str = "s1",
    *,
    answer: Verdict = PHISHING,
    channel: ScenarioType = ScenarioType.EMAIL,
    tier: int = 1,
    categories: tuple[IndicatorCategory, ...] = (),
    template: str | None = None,
    use: ItemUse = ItemUse.PRACTICE,
    organization: str | None = None,
) -> PoolItem:
    """A descriptor as a fill writes it: judged under the content rules in force, reviewed
    under the rubric in force, written
    from its entry as the library states it now, and for a library template with no company
    given, about the first company its entry admits (standing.item_state). With no template
    given, its template names no library entry, which item_state withdraws: an item that
    must be live is given a library template (tests.pool_templates)."""
    template_id = template or f"t-{item_id}"
    if organization is None:
        admitted = template_companies(answer, channel).get(template_id)
        organization = min(admitted) if admitted else None
    return PoolItem(
        id=item_id,
        template_id=template_id,
        channel=channel,
        answer=answer,
        tier=tier,
        categories=categories,
        use=use,
        organization=organization,
        checked=CONTENT_RULES,
        premise=current_premise(template_id),
        reviewed=REVIEW_RUBRIC,  # a fill's item passed its publish review
    )


def answered(
    answer: Verdict,
    *,
    correct: bool = True,
    tier: int = 1,
    channel: ScenarioType = ScenarioType.EMAIL,
    categories: tuple[IndicatorCategory, ...] = (),
    item_id: str = "s1",
    fresh: bool = True,
    unanswered: bool = False,
) -> AnsweredItem:
    pool_item = item(item_id, answer=answer, channel=channel, tier=tier, categories=categories)
    if unanswered:
        return AnsweredItem(item=pool_item, fresh=fresh)
    return AnsweredItem(
        item=pool_item,
        fresh=fresh,
        verdict=answer if correct else other(answer),
        seconds_taken=SLOW,
    )


def closed(
    answers: Sequence[AnsweredItem], *, at: datetime = T0, minutes: float = 5
) -> ClosedRound:
    """A round of these answers that closed at `at`, `minutes` elapsed after it opened."""
    closed_at = utc(at)  # elapsed time: never subtract on a local wall clock
    opened = closed_at - timedelta(minutes=minutes)
    return ClosedRound(
        id=f"round-{closed_at.isoformat()}",
        answered=tuple(answers),
        opened_at=opened,
        expires_at=opened + timedelta(minutes=ROUND_MINUTES),
        closed_at=closed_at,
    )


def answers_of(
    phishing: Sequence[bool], legitimate: Sequence[bool], *, prefix: str = "", fresh: bool = True
) -> list[AnsweredItem]:
    """One answer per flag: True when that item was answered correctly."""
    return [
        answered(PHISHING, correct=c, item_id=f"{prefix}p{i}", fresh=fresh)
        for i, c in enumerate(phishing)
    ] + [
        answered(LEGITIMATE, correct=c, item_id=f"{prefix}l{i}", fresh=fresh)
        for i, c in enumerate(legitimate)
    ]


def round_of(
    phishing: Sequence[bool],
    legitimate: Sequence[bool],
    *,
    at: datetime = T0,
    prefix: str = "",
    fresh: bool = True,
) -> ClosedRound:
    """A finished round with one answer per flag."""
    return closed(answers_of(phishing, legitimate, prefix=prefix, fresh=fresh), at=at)
