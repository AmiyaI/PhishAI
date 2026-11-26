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

from collections.abc import Callable, Collection, Mapping, Sequence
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
from phishai.domain.progression.days import DayMark, Instant, day_step, mark_day, utc
from phishai.domain.progression.items import (
    AnsweredItem,
    Count,
    PoolItem,
    Revisit,
    Seconds,
    Tier,
)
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
from phishai.domain.progression.standing import DEFAULT_REVISIT_RULES, RevisitRules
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
# Wrong attempts at one correction or one review (each shown the answer) logged one by one.
# Past them a wrong attempt is still recorded (counted in `attempts`, and replayed by
# number) but not logged, so what one item can log stays bounded; the next number is
# always accepted, and the right one is always recorded and logged, whatever its number.
LOGGED_WRONG_ATTEMPTS = 20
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
    has its first answer, or the item's first answer was right. Nothing was recorded."""


class AttemptOutOfStepError(PhishAIError):
    """A numbered attempt (a correction or a review) that is neither the next one nor a
    retry of a recorded one: it skips a number, or names a recorded attempt with the other
    verdict (another device answered first). Nothing was recorded; `attempts` is how many
    are recorded, so the next is attempts + 1."""

    def __init__(self, attempts: int) -> None:
        super().__init__("attempt out of step")
        self.attempts = attempts


class CorrectionsPendingError(PhishAIError):
    """The round has items to answer right again before it can be completed."""


class FixItNotFoundError(PhishAIError):
    """No fix-it of that item is open."""


class FixItCheckNotReadyError(PhishAIError):
    """No fix-it check can start now: no open fix-it (or not the one named) has its first
    step done, a later day and its wait behind it, and a pair of new items to serve."""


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


class RoundKind(StrEnum):
    PRACTICE = "practice"  # an ordinary round of new items
    FIX_IT_CHECK = "fix_it_check"  # the two items of one fix-it's check


class FixItCheckOf(DomainModel):
    """What makes a round a fix-it check: the fix-it, its similar item and its contrast.

    A check's answers count for its fix-it only, never in the module's record (nor XP, the
    tallies, the skill estimate or achievements). Both items are shown and exactly one is
    phishing, so an answer in a check is a forced choice between two, better informed than
    an answer on its own, and a learner free to answer either first could pick the one
    they are surer of or the kind they want in the record (second review, S2)."""

    fix_it_id: Text
    similar_id: Text
    contrast_id: Text

    @property
    def ids(self) -> tuple[str, str]:
        return (self.similar_id, self.contrast_id)


class OpenRound(DomainModel):
    round: Round
    answers: dict[str, RecordedAnswer] = Field(default_factory=dict)
    xp_at_open: Count  # total XP when it opened, for the levels the round reached
    # None: no correction phase (a client that does not show one). Otherwise the items
    # answered wrongly so far, each to answer right again before the round can finish.
    corrections: dict[str, Correction] | None = None
    check: FixItCheckOf | None = None  # set for a fix-it check; never shown before grading

    @property
    def kind(self) -> RoundKind:
        return RoundKind.PRACTICE if self.check is None else RoundKind.FIX_IT_CHECK

    def counts(self, served: ServedItem) -> bool:
        """Whether this item's first answer enters its module's record (and pays, tallies
        and moves the skill estimate): a new item or a spaced revisit of an ordinary round;
        a check's never do (FixItCheckOf)."""
        return served.counts_as_new and self.check is None


class ReviewOutcome(DomainModel):
    verdict: Verdict
    correct: bool
    xp: Count
    at: Instant


class ReviewEntry(DomainModel):
    item_id: Text
    missed_at: Instant
    outcome: ReviewOutcome | None = None  # set once reviewed correctly
    # Attempts so far (the right one last, when there is one): every attempt before the
    # right one was wrong, so a retried attempt is answered from this count alone.
    attempts: Count = 0
    wrong_logged_on: DayMark | None = None  # a wrong review is logged once a learner day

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
    check: FixItCheckOf | None = None

    @property
    def kind(self) -> RoundKind:
        return RoundKind.PRACTICE if self.check is None else RoundKind.FIX_IT_CHECK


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
    """A log entry. `new` is whether the item was new to the learner when served; `counted`
    whether this answer entered its module's record."""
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
        revisit=served.revisit,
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
    contrast_item_id: str | None = None,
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
        contrast_item_id=contrast_item_id,
    )


def pending_answers(state: LearnerState, module: ScenarioType, exclude: str | None = None) -> int:
    """The open round's items of this module that would count as wrong if it closed now:
    unanswered items that count (`OpenRound.counts`), but `exclude`, the item being
    answered. While there are any, the module is not granted Mastered."""
    open_ = state.open_round
    if open_ is None:
        return 0
    return sum(
        1
        for served in open_.round.items
        if served.item.channel is module
        and served.item.id not in open_.answers
        and served.item.id != exclude
        and open_.counts(served)
    )


def _decided(
    state: LearnerState,
    module: ScenarioType,
    *,
    at: datetime,
    fix_it_events: Sequence[tuple[ModuleEventKind, str]],
    round_id: str | None,
    item_id: str | None,
    exclude: str | None = None,
    contrast_item_id: str | None = None,
) -> tuple[LearnerState, md.Decision]:
    """The state with the module decided again, and the events: the fix-it events given,
    then a status change if there was one. The only place a module is decided, and so the
    only place a permanent milestone (the first Proficient, Mastered) can be stamped: the
    caller enters every change its transition makes to the module's record and fix-its in
    `state` first (`_enter`), so a decision only ever sees the state the transition leaves,
    never one step of several (settling a round enters all its unanswered items, then
    decides each module once). `md.decide` stamps nothing while an item of the module is
    pending in the open round (`pending_answers`, but `exclude`, the item being answered)."""
    record = state.module(module)
    decision = md.decide(
        record,
        state.open_fix_its(module),
        at,
        pending=pending_answers(state, module, exclude),
    )
    events = [
        _module_event(
            kind,
            decision,
            module,
            at,
            round_id=round_id,
            item_id=item_id or f,
            fix_it_id=f,
            contrast_item_id=contrast_item_id,
        )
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
            "outbox": state.outbox.with_events(*events),
        }
    ), decision


def _enter(
    state: LearnerState,
    item: PoolItem,
    *,
    verdict: Verdict | None,
    at: datetime,
    round_id: str,
    revisit: bool,
) -> tuple[LearnerState, bool]:
    """A first answer that counts (None: left unanswered, scored as wrong) entered in its
    module's record, and a fix-it opened when it is wrong, a spaced revisit's as any
    other's (`revisit` keeps it out of the module's history, md.record_answer). Decides
    nothing: the caller decides the module once its transition has entered everything
    (`_decided`). Returns the state and whether a fix-it was opened."""
    correct = verdict is item.answer
    record = md.record_answer(
        state.module(item.channel), item, correct=correct, at=at, revisit=revisit
    )
    fix_its = state.fix_its
    opened = not correct and all(f.id != item.id for f in fix_its)
    if opened:
        cause = fx.FixItCause.WRONG if verdict is not None else fx.FixItCause.UNANSWERED
        fix_its = (
            *fix_its,
            fx.open_fix_it(
                item, cause=cause, at=at, zone=state.zone, round_id=round_id, verdict=verdict
            ),
        )
    return state.model_copy(
        update={"modules": {**state.modules, item.channel: record}, "fix_its": fix_its}
    ), opened


def _score(
    state: LearnerState,
    served: ServedItem,
    *,
    verdict: Verdict,
    at: datetime,
    round_id: str,
) -> tuple[LearnerState, ModuleChange]:
    """One answered item that counts, entered and its module decided."""
    item = served.item
    module = item.channel
    before_record = state.module(module)
    before = md.assess(before_record, state.open_fix_its(module))
    state, opened = _enter(
        state,
        item,
        verdict=verdict,
        at=at,
        round_id=round_id,
        revisit=served.revisit is not None,
    )
    state, decision = _decided(
        state,
        module,
        at=at,
        fix_it_events=[(ModuleEventKind.FIX_IT_OPENED, item.id)] if opened else [],
        round_id=round_id,
        item_id=item.id,
        exclude=item.id,
    )
    return state, ModuleChange(
        module=module,
        score_before=before.score,
        score_after=decision.assessment.score,
        status_before=before_record.status,
        status_after=decision.record.status,
        counted=True,
        fix_it_opened=opened,
    )


def _resolve_check(
    state: LearnerState, open_: OpenRound, at: datetime
) -> tuple[LearnerState, bool]:
    """A fix-it check whose two items are both answered, or whose round closes: the fix-it
    closes when both first answers were right (on a later day than the mistake and past its
    wait, which starting the check already required), and otherwise records a failed try.
    Returns the state and whether the fix-it closed."""
    check = open_.check
    assert check is not None  # noqa: S101 - only a check round is resolved
    found = next((f for f in state.fix_its if f.id == check.fix_it_id), None)
    if found is None:
        return state, False
    items = {s.item.id: s.item for s in open_.round.items}
    both_right = all(
        (a := open_.answers.get(i)) is not None and a.verdict is items[i].answer for i in check.ids
    )
    cleared = both_right and fx.is_ready(found, at)
    state = _check_history(state, open_)
    if cleared:
        fix_its = tuple(f for f in state.fix_its if f.id != found.id)
        kind = ModuleEventKind.FIX_IT_CLEARED
    else:
        fix_its = tuple(
            fx.failed(f, at, state.zone) if f.id == found.id else f for f in state.fix_its
        )
        kind = ModuleEventKind.FIX_IT_FAILED
    state, _ = _decided(
        state.model_copy(update={"fix_its": fix_its}),
        found.module,
        at=at,
        fix_it_events=[(kind, found.id)],
        round_id=open_.round.id,
        item_id=check.similar_id,
        contrast_item_id=check.contrast_id,
    )
    return state, cleared


def _check_history(state: LearnerState, open_: OpenRound) -> LearnerState:
    """A resolved check's answers that enter the module's history (fixits.CheckHistory, read
    when the check resolves): with FIRST, its first answer, or the item served first, as
    wrong, when none was given (so leaving a check unanswered never keeps a guess out of
    it); with BOTH, both, an unanswered one as wrong. Only new items: a returning pair's
    premises were met, and revisits never enter the history."""
    rule = fx.DEFAULT_FIX_IT_RULES.history
    served = [s for s in open_.round.items if s.fresh]
    if rule is fx.CheckHistory.NONE or len(served) != len(open_.round.items):
        return state
    if rule is fx.CheckHistory.FIRST:
        answered = sorted(
            (a.answered_at, n, s)
            for n, s in enumerate(served)
            if (a := open_.answers.get(s.item.id))
        )
        served = [answered[0][2] if answered else served[0]]
    modules = dict(state.modules)
    for s in served:
        recorded = open_.answers.get(s.item.id)
        correct = recorded is not None and recorded.verdict is s.item.answer
        modules[s.item.channel] = md.record_check_answer(
            modules.get(s.item.channel, md.ModuleRecord()), s.item, correct=correct
        )
    return state.model_copy(update={"modules": modules})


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
        state.model_copy(update={"fix_its": fix_its}),
        found.module,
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
            state.model_copy(update={"fix_its": tuple(fix_its)}),
            item.channel,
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


def _finished_at(open_: OpenRound, *, corrections_required: bool = True) -> datetime | None:
    """The instant of the last answer (or correction, in a round with a correction phase
    that is required) when every item was answered, and every correction made, before
    expiry."""
    round_ = open_.round
    if len(open_.answers) != len(round_.items):
        return None
    if corrections_required and _corrections_left(open_):
        return None
    times = [a.answered_at for a in open_.answers.values()]
    if corrections_required:
        times += [c.corrected_at for c in (open_.corrections or {}).values() if c.corrected_at]
    last = max(times)
    return last if last <= round_.expires_at else None


def _score_unanswered(state: LearnerState, open_: OpenRound, at: datetime) -> LearnerState:
    """Every item of a closing round left unanswered: logged, and when it counts, scored as
    wrong in its module (it opens a fix-it). A check left unfinished fails its fix-it. All
    of them are entered before any module is decided, so the decision (and any milestone)
    is taken on the settled state, never on the way through the penalties."""
    round_id = open_.round.id
    opened: dict[ScenarioType, list[tuple[ModuleEventKind, str]]] = {}
    for served in open_.round.items:
        if served.item.id in open_.answers:
            continue
        counts = open_.counts(served)
        if counts:
            state, new_fix_it = _enter(
                state,
                served.item,
                verdict=None,
                at=at,
                round_id=round_id,
                revisit=served.revisit is not None,
            )
            events = opened.setdefault(served.item.channel, [])
            if new_fix_it:
                events.append((ModuleEventKind.FIX_IT_OPENED, served.item.id))
        state = _log(
            state,
            _entry(
                served,
                phase=AnswerPhase.UNANSWERED,
                verdict=None,
                at=at,
                round_id=round_id,
                counted=counts,
                fix_it_id=open_.check.fix_it_id if open_.check else None,
            ),
        )
    for module, events in opened.items():
        state, _ = _decided(
            state, module, at=at, fix_it_events=events, round_id=round_id, item_id=None
        )
    if open_.check is not None and len(open_.answers) < len(open_.round.items):
        state, _ = _resolve_check(state, open_, at)
    return state


def _as_counted(open_: OpenRound) -> Round:
    """The round with only the items whose answers count marked fresh, for the rules that
    read a closed round (skill, achievements, the round's status)."""
    return open_.round.model_copy(
        update={
            "items": tuple(
                s.model_copy(update={"fresh": open_.counts(s)}) for s in open_.round.items
            )
        }
    )


def close_open_round(
    state: LearnerState, now: datetime, *, corrections_required: bool = True
) -> tuple[LearnerState, ClosedRecord | None]:
    """Close the open round (if any) and apply everything a closed round earns. It closes
    at its last answer when it was finished, else at `now`, and never later than its expiry:
    an expired round is settled as it stood when it expired, however late it is closed.
    `corrections_required` False completes a round with a correction phase as one without
    (a client that does not show the phase, Deploys and versions in docs/architecture.md)."""
    open_ = state.open_round
    if open_ is None:
        return state, None
    closed_at = _finished_at(open_, corrections_required=corrections_required) or min(
        max(utc(now), open_.round.opened_at), open_.round.expires_at
    )
    answers = {
        item_id: Answer(verdict=a.verdict, seconds_taken=a.seconds_taken)
        for item_id, a in open_.answers.items()
    }
    closed = close_round(_as_counted(open_), answers, closed_at).model_copy(
        update={"corrections_pending": corrections_required and _corrections_left(open_)}
    )
    # Out of the state first: nothing of a closing round is pending any more.
    state = _score_unanswered(state.model_copy(update={"open_round": None}), open_, closed_at)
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
        }
    )
    return new_state, ClosedRecord(
        round=open_.round,
        answers=open_.answers,
        summary=summary,
        corrections=open_.corrections,
        check=open_.check,
    )


def needs_settling(state: LearnerState, now: datetime) -> bool:
    return state.open_round is not None and is_expired(state.open_round.round, now)


def settle(state: LearnerState, now: datetime) -> tuple[LearnerState, ClosedRecord | None]:
    """An open round that expired before `now`, closed as it stood at its expiry: its
    unanswered items count as wrong and open fix-its dated at the expiry, not at the day the
    learner came back. Deterministic, so any read or write that finds an expired round can
    apply it and every one reaches the same state. Returns the state unchanged and None
    when nothing has expired."""
    if not needs_settling(state, now):
        return state, None
    assert state.open_round is not None  # noqa: S101 - needs_settling checked
    return close_open_round(state, state.open_round.round.expires_at)


def serve(
    items: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    revisits: Mapping[str, Revisit] | None = None,
) -> tuple[ServedItem, ...]:
    """Items as served to this learner: fresh exactly when neither the scenario nor its
    template was ever served to them before; a spaced revisit (`revisits`, by item id, as
    the composer chose them from standing.revisits_for_learner) carries what makes it one.
    An item named a revisit must be one: its premise met, the item itself never."""
    marks = revisits or {}
    served = []
    for i in items:
        fresh = i.id not in seen_ids and i.template_id not in seen_templates
        revisit = marks.get(i.id)
        if revisit is not None and (fresh or i.id in seen_ids):
            raise ValueError("a revisit serves another item of a premise the learner met")
        served.append(ServedItem(item=i, fresh=fresh, revisit=revisit))
    return tuple(served)


def templates_in_view(state: LearnerState, items: Mapping[str, PoolItem]) -> frozenset[str]:
    """The templates whose item is still on one of the learner's lists, which a spaced
    revisit never serves (standing.revisits_for_learner): every open fix-it (its list
    shows the item with its answer) and every pending review (it can be answered again,
    which shows the answer). `items` are the pool's descriptors by id; a review whose item
    the pool does not hold names no template."""
    shown = {f.template_id for f in state.fix_its}
    shown |= {
        items[r.item_id].template_id for r in state.reviews if r.pending and r.item_id in items
    }
    return frozenset(shown)


def revisit_modules(
    state: LearnerState, rules: RevisitRules = DEFAULT_REVISIT_RULES
) -> frozenset[ScenarioType]:
    """The modules whose premises may come back as spaced revisits: those whose history
    holds at least `rules.history_min` new answers of each kind (RevisitRules)."""
    return frozenset(
        module
        for module in md.MODULES
        if min(
            state.module(module).phishing_history.answered,
            state.module(module).genuine_history.answered,
        )
        >= rules.history_min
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
    check: FixItCheckOf | None = None,
) -> tuple[LearnerState, ClosedRecord | None]:
    """Close the open round if one is still open (prepare_start already closed it in the
    service), then open a new one of these items: with a correction phase when the client
    shows one, and as the fix-it check `check` when it is one (its two items are the
    round's, both new or both spaced revisits (a returning pair, fixits.holds), never one of
    each, never of the fix-it's own premise, and its fix-it is open and ready)."""
    state, closed = close_open_round(state, now)
    round_ = open_round(items, round_id=round_id, opened_at=now)
    if check is not None:
        fix_it = next((f for f in state.fix_its if f.id == check.fix_it_id), None)
        new = all(s.fresh for s in items)
        returning = all(s.revisit is not None for s in items)
        if (
            {s.item.id for s in items} != set(check.ids)
            or not (new or returning)
            or fix_it is None
            or any(s.item.template_id == fix_it.template_id for s in items)
            or not fx.is_ready(fix_it, now)
        ):
            raise ValueError(
                "a check serves its two new items, or a returning pair, for an open, ready fix-it"
            )
    return (
        state.model_copy(
            update={
                "open_round": OpenRound(
                    round=round_,
                    xp_at_open=state.total_xp,
                    corrections={} if corrections else None,
                    check=check,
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


def open_round_is(state: LearnerState, round_id: str | None) -> bool:
    """Whether the learner's open round is the one named (None: whether none is open)."""
    open_ = state.open_round
    return (open_.round.id if open_ is not None else None) == round_id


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
    check = open_.check
    counts = open_.counts(served)  # never in a check
    answered = AnsweredItem(item=served.item, fresh=counts, verdict=verdict, seconds_taken=seconds)
    if counts:
        state, change = _score(state, served, verdict=verdict, at=at, round_id=round_id)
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
            counted=counts,
            seconds=seconds,
            fix_it_id=check.fix_it_id if check else None,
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
    open_ = open_.model_copy(
        update={"answers": {**open_.answers, item_id: recorded}, "corrections": corrections}
    )
    update: dict[str, object] = {"open_round": open_, "total_xp": state.total_xp + recorded.xp}
    if counts:
        update |= _tally(state, answered, at)
    state = state.model_copy(update=update)
    if check is not None and len(open_.answers) == len(open_.round.items):
        # The check's second answer: graded, so the fix-it can now be decided and shown.
        state, cleared = _resolve_check(state, open_, at)
        after = unscored_change(state, served.item)
        recorded = recorded.model_copy(
            update={
                "module": change.model_copy(
                    update={
                        "score_after": after.score_after,
                        "status_after": after.status_after,
                        "fix_it_cleared": cleared,
                    }
                )
            }
        )
        open_ = open_.model_copy(update={"answers": {**open_.answers, item_id: recorded}})
        state = state.model_copy(update={"open_round": open_})
    return state, AnswerOutcome(item=served.item, recorded=recorded, new=True)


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


def _recorded_attempt[R](
    attempt: int,
    verdict: Verdict,
    *,
    recorded: int,
    right: Verdict,
    outcome: R | None,
    wrong: Callable[[int], R],
) -> R | None:
    """The one replay rule of numbered attempts (corrections and reviews). Every attempt
    before the right one was wrong, and with two verdicts a wrong one is the other, so the
    count of attempts (`recorded`) and the right one's outcome (None while there is none)
    are all that is stored. A request is a retry exactly when it names a recorded attempt
    with the verdict recorded for it, and it returns what was recorded (`wrong(n)` for a
    wrong one). One that names a recorded attempt with the other verdict comes from a
    client out of step (another device answered first): AttemptOutOfStepError, so it is
    never answered as a retry of an answer it did not give. Once the right one is
    recorded, a later number returns it (the item is done). None: a new attempt."""
    if outcome is not None and attempt >= recorded:
        if attempt == recorded and verdict is not right:
            raise AttemptOutOfStepError(recorded)
        return outcome
    if attempt <= recorded:
        if verdict is right:
            raise AttemptOutOfStepError(recorded)
        return wrong(attempt)
    return None


def recorded_correction(
    item: PoolItem, correction: Correction, attempt: int, verdict: Verdict
) -> CorrectionOutcome | None:
    """What was recorded for this attempt (`_recorded_attempt`), or None when it is new."""
    right = (
        CorrectionOutcome(item=item, attempt=correction.attempts, verdict=item.answer, correct=True)
        if correction.corrected_at is not None
        else None
    )
    return _recorded_attempt(
        attempt,
        verdict,
        recorded=correction.attempts,
        right=item.answer,
        outcome=right,
        wrong=lambda n: CorrectionOutcome(item=item, attempt=n, verdict=verdict, correct=False),
    )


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
    records that its fix-it was seen. A retry of a recorded attempt returns it
    (`_recorded_attempt`). The next number is always accepted; a wrong one past
    LOGGED_WRONG_ATTEMPTS is recorded (counted) but not logged, a right one always is.
    Raises RoundNotOpenError, RoundItemNotFoundError, CorrectionNotOpenError,
    AttemptOutOfStepError, RoundExpiredError."""
    open_ = open_round_of(state, round_id)
    served = _served(open_, item_id)
    corrections = open_.corrections
    if corrections is None or item_id not in corrections:
        raise CorrectionNotOpenError
    existing = corrections[item_id]
    replay = recorded_correction(served.item, existing, attempt, verdict)
    if replay is not None:
        return state, replay
    if len(open_.answers) < len(open_.round.items):
        raise CorrectionNotOpenError
    if attempt != existing.attempts + 1:
        raise AttemptOutOfStepError(existing.attempts)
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
    if right or attempt <= LOGGED_WRONG_ATTEMPTS:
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


def ensure_completable(
    state: LearnerState, round_id: str, now: datetime, *, corrections: bool = True
) -> None:
    """Refuse to complete an open round, not expired, whose every item has its first answer
    while some answered wrongly are still to be answered right again, when the completing
    client shows the correction phase (`corrections`). Completing earlier abandons the round
    as before; once it has expired it closes as abandoned. A client that does not show the
    phase completes the round as one without it (close_open_round)."""
    open_ = state.open_round
    if (
        not corrections
        or open_ is None
        or open_.round.id != round_id
        or is_expired(open_.round, now)
    ):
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


class ReviewGrade(DomainModel):
    """A review attempt as graded (or as recorded, for a retried attempt)."""

    verdict: Verdict
    correct: bool
    xp: Count
    attempt: Annotated[int, Field(ge=1)]


def recorded_review(
    item: PoolItem, entry: ReviewEntry, attempt: int, verdict: Verdict
) -> ReviewGrade | None:
    """What was recorded for this attempt (`_recorded_attempt`), or None when it is new."""
    outcome = entry.outcome
    right = (
        ReviewGrade(
            verdict=outcome.verdict, correct=True, xp=outcome.xp, attempt=max(1, entry.attempts)
        )
        if outcome is not None
        else None
    )
    return _recorded_attempt(
        attempt,
        verdict,
        recorded=entry.attempts,
        right=item.answer,
        outcome=right,
        wrong=lambda n: ReviewGrade(verdict=verdict, correct=False, xp=0, attempt=n),
    )


def review(
    state: LearnerState,
    item: PoolItem,
    verdict: Verdict,
    now: datetime,
    attempt: int | None = None,
) -> tuple[LearnerState, ReviewGrade]:
    """Grade a review of a past miss. Each attempt is numbered (1, 2, ...), as corrections
    are, by the replay rule of `_recorded_attempt`: a retry of a recorded attempt returns
    what was recorded and changes nothing, and one that skips a number or names a recorded
    attempt with the other verdict raises AttemptOutOfStepError (the review list shows how
    many are recorded). The next number is always accepted. Every numbered attempt is
    logged exactly once, except a wrong one past LOGGED_WRONG_ATTEMPTS, which is recorded
    (counted) but not logged. A request without a number (a client before 1.7.0) cannot
    be told from its own retry, so it is graded as the next attempt (or, once reviewed
    right, gets the recorded outcome), and a wrong one is logged at most once per item per
    learner day (and never past the bound): a retry the same day is not logged twice, and
    one on a later day is logged as another attempt. A correct review is
    recorded and logged once and pays review XP within the daily limit. A wrong one pays
    nothing and leaves the item to review again. Reviews move nothing else: a review item
    is never fresh, and a review never closes a fix-it (its answer was shown)."""
    entry = find_review(state, item.id)
    if attempt is None:
        number = entry.attempts + int(entry.outcome is None)
        if entry.outcome is not None:
            replay = recorded_review(item, entry, number, entry.outcome.verdict)
            assert replay is not None  # noqa: S101 - a recorded right review replays
            return state, replay
    else:
        number = attempt
        replay = recorded_review(item, entry, number, verdict)
        if replay is not None:
            return state, replay
        if number != entry.attempts + 1:
            raise AttemptOutOfStepError(entry.attempts)
    at = utc(now)
    zone = state.zone
    answered = AnsweredItem(item=item, fresh=False, verdict=verdict, seconds_taken=0.0)
    payout = review_xp(answered, ledger=state.ledger, at=at, zone=zone)
    updated = entry.model_copy(update={"attempts": number})
    log = answered.correct or (
        number <= LOGGED_WRONG_ATTEMPTS
        and (
            attempt is not None
            or entry.wrong_logged_on is None
            or day_step(entry.wrong_logged_on, at, zone).new
        )
    )
    if answered.correct:
        updated = updated.model_copy(
            update={"outcome": ReviewOutcome(verdict=verdict, correct=True, xp=payout.xp, at=at)}
        )
    elif log:
        updated = updated.model_copy(update={"wrong_logged_on": mark_day(at, zone)})
    outbox = state.outbox
    if log:
        outbox = outbox.with_answer(
            _entry(
                ServedItem(item=item, fresh=False),
                phase=AnswerPhase.REVIEW,
                verdict=verdict,
                at=at,
                round_id=None,
                counted=False,
                attempt=number,
            )
        )
    return state.model_copy(
        update={
            "ledger": payout.ledger,
            "total_xp": state.total_xp + payout.xp,
            "outbox": outbox,
            "reviews": tuple(updated if r.item_id == item.id else r for r in state.reviews),
        }
    ), ReviewGrade(verdict=verdict, correct=answered.correct, xp=payout.xp, attempt=number)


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
    revisit: bool | None = None  # True for a spaced revisit's answer; absent otherwise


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
    return RecordAnswerView(
        correct=answer.correct, tier=answer.tier, revisit=answer.revisit or None
    )


def module_view(state: LearnerState, module: ScenarioType) -> ModuleView:
    record = state.module(module)
    open_count = state.open_fix_its(module)
    assessment = md.assess(record, open_count, pending=pending_answers(state, module))
    rules = md.DEFAULT_MODULE_RULES
    return ModuleView(
        module=module,
        name=md.MODULE_NAMES[module],
        score=assessment.score,
        status=record.status,
        pass_mark=rules.pass_mark,
        answers_to_show=assessment.answers_to_show,
        record=ModuleRecordView(
            phishing=tuple(_record_answer(a) for a in record.phishing),
            genuine=tuple(_record_answer(a) for a in record.genuine),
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
    state: LearnerState, now: datetime, held: Mapping[str, fx.CheckPair] | None = None
) -> FixItSummary:
    """`ready` counts the fix-its a check can start for now (`held`: the pairs held for
    them, fixits.holds; None when the caller did not look)."""
    states = [fx.state_of(f, now, None if held is None else f.id in held) for f in state.fix_its]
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
    state: LearnerState, now: datetime, held: Mapping[str, fx.CheckPair] | None = None
) -> Progression:
    """The progress page, in the learner's stored zone, at `now`. Reads only. `held` are the
    check pairs held for the open fix-its (fixits.holds), which say whether one can start."""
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
        fix_its=fix_it_summary(state, now, held),
    )
