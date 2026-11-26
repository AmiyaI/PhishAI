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

from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, Field, model_validator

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
    # The id of the company the scenario is about (phishai.domain.organizations), so the
    # pool can tell when its entry no longer admits that company
    # (phishai.domain.progression.standing.item_state). Descriptors published before it was
    # recorded lack it until the owner's backfill writes it (seed_practice_pool.py
    # --backfill); until then such an item is not served and its template not replaced.
    organization: Text | None = None
    # Which item of its template this is: 0 for the first, n for the replacement published
    # after n items of the template were withdrawn. Each generation has its own permanent
    # claim, so a template is published at most once per generation.
    generation: Count = 0
    # The content rules its stored scenario was last judged under
    # (phishai.domain.content_rules.CONTENT_RULES): a fill's item passed them when it was
    # generated. An item judged under other rules, or never (published before this was
    # recorded), is unverified until the owner's revalidation (seed_practice_pool.py
    # --backfill) judges it again (phishai.domain.progression.standing.item_state).
    checked: Text | None = None
    # The fingerprint of the library entry its scenario was written from
    # (phishai.domain.pretext_model.premise_fingerprint): an item whose entry's premise has
    # changed since is withdrawn, since no validator can tell whether its text follows the
    # corrected premise. Descriptors published before it was recorded lack it until the
    # owner's backfill stamps the entry's premise at the commit dev's pool was seeded from
    # (phishai.domain.progression.seeded); until then such an item is unverified.
    premise: Text | None = None
    # The rule its stored scenario broke when it was judged (a GenerationRejectedError
    # code), which withdraws it and frees its template for a replacement; None when it
    # passed.
    rejected: Text | None = None


def omit_unset(dumped: dict[str, Any], model: BaseModel, *names: str) -> dict[str, Any]:
    """A stored model's dump without the named fields while they hold their default: what a
    model serializer (mode="wrap") of a field added after 1.7.0 returns, so a learner whom
    the field never applied to is stored exactly as 1.7.0 stores them, and a rollback to
    1.7.0 (whose models refuse unknown fields) still reads them (docs/architecture.md,
    Deploys and versions)."""
    fields = type(model).model_fields
    for name in names:
        if getattr(model, name) == fields[name].get_default(call_default_factory=True):
            dumped.pop(name, None)
            dumped.pop(fields[name].alias or name, None)
    return dumped


class Revisit(DomainModel):
    """What makes a served item a spaced revisit (phishai.domain.progression.standing,
    revisits_for_learner): a premise the learner met before, served again as another item
    about another company, at least the revisit wait after they last met any item of it.
    `last_seen_on` is the UTC date they were last served an item of the premise (the
    precision the served pages keep), and `days_since_seen` the whole days from the end of
    that date to this serve. Told to the learner only once the item is graded."""

    last_seen_on: date
    days_since_seen: Count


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
