"""Fix-its: learning from a mistake, proved by telling a similar item from its opposite.

Approved by the owner on 2026-11-25 (scoring and modules proposal, section 5), with the
check made a contrast pair after review (2026-11-25). A wrong first answer to a new item
in a round (a missed phish or a flagged genuine message), or a new item left unanswered
when its round closed, opens a fix-it for that item, in its module and of its kind (its
answer). A fix-it has two steps:

1. See why. The learner acknowledges the explanation (acknowledgeFixIt), or answers the
   item right in the round's correction phase, which they can only do having seen it.
   Recorded on the server, once.
2. Prove it, in a fix-it check. From the end of the learner day of the mistake (in the
   zone the learner had then, fixed as one instant, `ready_at`, so no zone sent later can
   move it) and at least `min_wait` (8 hours) after it, the learner can start a check: a
   short round of two new items (or, once none is left, two returning ones) of the fix-it's
   module, one similar to the mistake (`similarity`) and one of the other kind
   (`contrast_rank`), in random order. The fix-it closes when both are answered right;
   otherwise it stays (one more failed try, and the next waits for the end of that day and
   another 8 hours). A check's answers count for the fix-it only: never in the module's
   record, XP, tallies, skill or achievements.

Why a pair. The learner knows the kind of a fix-it (it is the answer they were shown), so a
check of one similar item would be answered by that alone. A pair holds one of each kind in
random order, so a learner who answers without reading the items clears at most half of
their checks (the best blind play, opposite verdicts, is right exactly when its guess of
the order is), and answering both with the fix-it's kind clears none. Rounds never serve a
fix-it's item: a check is the only way to close one, and it is served on its own.

Why its answers count nowhere else (second review, S2). Both items are shown at once and
exactly one is phishing, so an answer in a check is a forced choice between two items, more
often right than an answer on its own, and a learner free to answer either first could
choose the one they are surer of, or the kind they want in the record. Fixing in advance
which item counts would still leave that answer informed by the pair. So a check proves
its fix-it and nothing else; the module's record holds only answers to items met on their
own, in ordinary rounds.

Holding back. Ordinary rounds never serve the items held for open fix-its (`holds`): for
each, seen or not, oldest first, the most similar new item and the nearest contrast, each
of its own template, held from the moment the fix-it opens. So when the learner sees why
(at once, late, or from a client that acknowledges later) never decides whether a check is
left for them, and a learner who plays the whole library in one day still finds a check
for each mistake the next day. Every fix-it needs exactly one new template of each kind in
its module, so holding a particular pair costs ordinary rounds no more than reserving that
count would, and keeps the most similar item for the check. A fix-it with no pair left
waits for content.

Similar. A new item of the same module and kind, never of the same template (the learner
has met it, and an entry fixes the answer). Preferred, in order: the same ask (for
phishing the ask is the request red flag the scenario must flag, its "red flag family";
for genuine, what it asks: nothing, use the official app, call the number on the card),
then the same story family (`Family`), then any. The contrast is a new item of the same
module and the other kind, of the same story family when there is one. What an entry asks
and its family are read from its library entry (`standing.library_entry`), retired and
alias entries included: they still say what the learner's item asked, so a fix-it whose
item was later withdrawn, or whose entry was retired, is proved by the same rule. A
template that names no library entry is similar only by module and kind. The new pair is
always drawn from the items the learner may be served as new (`standing.new_to_learner`:
never a withdrawn or unverified item, nor an alias of an entry they met), so a fix-it never
points at an item that cannot be served. Among the most similar, the nearest to the
preferred tier, then by id, so the same state holds the same items.

A module cannot show 100 while one of its fix-its is open (`modules.assess`). Fix-its are
never dropped to save room: dropping one would lift that cap without the proof. Each is
opened by a template's first new answer, and a learner meets each template once as new (a
revisit is a later meeting), so the library bounds how many a learner can hold (a test
pins the state's size for a fix-it on every template).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from enum import StrEnum
from functools import cache, partial
from types import MappingProxyType

from phishai.domain.models import IndicatorCategory, ScenarioType, Text, Verdict
from phishai.domain.pretext_model import ASK_CATEGORY, Ask, Family
from phishai.domain.progression.days import DayMark, Instant, mark_day, utc
from phishai.domain.progression.items import Count, PoolItem, Revisit
from phishai.domain.progression.standing import (
    NO_PLACES,
    NO_REVISITS,
    NewItems,
    Places,
    RevisitItems,
    library_entry,
    supply_of,
)
from phishai.domain.stored import StoredModel


@dataclass(frozen=True, slots=True)
class FixItRules:
    # A check needs a later learner day and this long since the mistake (or the last failed
    # try): a mistake at 23:59 is not proved at 00:01.
    min_wait: timedelta = timedelta(hours=8)

    def __post_init__(self) -> None:
        if self.min_wait < timedelta(0):
            raise ValueError("a fix-it waits no negative time")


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


class FixIt(StoredModel):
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
    last_failed_at: Instant | None = None

    @property
    def wait_from(self) -> datetime:
        """The mistake, or the last failed try: a check waits `min_wait` from it."""
        return self.last_failed_at or self.opened_at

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


def ready_at(fix_it: FixIt, rules: FixItRules = DEFAULT_FIX_IT_RULES) -> datetime:
    """When the fix-it's check can open (once it is seen): the end of the learner day of
    the mistake, or of the last failed try, in the zone the learner had then, and at least
    `min_wait` after it. One instant, fixed when the fix-it opens or fails, so a zone the
    learner sends later can never move it, and every view of the fix-it (getProgression,
    getFixIts, startRound, the check's resolution) reads the same answer."""
    return max(fix_it.not_before.ends_at, fix_it.wait_from + rules.min_wait)


def is_ready(fix_it: FixIt, now: datetime, rules: FixItRules = DEFAULT_FIX_IT_RULES) -> bool:
    """Seen, and `now` is at or after `ready_at`."""
    return fix_it.seen and utc(now) >= ready_at(fix_it, rules)


def failed(fix_it: FixIt, at: datetime, zone: tzinfo) -> FixIt:
    """Its check was not passed: it stays, and waits for another day."""
    return fix_it.model_copy(
        update={
            "failed_attempts": fix_it.failed_attempts + 1,
            "not_before": mark_day(at, zone),
            "last_failed_at": utc(at),
        }
    )


# Similarity


@dataclass(frozen=True, slots=True)
class TemplateFacts:
    ask: Ask
    family: Family


@cache
def template_facts(template_id: str) -> TemplateFacts | None:
    """What the library says a template asks and which story family it is, retired and
    alias entries included (what a learner met stays what it was); None for a template that
    names no library entry."""
    pretext = library_entry(template_id)
    return TemplateFacts(ask=pretext.ask, family=pretext.family) if pretext else None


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


def contrast_rank(fix_it: FixIt, item: PoolItem) -> int | None:
    """How close `item` is as the fix-it's contrast (same module, the other kind), or None
    when it cannot be one. The same story family is preferred."""
    if (
        item.channel is not fix_it.module
        or item.answer is fix_it.kind
        or item.template_id == fix_it.template_id
    ):
        return None
    mine, theirs = template_facts(fix_it.template_id), template_facts(item.template_id)
    if mine is not None and theirs is not None and mine.family is theirs.family:
        return SAME_FAMILY
    return SAME_MODULE


@dataclass(frozen=True, slots=True)
class CheckPair:
    """The two items a fix-it check serves: one similar to the mistake, one of the other
    kind, both of the fix-it's module. New items, or, only when no new pair is left for
    the fix-it, two spaced revisits (`revisits`, by item id: a returning pair)."""

    similar: PoolItem
    contrast: PoolItem
    revisits: Mapping[str, Revisit] = field(default_factory=lambda: MappingProxyType({}))

    @property
    def items(self) -> tuple[PoolItem, PoolItem]:
        return (self.similar, self.contrast)

    @property
    def returning(self) -> bool:
        return bool(self.revisits)


def _nearest(
    candidates: Sequence[PoolItem],
    rank: Callable[[PoolItem], int | None],
    tiers: Mapping[ScenarioType, int],
    taken: set[str],
) -> PoolItem | None:
    ranked = [
        (r, abs(item.tier - tiers[item.channel]), item.id, item)
        for item in candidates
        if item.template_id not in taken and (r := rank(item)) is not None
    ]
    return min(ranked, key=lambda r: r[:3])[3] if ranked else None


def _pair(
    fix_it: FixIt,
    candidates: Sequence[PoolItem],
    tiers: Mapping[ScenarioType, int],
    taken: set[str],
) -> tuple[PoolItem, PoolItem] | None:
    similar = _nearest(candidates, partial(similarity, fix_it), tiers, taken)
    if similar is None:
        return None
    contrast = _nearest(
        candidates, partial(contrast_rank, fix_it), tiers, taken | {similar.template_id}
    )
    return None if contrast is None else (similar, contrast)


def holds(
    fix_its: Sequence[FixIt],
    candidates: NewItems,
    tiers: Mapping[ScenarioType, int],
    open_places: Places = NO_PLACES,
    *,
    returning: RevisitItems = NO_REVISITS,
) -> dict[str, CheckPair]:
    """The pair held for each open fix-it, seen or not (fix-it id to pair), oldest first,
    every item of its own template; a fix-it with no pair left has none. Held from the
    moment the fix-it opens, so when the learner sees why (at once, late, or from a client
    that acknowledges later) changes nothing about the check they can take. `candidates`
    are the items the learner may be served as new (`standing.new_to_learner`), so a held
    item is always servable. Deterministic: the same state and pool hold the same items,
    so a hold never moves between two reads.

    A pair is one item of each kind in its module, so the pairs a module can hold are as
    many as the fewer of its two kinds. While a round is open, `candidates` count its
    unanswered items as new and `open_places` its unanswered places by channel
    (standing.Counted): each place takes one item of each kind first, so whether a fix-it
    holds a pair (shown as its state and in fixItChecksReady) never depends on a kind the
    round has not told. Only the counts are read then: a check is started after the open
    round is closed, from the pairs held without it (progression_service.start_round).

    A fix-it with no new pair left (the learner has used up its module's new items of a
    kind) is held a returning pair instead, so a mistake made once new items are used up
    still has a way to be cleared while returning premises are left. Once neither a new nor
    a returning pair is left, none is held and the fix-it waits for content. A returning
    pair is two of `returning` (standing.revisits_for_learner, any module: premises last
    met at least the revisit wait ago, at companies not met for them, never on the
    learner's lists, so never the premise that opened this or another fix-it), one similar
    and one of the other kind, chosen by the same rules and counted in the same way (a
    module holds as many returning pairs as the fewer of its two kinds, less what an open
    round's places take). Rounds never serve a premise held here. Deterministic: the same
    state, pool and time hold the same items."""
    room = supply_of(candidates, open_places=open_places)
    back = {c.item.id: c.revisit for c in returning}
    back_room = supply_of([c.item for c in returning], open_places=open_places)
    pairs: dict[ScenarioType, int] = {}
    back_pairs: dict[ScenarioType, int] = {}
    held: dict[str, CheckPair] = {}
    taken: set[str] = set()
    for fix_it in sorted(fix_its, key=lambda f: (f.opened_at, f.id)):
        pair = (
            _pair(fix_it, candidates, tiers, taken)
            if pairs.get(fix_it.module, 0) < room.both(fix_it.module)
            else None
        )
        if pair is not None:
            pairs[fix_it.module] = pairs.get(fix_it.module, 0) + 1
            held[fix_it.id] = CheckPair(similar=pair[0], contrast=pair[1])
        elif back_pairs.get(fix_it.module, 0) < back_room.both(fix_it.module):
            others = [c.item for c in returning if c.item.template_id != fix_it.template_id]
            pair = _pair(fix_it, others, tiers, taken)
            if pair is None:
                continue
            back_pairs[fix_it.module] = back_pairs.get(fix_it.module, 0) + 1
            held[fix_it.id] = CheckPair(
                similar=pair[0],
                contrast=pair[1],
                revisits=MappingProxyType({i.id: back[i.id] for i in pair}),
            )
        else:
            continue
        taken |= {pair[0].template_id, pair[1].template_id}
    return held


def held_items(held: Mapping[str, CheckPair]) -> tuple[PoolItem, ...]:
    """Every item held for a fix-it check, which ordinary rounds never serve."""
    return tuple(item for pair in held.values() for item in pair.items)


def state_of(
    fix_it: FixIt,
    now: datetime,
    has_pair: bool | None,
    rules: FixItRules = DEFAULT_FIX_IT_RULES,
) -> FixItState:
    """What the fix-it waits for. `has_pair` says whether a check pair is held for it
    (None when the caller did not look). `ready` means a check can start now."""
    if not fix_it.seen:
        return FixItState.SEE_WHY
    if has_pair is False:  # a pair is held for every open fix-it while one is left
        return FixItState.WAITING_FOR_CONTENT
    return FixItState.READY if is_ready(fix_it, now, rules) else FixItState.WAITING
