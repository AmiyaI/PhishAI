"""Fix-its: learning from a mistake, proved on a new, similar item on a later day.

Approved by the owner on 2026-11-25 (scoring and modules proposal, section 5). A wrong first
answer to a new item in a round (a missed phish or a flagged genuine message), or a new
item left unanswered when its round closed, opens a fix-it for that item, in its module
and of its kind (its answer). A fix-it has two steps:

1. See why. The learner acknowledges the explanation (acknowledgeFixIt), or answers the
   item right in the round's correction phase, which they can only do having seen it.
   Recorded on the server, once.
2. Prove it. From a learner day after the mistake (`days.day_step`, so no choice of time
   zone can make the same day count as a later one), a round serves a new item similar to
   it in one of up to `slots_per_round` (2) places (`choose_items`). Answered right, on a
   later day than the fix-it was opened and than its last failed try, the fix-it closes.
   Answered wrongly or left unanswered, it stays (one more failed try, and the next try
   waits for another day), and the new miss opens a fix-it of its own.

Only the item a round served for a fix-it can close it, and only on its first answer: an
item that merely resembles the mistake proves nothing the composer did not ask for, and a
correction or review shows the answer first.

Similar. A new item of the same module and kind, never of the same template (the learner
has met it, and an entry fixes the answer). Preferred, in order: the same ask (for
phishing the ask is the request red flag the scenario must flag, its "red flag family";
for genuine, what it asks: nothing, use the official app, call the number on the card),
then the same story family (`Family`), then any. What an entry asks and its family are read
from the library through `pool.template_catalog`; a template the catalog no longer lists
(an entry withdrawn from the library) is similar only by module and kind.

A module cannot show 100 while one of its fix-its is open (`modules.assess`). Fix-its are
never dropped to save room: dropping one would lift that cap without the proof. Each is
opened by a template's first new answer, and a learner meets each template once, so the
library bounds how many a learner can hold (a test pins the state's size for a fix-it on
every template).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from enum import StrEnum
from functools import cache
from random import Random

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Text, Verdict
from phishai.domain.pretext_model import ASK_CATEGORY, Ask, Family
from phishai.domain.progression.days import DayMark, Instant, day_step, mark_day, utc
from phishai.domain.progression.items import Count, PoolItem
from phishai.domain.progression.pool import template_catalog


@dataclass(frozen=True, slots=True)
class FixItRules:
    slots_per_round: int = 2  # a round stays mostly new practice

    def __post_init__(self) -> None:
        if self.slots_per_round < 0:
            raise ValueError("a round reserves no negative number of places")


DEFAULT_FIX_IT_RULES = FixItRules()


class FixItCause(StrEnum):
    WRONG = "wrong"  # answered wrongly
    UNANSWERED = "unanswered"  # left unanswered when its round closed
    REVIEW = "review"  # a miss waiting for review when modules were introduced


class SeenBy(StrEnum):
    ACKNOWLEDGED = "acknowledged"  # acknowledgeFixIt
    CORRECTED = "corrected"  # answered right in the round's correction phase
    REVIEW = "review"  # migrated from the review list: its feedback was shown at the time


class FixItState(StrEnum):
    SEE_WHY = "see_why"
    WAITING = "waiting"
    READY = "ready"
    WAITING_FOR_CONTENT = "waiting_for_content"


class FixIt(DomainModel):
    id: Text  # the item it was opened for; one fix-it per item
    module: ScenarioType
    kind: Verdict
    template_id: Text
    cause: FixItCause
    round_id: Text | None = None
    verdict: Verdict | None = None  # the first answer; None when left unanswered
    opened_at: Instant
    # A similar item proves the fix-it only on a learner day after this one: the day it was
    # opened, then the day of its last failed try.
    not_before: DayMark
    seen_at: Instant | None = None
    seen_by: SeenBy | None = None
    failed_attempts: Count = 0

    @property
    def seen(self) -> bool:
        return self.seen_at is not None


def open_fix_it(
    item: PoolItem,
    *,
    cause: FixItCause,
    at: datetime,
    zone: tzinfo,
    round_id: str | None = None,
    verdict: Verdict | None = None,
) -> FixIt:
    return FixIt(
        id=item.id,
        module=item.channel,
        kind=item.answer,
        template_id=item.template_id,
        cause=cause,
        round_id=round_id,
        verdict=verdict,
        opened_at=utc(at),
        not_before=mark_day(at, zone),
    )


def acknowledge(fix_it: FixIt, at: datetime, by: SeenBy) -> FixIt:
    """Step 1, once: a repeat keeps what was recorded."""
    if fix_it.seen:
        return fix_it
    return fix_it.model_copy(update={"seen_at": utc(at), "seen_by": by})


def is_ready(fix_it: FixIt, now: datetime, zone: tzinfo) -> bool:
    """Seen, and `now` falls on a learner day after `not_before` in the zone given."""
    return fix_it.seen and day_step(fix_it.not_before, now, zone).new


def failed(fix_it: FixIt, at: datetime, zone: tzinfo) -> FixIt:
    """A similar item served for it was missed: it stays, and waits for another day."""
    return fix_it.model_copy(
        update={"failed_attempts": fix_it.failed_attempts + 1, "not_before": mark_day(at, zone)}
    )


def proves(fix_it: FixIt, item: PoolItem, *, correct: bool, at: datetime, zone: tzinfo) -> bool:
    """Whether this first answer, to an item served for the fix-it, closes it."""
    return correct and similarity(fix_it, item) is not None and is_ready(fix_it, at, zone)


# Similarity


@dataclass(frozen=True, slots=True)
class TemplateFacts:
    ask: Ask
    family: Family


@cache
def template_facts(template_id: str) -> TemplateFacts | None:
    """What the library says a template asks and which story family it is; None for a
    template the library does not list (withdrawn, or not a library template)."""
    for verdict in Verdict:
        for channel in ScenarioType:
            pretext = template_catalog(verdict, channel).get(template_id)
            if pretext is not None:
                return TemplateFacts(ask=pretext.ask, family=pretext.family)
    return None


def category(fix_it: FixIt) -> IndicatorCategory | None:
    """For phishing, the request its ask makes (the skill a similar item practises)."""
    facts = template_facts(fix_it.template_id)
    return ASK_CATEGORY.get(facts.ask) if facts else None


SAME_ASK, SAME_FAMILY, SAME_MODULE = 0, 1, 2  # lower is more similar


def similarity(fix_it: FixIt, item: PoolItem) -> int | None:
    """How similar `item` is to the fix-it's item, or None when it is not similar at all."""
    if (
        item.channel is not fix_it.module
        or item.answer is not fix_it.kind
        or item.template_id == fix_it.template_id
        or item.id == fix_it.id
    ):
        return None
    mine, theirs = template_facts(fix_it.template_id), template_facts(item.template_id)
    if mine is None or theirs is None:
        return SAME_MODULE
    if mine.ask is theirs.ask:
        return SAME_ASK
    if mine.family is theirs.family:
        return SAME_FAMILY
    return SAME_MODULE


def choose_items(
    fix_its: Sequence[FixIt],
    candidates: Sequence[PoolItem],
    *,
    now: datetime,
    zone: tzinfo,
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: FixItRules = DEFAULT_FIX_IT_RULES,
) -> dict[str, PoolItem]:
    """For up to `slots_per_round` ready fix-its, oldest first, one new similar item each
    (fix-it id to item), at most one item of a template. `candidates` are the practice
    items new to the learner. Among the most similar, the nearest to the preferred tier;
    ties are broken by `rng`, so the same inputs and seed give the same choice."""
    ready = sorted(
        (f for f in fix_its if is_ready(f, now, zone)), key=lambda f: (f.opened_at, f.id)
    )
    if not ready or not rules.slots_per_round:
        return {}  # draws nothing, so a learner with none composes as before
    order = list(candidates)
    rng.shuffle(order)
    chosen: dict[str, PoolItem] = {}
    taken: set[str] = set()
    for fix_it in ready:
        if len(chosen) >= rules.slots_per_round:
            break
        ranked = [
            (rank, abs(item.tier - tiers[item.channel]), index, item)
            for index, item in enumerate(order)
            if item.template_id not in taken and (rank := similarity(fix_it, item)) is not None
        ]
        if not ranked:
            continue
        pick = min(ranked, key=lambda r: r[:3])[3]
        chosen[fix_it.id] = pick
        taken.add(pick.template_id)
    return chosen


def state_of(
    fix_it: FixIt, now: datetime, zone: tzinfo, candidates: Sequence[PoolItem] | None
) -> FixItState:
    """What the fix-it waits for. `candidates` are the items new to the learner that could
    be served for it now (None when the caller did not look them up)."""
    if not fix_it.seen:
        return FixItState.SEE_WHY
    if candidates is not None and not any(similarity(fix_it, i) is not None for i in candidates):
        return FixItState.WAITING_FOR_CONTENT
    return FixItState.READY if is_ready(fix_it, now, zone) else FixItState.WAITING
