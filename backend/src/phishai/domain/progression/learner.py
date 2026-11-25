"""A learner's progression as one stored aggregate, and the pure transitions on it.

Everything a learner's practice changes lives in one LearnerState, stored as one versioned
item and written in one conditional write per event (by the storage adapter), so every
event is applied exactly once: a retry or a second device re-reads the state and either
finds its event already recorded (and returns what was recorded) or applies it to the
newer state. The transitions here are pure; the caller passes the clock.

What is kept, and why (docs/progression.md, "What the wiring needs"):
- total XP (level and title are derived from it), the day's ledger, the streak, the hidden
  skill estimate and the achievement stats, each the progression rule's own model;
- per channel and per red flag category tallies of fresh round answers, and the last
  RECENT_CALLS (answer, verdict) pairs, for the progress page and its lean;
- the stored time zone and when it last changed (a new zone is accepted at most once in
  ZONE_CHANGE_WAIT, so a client cannot probe zones);
- how many items the learner has been served, which pages the separate served sets;
- the open round, at most one, with the answers recorded so far, its correction phase
  (when the client asked for one) and the fix-its it serves items for;
- the most recent misses for review, at most MAX_REVIEWS;
- per module the record and decisions (phishai.domain.progression.modules), the open
  fix-its (phishai.domain.progression.fixits) and how many answers and module events the
  learner's logs hold (phishai.domain.progression.records). What an event records goes
  into the state's outbox, which the service writes with the state and never stores.

Events, each one transition and one write:
- start: close the open round (below) under its own zone and state, then take the new
  zone, then open the new round composed from the resulting state (prepare_start, start);
- answer: record the first verdict for an item of the open round and pay its XP at once;
  a new item's answer enters its module's record, a wrong one opens a fix-it, and an
  item served for a fix-it proves or fails it;
- correction: in a round with a correction phase, answer again an item answered wrongly
  (earns nothing, counts nowhere);
- acknowledgement: a fix-it's first step, seeing why;
- close (complete, or a start that supersedes the round): round_bonus,
  skill.record_round, achievements.record_round, streak.record_completion,
  achievements.record_streak, award, levels_gained, in that order. A round whose items
  were all answered before it expired closes at the instant of its last answer, however
  late the request that closes it arrives, so a slow network never turns a finished round
  into an abandoned one, and its streak day is the day it was played;
- review of a past miss: review_xp;
- analysis: analysis_xp, record_analysis, award.
Every answer is logged, and every module decision is logged with its pass mark.

Migration. A state stored before modules existed has empty module records (they cannot be
rebuilt honestly: the state kept tallies, not item ids) and its pending reviews become
fix-its whose first step is done (`migrate`). It is deterministic, so a read can apply it
in memory and the next write stores the same result.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import Field

from phishai.domain.errors import PhishAIError
from phishai.domain.models import (
    EMITTED_CATEGORIES,
    DomainModel,
    IndicatorCategory,
    ScenarioType,
    Text,
    Verdict,
)
from phishai.domain.progression import achievements as ach
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import modules as md
from phishai.domain.progression import skill as sk
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import AnsweredItem, Count, PoolItem, Seconds, Tier
from phishai.domain.progression.levels import LevelProgress, level_progress, levels_gained
from phishai.domain.progression.records import (
    AnswerEntry,
    AnswerPhase,
    ModuleEvent,
    ModuleEventKind,
    Outbox,
    Score,
)
from phishai.domain.progression.rounds import (
    Answer,
    Calibration,
    Round,
    RoundStatus,
    ServedItem,
    calibration,
    calibration_of_calls,
    close_round,
    is_expired,
    open_round,
)
from phishai.domain.progression.streak import (
    StreakChange,
    StreakState,
    StreakStatus,
    record_completion,
    streak_status,
)
from phishai.domain.progression.xp import (
    DEFAULT_XP_RULES,
    DayLedger,
    analysis_xp,
    answer_xp,
    open_day,
    review_xp,
    round_bonus,
)

RECENT_CALLS = 40  # the progress page's lean is over the last 40 round answers
MAX_REVIEWS = 30  # misses kept for review, newest first; older ones drop off
REVIEW_PAGE = 10  # review items listed at once
ZONE_CHANGE_WAIT = timedelta(hours=24)
DEFAULT_ZONE = "UTC"  # until the learner first starts a round, which sends their zone


class RoundNotOpenError(PhishAIError):
    """The round named is not the learner's open round."""


class RoundItemNotFoundError(PhishAIError):
    """The item is not part of the round named."""


class RoundExpiredError(PhishAIError):
    """The round expired before this item was answered. Nothing was recorded."""


class RoundClosedError(PhishAIError):
    """The round closed before this item was answered. Nothing was recorded."""


class ReviewItemNotFoundError(PhishAIError):
    """The item is not one of the learner's misses awaiting review."""


class CorrectionNotOpenError(PhishAIError):
    """The item cannot be corrected now: the round has no correction phase, not every item
    has its first answer, the item's first answer was right, or the attempt skips a number.
    Nothing was recorded."""


class CorrectionsPendingError(PhishAIError):
    """The round has items to answer right again before it can be completed."""


class FixItNotFoundError(PhishAIError):
    """No fix-it of that item is open."""


class ChannelTally(DomainModel):
    answered: Count = 0
    correct: Count = 0


class CategoryTally(DomainModel):
    seen: Count = 0
    caught: Count = 0


class Call(DomainModel):
    answer: Verdict
    verdict: Verdict


class ModuleChange(DomainModel):
    """What a first answer did to its module (contract: ModuleChange)."""

    module: ScenarioType
    score_before: Score | None = None
    score_after: Score | None = None
    status_before: md.ModuleStatus
    status_after: md.ModuleStatus
    counted: bool
    fix_it_opened: bool = False
    fix_it_cleared: bool = False


class RecordedAnswer(DomainModel):
    verdict: Verdict
    seconds_taken: Seconds
    answered_at: Instant
    xp: Count
    module: ModuleChange | None = None  # None for answers recorded before modules existed


class Correction(DomainModel):
    """An item answered wrongly in a round with a correction phase."""

    attempts: Count = 0
    corrected_at: Instant | None = None  # set by the attempt that answered it right


class OpenRound(DomainModel):
    round: Round
    answers: dict[str, RecordedAnswer] = Field(default_factory=dict)
    xp_at_open: Count  # total XP when it opened, for the levels the round reached
    # None: no correction phase (a client that does not show one). Otherwise the items
    # answered wrongly so far, each to answer right again before the round can finish.
    corrections: dict[str, Correction] | None = None
    fix_it_slots: dict[str, str] = Field(default_factory=dict)  # item id -> fix-it id


class ReviewOutcome(DomainModel):
    verdict: Verdict
    correct: bool
    xp: Count
    at: Instant


class ReviewEntry(DomainModel):
    item_id: Text
    missed_at: Instant
    outcome: ReviewOutcome | None = None  # set once reviewed correctly

    @property
    def pending(self) -> bool:
        return self.outcome is None


class LearnerState(DomainModel):
    version: Count = 0
    total_xp: Count = 0
    ledger: DayLedger = DayLedger()
    streak: StreakState = StreakState()
    skill: sk.SkillEstimate = Field(default_factory=sk.initial_skill)
    achievements: ach.AchievementStats = ach.AchievementStats()
    by_channel: dict[ScenarioType, ChannelTally] = Field(default_factory=dict)
    by_category: dict[IndicatorCategory, CategoryTally] = Field(default_factory=dict)
    recent_calls: Annotated[tuple[Call, ...], Field(max_length=RECENT_CALLS)] = ()
    time_zone: Text = DEFAULT_ZONE
    time_zone_set_at: Instant | None = None
    served_count: Count = 0
    open_round: OpenRound | None = None
    reviews: Annotated[tuple[ReviewEntry, ...], Field(max_length=MAX_REVIEWS)] = ()
    modules: dict[ScenarioType, md.ModuleRecord] = Field(default_factory=dict)
    fix_its: tuple[fx.FixIt, ...] = ()  # open ones, oldest first; bounded by the library
    answer_log_count: Count = 0
    module_event_count: Count = 0
    modules_migrated: bool = False
    # What this event recorded, written with the state by the service; never stored.
    outbox: Outbox = Field(default_factory=Outbox, exclude=True)

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.time_zone)

    def module(self, module: ScenarioType) -> md.ModuleRecord:
        return self.modules.get(module, md.ModuleRecord())

    def open_fix_its(self, module: ScenarioType) -> int:
        return sum(f.module is module for f in self.fix_its)

    def drained(self) -> tuple[LearnerState, Outbox]:
        """The state with its outbox counted into the log counts and emptied, and the
        outbox: what the write that stores this state must append."""
        out = self.outbox
        return self.model_copy(
            update={
                "answer_log_count": self.answer_log_count + len(out.answers),
                "module_event_count": self.module_event_count + len(out.events),
                "outbox": Outbox(),
            }
        ), out


# Views shared by the summaries and the progress page.


class AchievementView(DomainModel):
    id: ach.AchievementId
    name: str
    criterion: str
    earned: bool

    @classmethod
    def of(cls, achievement: ach.Achievement, *, earned: bool) -> AchievementView:
        return cls(
            id=achievement.id,
            name=achievement.name,
            criterion=achievement.criterion,
            earned=earned,
        )


def _earned_views(new: Sequence[ach.Achievement]) -> tuple[AchievementView, ...]:
    return tuple(AchievementView.of(a, earned=True) for a in new)


class XpBreakdown(DomainModel):
    answers: Count
    completion_bonus: Count
    first_round_bonus: Count
    total: Count


class StreakResult(DomainModel):
    change: StreakChange
    days: Count
    longest: Count
    frozen_day: date | None = None
    milestone: int | None = None


class RoundSummary(DomainModel):
    round_id: Text
    status: RoundStatus
    closed_at: Instant
    xp: XpBreakdown
    total_xp: Count
    level: LevelProgress
    levels_gained: tuple[int, ...]
    calibration: Calibration
    streak: StreakResult
    achievements_earned: tuple[AchievementView, ...]


class ClosedRecord(DomainModel):
    """A closed round as stored: its items, its answers and what it earned."""

    round: Round
    answers: dict[str, RecordedAnswer]
    summary: RoundSummary
    corrections: dict[str, Correction] | None = None


# Time zone


def with_time_zone(state: LearnerState, zone_name: str, now: datetime) -> LearnerState:
    """The state with the learner's zone, if a change is allowed now. The first zone is
    always taken; after that a different one at most once in ZONE_CHANGE_WAIT. The name must
    already be a valid IANA zone (validated at the edge)."""
    if zone_name == state.time_zone and state.time_zone_set_at is not None:
        return state
    last = state.time_zone_set_at
    if last is not None and utc(now) - last < ZONE_CHANGE_WAIT:
        return state
    return state.model_copy(update={"time_zone": zone_name, "time_zone_set_at": utc(now)})


# Modules, fix-its and the logs


def _log(state: LearnerState, entry: AnswerEntry) -> LearnerState:
    return state.model_copy(update={"outbox": state.outbox.with_answer(entry)})


def _entry(
    served: ServedItem,
    *,
    phase: AnswerPhase,
    verdict: Verdict | None,
    at: datetime,
    round_id: str | None,
    counted: bool,
    seconds: float | None = None,
    attempt: int | None = None,
    fix_it_id: str | None = None,
) -> AnswerEntry:
    item = served.item
    return AnswerEntry(
        round_id=round_id,
        item_id=item.id,
        template_id=item.template_id,
        module=item.channel,
        kind=item.answer,
        tier=item.tier,
        phase=phase,
        verdict=verdict,
        correct=verdict is item.answer,
        new=served.fresh,
        counted=counted,
        attempt=attempt,
        fix_it_id=fix_it_id,
        at=utc(at),
        seconds=seconds,
        rules_version=md.RULES_VERSION,
    )


def _module_event(
    kind: ModuleEventKind,
    decision: md.Decision,
    module: ScenarioType,
    at: datetime,
    *,
    previous: md.ModuleStatus | None = None,
    round_id: str | None = None,
    item_id: str | None = None,
    fix_it_id: str | None = None,
) -> ModuleEvent:
    return ModuleEvent(
        kind=kind,
        module=module,
        at=utc(at),
        score=decision.assessment.score,
        status=decision.record.status,
        previous_status=previous,
        pass_mark=md.DEFAULT_MODULE_RULES.pass_mark,
        rules_version=md.RULES_VERSION,
        round_id=round_id,
        item_id=item_id,
        fix_it_id=fix_it_id,
    )


def _decided(
    state: LearnerState,
    module: ScenarioType,
    *,
    record: md.ModuleRecord,
    fix_its: Sequence[fx.FixIt],
    at: datetime,
    fix_it_events: Sequence[tuple[ModuleEventKind, str]],
    round_id: str | None,
    item_id: str | None,
) -> tuple[LearnerState, md.Decision]:
    """The state with the module decided again after a change to its record or fix-its,
    and the events: the fix-it events given, then a status change if there was one."""
    decision = md.decide(record, sum(f.module is module for f in fix_its), at)
    events = [
        _module_event(kind, decision, module, at, round_id=round_id, item_id=item_id, fix_it_id=f)
        for kind, f in fix_it_events
    ]
    if decision.record.status is not decision.previous:
        events.append(
            _module_event(
                ModuleEventKind.STATUS_CHANGED,
                decision,
                module,
                at,
                previous=decision.previous,
                round_id=round_id,
                item_id=item_id,
            )
        )
    return state.model_copy(
        update={
            "modules": {**state.modules, module: decision.record},
            "fix_its": tuple(fix_its),
            "outbox": state.outbox.with_events(*events),
        }
    ), decision


def _score(
    state: LearnerState,
    item: PoolItem,
    *,
    verdict: Verdict | None,
    at: datetime,
    round_id: str,
    slot: str | None,
) -> tuple[LearnerState, ModuleChange]:
    """A new item's first answer (None: left unanswered, scored as wrong) entered in its
    module's record; the fix-it it was served for proved or failed; a fix-it opened when it
    is wrong."""
    module, zone, correct = item.channel, state.zone, verdict is item.answer
    before_record = state.module(module)
    before = md.assess(before_record, state.open_fix_its(module))
    record = md.record_answer(before_record, item, correct=correct, at=at)
    fix_its = list(state.fix_its)
    events: list[tuple[ModuleEventKind, str]] = []
    cleared = opened = False
    index = next((i for i, f in enumerate(fix_its) if f.id == slot), None)
    if index is not None:
        target = fix_its[index]
        if fx.proves(target, item, correct=correct, at=at, zone=zone):
            del fix_its[index]
            events.append((ModuleEventKind.FIX_IT_CLEARED, target.id))
            cleared = True
        else:
            fix_its[index] = fx.failed(target, at, zone)
            events.append((ModuleEventKind.FIX_IT_FAILED, target.id))
    if not correct and all(f.id != item.id for f in fix_its):
        cause = fx.FixItCause.WRONG if verdict is not None else fx.FixItCause.UNANSWERED
        fix_its.append(
            fx.open_fix_it(item, cause=cause, at=at, zone=zone, round_id=round_id, verdict=verdict)
        )
        events.append((ModuleEventKind.FIX_IT_OPENED, item.id))
        opened = True
    state, decision = _decided(
        state,
        module,
        record=record,
        fix_its=fix_its,
        at=at,
        fix_it_events=events,
        round_id=round_id,
        item_id=item.id,
    )
    return state, ModuleChange(
        module=module,
        score_before=before.score,
        score_after=decision.assessment.score,
        status_before=before_record.status,
        status_after=decision.record.status,
        counted=True,
        fix_it_opened=opened,
        fix_it_cleared=cleared,
    )


def unscored_change(state: LearnerState, item: PoolItem) -> ModuleChange:
    """An answer that did not enter its module's record: the module as it stands."""
    record = state.module(item.channel)
    score = md.assess(record, state.open_fix_its(item.channel)).score
    return ModuleChange(
        module=item.channel,
        score_before=score,
        score_after=score,
        status_before=record.status,
        status_after=record.status,
        counted=False,
    )


def _seen(state: LearnerState, item_id: str, at: datetime, by: fx.SeenBy) -> LearnerState:
    """The fix-it of this item (if one is open) with its first step recorded, once."""
    found = next((f for f in state.fix_its if f.id == item_id), None)
    if found is None or found.seen:
        return state
    seen = fx.acknowledge(found, at, by)
    fix_its = tuple(seen if f.id == item_id else f for f in state.fix_its)
    state, _ = _decided(
        state,
        found.module,
        record=state.module(found.module),
        fix_its=fix_its,
        at=at,
        fix_it_events=[(ModuleEventKind.FIX_IT_SEEN, item_id)],
        round_id=found.round_id,
        item_id=item_id,
    )
    return state


def acknowledge_fix_it(
    state: LearnerState, item_id: str, now: datetime
) -> tuple[LearnerState, fx.FixIt]:
    """A fix-it's first step. A repeat returns the fix-it as recorded and changes nothing.
    Raises FixItNotFoundError when no fix-it of that item is open."""
    if all(f.id != item_id for f in state.fix_its):
        raise FixItNotFoundError
    state = _seen(state, item_id, now, fx.SeenBy.ACKNOWLEDGED)
    return state, next(f for f in state.fix_its if f.id == item_id)


def migrate(state: LearnerState, items: Mapping[str, PoolItem]) -> LearnerState:
    """A state from before modules: module records start empty, and each pending review
    becomes a fix-it whose first step is done (its feedback was shown when it was missed),
    opened when it was missed. `items` are the pool descriptors of the pending reviews; a
    review whose item the pool no longer holds is left as a review. Deterministic, and a
    no-op once migrated."""
    if state.modules_migrated:
        return state
    fix_its = list(state.fix_its)
    zone = state.zone
    for entry in sorted((r for r in state.reviews if r.pending), key=lambda r: r.missed_at):
        item = items.get(entry.item_id)
        if item is None or any(f.id == item.id for f in fix_its):
            continue
        fix_it = fx.acknowledge(
            fx.open_fix_it(item, cause=fx.FixItCause.REVIEW, at=entry.missed_at, zone=zone),
            entry.missed_at,
            fx.SeenBy.REVIEW,
        )
        fix_its.append(fix_it)
        state, _ = _decided(
            state,
            item.channel,
            record=state.module(item.channel),
            fix_its=fix_its,
            at=entry.missed_at,
            fix_it_events=[
                (ModuleEventKind.FIX_IT_OPENED, item.id),
                (ModuleEventKind.FIX_IT_SEEN, item.id),
            ],
            round_id=None,
            item_id=item.id,
        )
    return state.model_copy(update={"modules_migrated": True})


# Rounds


def _corrections_left(open_: OpenRound) -> bool:
    return open_.corrections is not None and any(
        c.corrected_at is None for c in open_.corrections.values()
    )


def _finished_at(open_: OpenRound) -> datetime | None:
    """The instant of the last answer (or correction, in a round with a correction phase)
    when every item was answered, and every correction made, before expiry."""
    round_ = open_.round
    if len(open_.answers) != len(round_.items) or _corrections_left(open_):
        return None
    times = [a.answered_at for a in open_.answers.values()]
    times += [c.corrected_at for c in (open_.corrections or {}).values() if c.corrected_at]
    last = max(times)
    return last if last <= round_.expires_at else None


def _score_unanswered(state: LearnerState, open_: OpenRound, at: datetime) -> LearnerState:
    """Every item of a closing round left unanswered: logged, and when new, scored as wrong
    in its module (it opens a fix-it, and fails the fix-it it was served for)."""
    round_id = open_.round.id
    for served in open_.round.items:
        if served.item.id in open_.answers:
            continue
        slot = open_.fix_it_slots.get(served.item.id)
        if served.fresh:
            state, _ = _score(state, served.item, verdict=None, at=at, round_id=round_id, slot=slot)
        state = _log(
            state,
            _entry(
                served,
                phase=AnswerPhase.UNANSWERED,
                verdict=None,
                at=at,
                round_id=round_id,
                counted=served.fresh,
                fix_it_id=slot,
            ),
        )
    return state


def close_open_round(
    state: LearnerState, now: datetime
) -> tuple[LearnerState, ClosedRecord | None]:
    """Close the open round (if any) and apply everything a closed round earns."""
    open_ = state.open_round
    if open_ is None:
        return state, None
    closed_at = _finished_at(open_) or max(utc(now), open_.round.opened_at)
    answers = {
        item_id: Answer(verdict=a.verdict, seconds_taken=a.seconds_taken)
        for item_id, a in open_.answers.items()
    }
    closed = close_round(open_.round, answers, closed_at).model_copy(
        update={"corrections_pending": _corrections_left(open_)}
    )
    state = _score_unanswered(state, open_, closed_at)
    zone = state.zone
    bonus = round_bonus(closed, ledger=state.ledger, zone=zone)
    skill = sk.record_round(state.skill, closed)
    stats = ach.record_round(state.achievements, closed)
    streak = record_completion(state.streak, closed, zone)
    stats = ach.record_streak(stats, streak.state.current)
    awarded = ach.award(stats)
    total = state.total_xp + bonus.total
    answers_xp = sum(a.xp for a in open_.answers.values())
    summary = RoundSummary(
        round_id=open_.round.id,
        status=bonus.status,
        closed_at=closed_at,
        xp=XpBreakdown(
            answers=answers_xp,
            completion_bonus=bonus.completion,
            first_round_bonus=bonus.first_of_day,
            total=answers_xp + bonus.total,
        ),
        total_xp=total,
        level=level_progress(total),
        levels_gained=levels_gained(open_.xp_at_open, total),
        calibration=calibration(closed.answered),
        streak=StreakResult(
            change=streak.change,
            days=streak.state.current,
            longest=streak.state.longest,
            frozen_day=streak.frozen_day,
            milestone=streak.milestone,
        ),
        achievements_earned=_earned_views(awarded.new),
    )
    new_state = state.model_copy(
        update={
            "total_xp": total,
            "ledger": bonus.ledger,
            "skill": skill,
            "achievements": awarded.stats,
            "streak": streak.state,
            "open_round": None,
        }
    )
    return new_state, ClosedRecord(
        round=open_.round,
        answers=open_.answers,
        summary=summary,
        corrections=open_.corrections,
    )


def serve(
    items: Sequence[PoolItem], seen_ids: Collection[str], seen_templates: Collection[str]
) -> tuple[ServedItem, ...]:
    """Items as served to this learner: fresh exactly when neither the scenario nor its
    template was ever served to them before."""
    return tuple(
        ServedItem(item=i, fresh=i.id not in seen_ids and i.template_id not in seen_templates)
        for i in items
    )


def prepare_start(
    state: LearnerState, zone_name: str | None, now: datetime
) -> tuple[LearnerState, ClosedRecord | None]:
    """The first half of starting a round, before its items are chosen: close the open
    round under the zone and state it was played in (its streak day and skill are the
    ones it earned), then take the learner's zone if a change is allowed (None keeps the
    stored one). The next round is then composed from the state this returns, so a
    replacing start and a completion followed by a start choose the same difficulty."""
    state, closed = close_open_round(state, now)
    if zone_name is not None:
        state = with_time_zone(state, zone_name, now)
    return state, closed


def start(
    state: LearnerState,
    items: Sequence[ServedItem],
    *,
    round_id: str,
    now: datetime,
    corrections: bool = False,
    fix_it_slots: Mapping[str, str] | None = None,
) -> tuple[LearnerState, ClosedRecord | None]:
    """Close the open round if one is still open (prepare_start already closed it in the
    service), then open a new one of these items: with a correction phase when the client
    shows one, and `fix_it_slots` naming the open fix-it each of its items was chosen for
    (phishai.domain.progression.fixits.choose_items)."""
    state, closed = close_open_round(state, now)
    round_ = open_round(items, round_id=round_id, opened_at=now)
    slots = dict(fix_it_slots or {})
    ids = {s.item.id for s in items}
    open_ids = {f.id for f in state.fix_its}
    if not set(slots) <= ids or not set(slots.values()) <= open_ids:
        raise ValueError("fix-it places name items of the round and open fix-its")
    return (
        state.model_copy(
            update={
                "open_round": OpenRound(
                    round=round_,
                    xp_at_open=state.total_xp,
                    corrections={} if corrections else None,
                    fix_it_slots=slots,
                ),
                "served_count": state.served_count + len(items),
            }
        ),
        closed,
    )


def _served(open_: OpenRound, item_id: str) -> ServedItem:
    for served in open_.round.items:
        if served.item.id == item_id:
            return served
    raise RoundItemNotFoundError


def open_round_of(state: LearnerState, round_id: str) -> OpenRound:
    open_ = state.open_round
    if open_ is None or open_.round.id != round_id:
        raise RoundNotOpenError
    return open_


def _tally(state: LearnerState, answered: AnsweredItem, at: datetime) -> dict[str, object]:
    """What a fresh answer adds to the tallies, the recent calls and the review list."""
    item, correct = answered.item, answered.correct
    by_channel = dict(state.by_channel)
    channel = by_channel.get(item.channel, ChannelTally())
    by_channel[item.channel] = ChannelTally(
        answered=channel.answered + 1, correct=channel.correct + int(correct)
    )
    by_category = dict(state.by_category)
    if item.answer is Verdict.PHISHING:
        for category in item.categories:
            tally = by_category.get(category, CategoryTally())
            by_category[category] = CategoryTally(
                seen=tally.seen + 1, caught=tally.caught + int(correct)
            )
    assert answered.verdict is not None  # noqa: S101 - only answered items are tallied
    calls = (*state.recent_calls, Call(answer=item.answer, verdict=answered.verdict))
    reviews = state.reviews
    if not correct:
        kept = tuple(r for r in reviews if r.item_id != item.id)
        reviews = (ReviewEntry(item_id=item.id, missed_at=utc(at)), *kept)[:MAX_REVIEWS]
    return {
        "by_channel": by_channel,
        "by_category": by_category,
        "recent_calls": calls[-RECENT_CALLS:],
        "reviews": reviews,
    }


class AnswerOutcome(DomainModel):
    item: PoolItem
    recorded: RecordedAnswer
    new: bool  # False when the item had been answered already: nothing changed


def answer(
    state: LearnerState, *, round_id: str, item_id: str, verdict: Verdict, now: datetime
) -> tuple[LearnerState, AnswerOutcome]:
    """Record the first verdict for an item of the open round and pay its XP. A repeat
    returns the recorded answer and changes nothing. Raises RoundNotOpenError,
    RoundItemNotFoundError, and RoundExpiredError once the round has expired."""
    open_ = open_round_of(state, round_id)
    served = _served(open_, item_id)
    existing = open_.answers.get(item_id)
    if existing is not None:
        return state, AnswerOutcome(item=served.item, recorded=existing, new=False)
    if is_expired(open_.round, now):
        raise RoundExpiredError
    at = utc(now)
    # Items are all served when the round opens; an item's clock starts at the later of
    # the opening and the previous answer, so the time measured is the time spent on it.
    started = max([open_.round.opened_at, *(a.answered_at for a in open_.answers.values())])
    seconds = max(0.0, (at - started).total_seconds())
    answered = AnsweredItem(
        item=served.item, fresh=served.fresh, verdict=verdict, seconds_taken=seconds
    )
    slot = open_.fix_it_slots.get(item_id)
    if served.fresh:
        state, change = _score(
            state, served.item, verdict=verdict, at=at, round_id=round_id, slot=slot
        )
    else:
        change = unscored_change(state, served.item)
    state = _log(
        state,
        _entry(
            served,
            phase=AnswerPhase.FIRST,
            verdict=verdict,
            at=at,
            round_id=round_id,
            counted=served.fresh,
            seconds=seconds,
            fix_it_id=slot,
        ),
    )
    recorded = RecordedAnswer(
        verdict=verdict,
        seconds_taken=seconds,
        answered_at=at,
        xp=answer_xp(answered),
        module=change,
    )
    corrections = open_.corrections
    if corrections is not None and not answered.correct:
        corrections = {**corrections, item_id: Correction()}
    update: dict[str, object] = {
        "open_round": open_.model_copy(
            update={"answers": {**open_.answers, item_id: recorded}, "corrections": corrections}
        ),
        "total_xp": state.total_xp + recorded.xp,
    }
    if served.fresh:
        update |= _tally(state, answered, at)
    return state.model_copy(update=update), AnswerOutcome(
        item=served.item, recorded=recorded, new=True
    )


# The correction phase


class CorrectionPhase(StrEnum):
    ANSWERING = "answering"  # some item has no first answer yet
    CORRECTING = "correcting"  # every item has one; some answered wrongly are left
    DONE = "done"  # nothing left to correct


class RoundCorrections(DomainModel):
    phase: CorrectionPhase
    pending: tuple[str, ...]  # in round order


def corrections_of(
    round_: Round,
    answers: Mapping[str, RecordedAnswer],
    corrections: Mapping[str, Correction] | None,
) -> RoundCorrections | None:
    """The round's correction phase, or None when it has none."""
    if corrections is None:
        return None
    pending = tuple(
        s.item.id
        for s in round_.items
        if (c := corrections.get(s.item.id)) is not None and c.corrected_at is None
    )
    if len(answers) < len(round_.items):
        phase = CorrectionPhase.ANSWERING
    else:
        phase = CorrectionPhase.CORRECTING if pending else CorrectionPhase.DONE
    return RoundCorrections(phase=phase, pending=pending)


class CorrectionOutcome(DomainModel):
    item: PoolItem
    attempt: Annotated[int, Field(ge=1)]
    verdict: Verdict
    correct: bool


def recorded_correction(
    item: PoolItem, correction: Correction, attempt: int
) -> CorrectionOutcome | None:
    """What was recorded for this attempt, or None when it is not recorded yet. Every
    attempt before the right one was wrong, and with two verdicts a wrong one is the
    other verdict, so attempts need no more storage than their count. Once corrected, every
    attempt returns the right one."""
    if correction.corrected_at is not None and attempt >= correction.attempts:
        return CorrectionOutcome(
            item=item, attempt=correction.attempts, verdict=item.answer, correct=True
        )
    if attempt <= correction.attempts:
        wrong = next(v for v in Verdict if v is not item.answer)
        return CorrectionOutcome(item=item, attempt=attempt, verdict=wrong, correct=False)
    return None


def correct(
    state: LearnerState,
    *,
    round_id: str,
    item_id: str,
    verdict: Verdict,
    attempt: int,
    now: datetime,
) -> tuple[LearnerState, CorrectionOutcome]:
    """Answer again an item answered wrongly in a round with a correction phase, once every
    item has its first answer. Earns nothing and counts nowhere (no XP, module record,
    tally, skill or achievement): the answer was shown. A right one clears the item and
    records that its fix-it was seen. A repeat of a recorded attempt returns it. Raises
    RoundNotOpenError, RoundItemNotFoundError, CorrectionNotOpenError, RoundExpiredError."""
    open_ = open_round_of(state, round_id)
    served = _served(open_, item_id)
    corrections = open_.corrections
    if corrections is None or item_id not in corrections:
        raise CorrectionNotOpenError
    existing = corrections[item_id]
    replay = recorded_correction(served.item, existing, attempt)
    if replay is not None:
        return state, replay
    if attempt != existing.attempts + 1 or len(open_.answers) < len(open_.round.items):
        raise CorrectionNotOpenError
    if is_expired(open_.round, now):
        raise RoundExpiredError
    at = utc(now)
    right = verdict is served.item.answer
    updated = Correction(attempts=attempt, corrected_at=at if right else None)
    state = state.model_copy(
        update={
            "open_round": open_.model_copy(
                update={"corrections": {**corrections, item_id: updated}}
            )
        }
    )
    state = _log(
        state,
        _entry(
            served,
            phase=AnswerPhase.CORRECTION,
            verdict=verdict,
            at=at,
            round_id=round_id,
            counted=False,
            attempt=attempt,
        ),
    )
    if right:
        state = _seen(state, item_id, at, fx.SeenBy.CORRECTED)
    return state, CorrectionOutcome(
        item=served.item, attempt=attempt, verdict=verdict, correct=right
    )


def ensure_completable(state: LearnerState, round_id: str, now: datetime) -> None:
    """Refuse to complete an open round, not expired, whose every item has its first answer
    while some answered wrongly are still to be answered right again. Completing earlier
    abandons the round as before; once it has expired it closes as abandoned."""
    open_ = state.open_round
    if open_ is None or open_.round.id != round_id or is_expired(open_.round, now):
        return
    phase = corrections_of(open_.round, open_.answers, open_.corrections)
    if phase is not None and phase.phase is CorrectionPhase.CORRECTING:
        raise CorrectionsPendingError


# Reviews and analyses


def pending_reviews(state: LearnerState) -> tuple[ReviewEntry, ...]:
    return tuple(r for r in state.reviews if r.pending)[:REVIEW_PAGE]


def find_review(state: LearnerState, item_id: str) -> ReviewEntry:
    for entry in state.reviews:
        if entry.item_id == item_id:
            return entry
    raise ReviewItemNotFoundError


def review(
    state: LearnerState, item: PoolItem, verdict: Verdict, now: datetime
) -> tuple[LearnerState, ReviewOutcome]:
    """Grade a review of a past miss. A correct review is recorded once and pays review XP
    within the daily limit; repeating it returns the recorded outcome. A wrong review pays
    nothing and leaves the item to review again. Reviews move nothing else: a review item
    is never fresh."""
    entry = find_review(state, item.id)
    if entry.outcome is not None:
        return state, entry.outcome
    at = utc(now)
    answered = AnsweredItem(item=item, fresh=False, verdict=verdict, seconds_taken=0.0)
    payout = review_xp(answered, ledger=state.ledger, at=at, zone=state.zone)
    outcome = ReviewOutcome(verdict=verdict, correct=answered.correct, xp=payout.xp, at=at)
    logged = _entry(
        ServedItem(item=item, fresh=False),
        phase=AnswerPhase.REVIEW,
        verdict=verdict,
        at=at,
        round_id=None,
        counted=False,
    )
    update: dict[str, object] = {
        "ledger": payout.ledger,
        "total_xp": state.total_xp + payout.xp,
        "outbox": state.outbox.with_answer(logged),
    }
    if outcome.correct:
        update["reviews"] = tuple(
            r.model_copy(update={"outcome": outcome}) if r.item_id == item.id else r
            for r in state.reviews
        )
    return state.model_copy(update=update), outcome


class AnalysisAward(DomainModel):
    xp_awarded: Count
    achievements_earned: tuple[AchievementView, ...]
    level: LevelProgress
    levels_gained: tuple[int, ...]


def record_analysis(state: LearnerState, now: datetime) -> tuple[LearnerState, AnalysisAward]:
    payout = analysis_xp(ledger=state.ledger, at=utc(now), zone=state.zone)
    awarded = ach.award(ach.record_analysis(state.achievements))
    return state.model_copy(
        update={
            "ledger": payout.ledger,
            "total_xp": state.total_xp + payout.xp,
            "achievements": awarded.stats,
        }
    ), AnalysisAward(
        xp_awarded=payout.xp,
        achievements_earned=_earned_views(awarded.new),
        level=level_progress(state.total_xp + payout.xp),
        levels_gained=levels_gained(state.total_xp, state.total_xp + payout.xp),
    )


# Reading


def weakest_categories(state: LearnerState) -> tuple[IndicatorCategory, ...]:
    """Every category generation can still teach (EMITTED_CATEGORIES), weakest first: by
    smoothed miss rate (missed + 1) / (seen + 2), as phishai.domain.generation ranks
    indicators, so a category the learner keeps missing comes first, unseen ones next and
    mastered ones last. A retired category is never a weakness: no new item carries it, so
    the learner could never improve on it."""
    order = list(EMITTED_CATEGORIES)

    def rank(category: IndicatorCategory) -> tuple[float, int, int]:
        tally = state.by_category.get(category, CategoryTally())
        return (
            -(tally.seen - tally.caught + 1) / (tally.seen + 2),
            tally.seen,
            order.index(category),
        )

    return tuple(sorted(order, key=rank))


def _accuracy_order(state: LearnerState) -> tuple[IndicatorCategory, ...]:
    """Per category accuracy lists every category the learner has met: the ones still
    taught weakest first, then any other in taxonomy order (a retired one stays readable)."""
    taught = weakest_categories(state)
    return (*taught, *(c for c in IndicatorCategory if c not in taught))


class StreakSnapshot(DomainModel):
    days: Count
    longest: Count
    status: StreakStatus
    freeze_available_this_week: bool


class CategoryAccuracy(DomainModel):
    category: IndicatorCategory
    seen: Count
    caught: Count


class TodayLimits(DomainModel):
    review_xp_left: Count
    analysis_xp_left: Count


class RecordAnswerView(DomainModel):
    correct: bool
    tier: Tier


class ModuleRecordView(DomainModel):
    phishing: tuple[RecordAnswerView, ...]
    genuine: tuple[RecordAnswerView, ...]


class ModuleHistoryView(DomainModel):
    phishing_answered: Count
    phishing_caught: Count
    genuine_answered: Count
    genuine_flagged: Count


class ModuleView(DomainModel):
    """A module's score and what stands between it and Mastered (contract: ModuleScore)."""

    module: ScenarioType
    name: str
    score: Score | None
    status: md.ModuleStatus
    pass_mark: int
    answers_to_show: Count
    record: ModuleRecordView
    history: ModuleHistoryView
    history_bar_met: bool
    capped: bool
    cap_reasons: tuple[md.CapReason, ...]
    missing: md.Missing
    open_fix_its: Count
    first_proficient_at: Instant | None = None
    mastered_at: Instant | None = None
    last_evidence_at: Instant | None = None
    rules_version: int


def _record_answer(answer: md.RecordAnswer) -> RecordAnswerView:
    return RecordAnswerView(correct=answer.correct, tier=answer.tier)


def module_view(state: LearnerState, module: ScenarioType) -> ModuleView:
    record = state.module(module)
    open_count = state.open_fix_its(module)
    assessment = md.assess(record, open_count)
    rules = md.DEFAULT_MODULE_RULES
    return ModuleView(
        module=module,
        name=md.MODULE_NAMES[module],
        score=assessment.score,
        status=record.status,
        pass_mark=rules.pass_mark,
        answers_to_show=assessment.answers_to_show,
        record=ModuleRecordView(
            phishing=tuple(
                RecordAnswerView(correct=a.correct, tier=a.tier) for a in record.phishing
            ),
            genuine=tuple(RecordAnswerView(correct=a.correct, tier=a.tier) for a in record.genuine),
        ),
        history=ModuleHistoryView(
            phishing_answered=record.phishing_history.answered,
            phishing_caught=record.phishing_history.correct,
            genuine_answered=record.genuine_history.answered,
            genuine_flagged=record.genuine_history.answered - record.genuine_history.correct,
        ),
        history_bar_met=assessment.history_bar_met,
        capped=assessment.capped,
        cap_reasons=assessment.cap_reasons,
        missing=assessment.missing,
        open_fix_its=open_count,
        first_proficient_at=record.first_proficient_at,
        mastered_at=record.mastered_at,
        last_evidence_at=record.last_evidence_at,
        rules_version=rules.version,
    )


class FixItSummary(DomainModel):
    open: Count
    see_why: Count
    ready: Count


def fix_it_summary(
    state: LearnerState, now: datetime, candidates: Sequence[PoolItem] | None = None
) -> FixItSummary:
    zone = state.zone
    states = [fx.state_of(f, now, zone, candidates) for f in state.fix_its]
    return FixItSummary(
        open=len(states),
        see_why=states.count(fx.FixItState.SEE_WHY),
        ready=states.count(fx.FixItState.READY),
    )


class Progression(DomainModel):
    total_xp: Count
    level: LevelProgress
    streak: StreakSnapshot
    achievements: tuple[AchievementView, ...]
    by_channel: Mapping[ScenarioType, ChannelTally]
    by_category: tuple[CategoryAccuracy, ...]
    calibration: Calibration
    today: TodayLimits
    time_zone: Text
    modules: tuple[ModuleView, ...]
    fix_its: FixItSummary


def progression(
    state: LearnerState, now: datetime, candidates: Sequence[PoolItem] | None = None
) -> Progression:
    """The progress page, in the learner's stored zone, at `now`. Reads only. `candidates`
    are the practice items new to the learner, which say whether a fix-it can be served."""
    zone = state.zone
    view = streak_status(state.streak, now, zone)
    earned = set(state.achievements.earned)
    ledger = open_day(state.ledger, now, zone)
    return Progression(
        total_xp=state.total_xp,
        level=level_progress(state.total_xp),
        streak=StreakSnapshot(
            days=view.days,
            longest=view.longest,
            status=view.status,
            freeze_available_this_week=view.freeze_available_this_week,
        ),
        achievements=tuple(
            AchievementView.of(a, earned=a.id in earned)
            for a in ach.ACHIEVEMENTS
            if a.id in earned or not a.hidden
        ),
        by_channel={c: state.by_channel.get(c, ChannelTally()) for c in ScenarioType},
        by_category=tuple(
            CategoryAccuracy(category=c, seen=t.seen, caught=t.caught)
            for c in _accuracy_order(state)
            if (t := state.by_category.get(c)) is not None and t.seen > 0
        ),
        calibration=calibration_of_calls([(c.answer, c.verdict) for c in state.recent_calls]),
        today=TodayLimits(
            review_xp_left=max(0, DEFAULT_XP_RULES.review_daily_limit - ledger.reviews),
            analysis_xp_left=max(0, DEFAULT_XP_RULES.analysis_daily_limit - ledger.analyses),
        ),
        time_zone=state.time_zone,
        modules=tuple(module_view(state, m) for m in md.MODULES),
        fix_its=fix_it_summary(state, now, candidates),
    )
