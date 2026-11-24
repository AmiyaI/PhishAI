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
- the open round, at most one, with the answers recorded so far;
- the most recent misses for review, at most MAX_REVIEWS.

Events, each one transition and one write:
- start: close the open round (below) under its own zone and state, then take the new
  zone, then open the new round composed from the resulting state (prepare_start, start);
- answer: record the first verdict for an item of the open round and pay its XP at once;
- close (complete, or a start that supersedes the round): round_bonus,
  skill.record_round, achievements.record_round, streak.record_completion,
  achievements.record_streak, award, levels_gained, in that order. A round whose items
  were all answered before it expired closes at the instant of its last answer, however
  late the request that closes it arrives, so a slow network never turns a finished round
  into an abandoned one, and its streak day is the day it was played;
- review of a past miss: review_xp;
- analysis: analysis_xp, record_analysis, award.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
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
from phishai.domain.progression import skill as sk
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import AnsweredItem, Count, PoolItem, Seconds
from phishai.domain.progression.levels import LevelProgress, level_progress, levels_gained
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


class ChannelTally(DomainModel):
    answered: Count = 0
    correct: Count = 0


class CategoryTally(DomainModel):
    seen: Count = 0
    caught: Count = 0


class Call(DomainModel):
    answer: Verdict
    verdict: Verdict


class RecordedAnswer(DomainModel):
    verdict: Verdict
    seconds_taken: Seconds
    answered_at: Instant
    xp: Count


class OpenRound(DomainModel):
    round: Round
    answers: dict[str, RecordedAnswer] = Field(default_factory=dict)
    xp_at_open: Count  # total XP when it opened, for the levels the round reached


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

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.time_zone)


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


# Rounds


def _finished_at(open_: OpenRound) -> datetime | None:
    """The instant of the last answer when every item was answered before expiry."""
    round_ = open_.round
    if len(open_.answers) != len(round_.items):
        return None
    last = max(a.answered_at for a in open_.answers.values())
    return last if last <= round_.expires_at else None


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
    closed = close_round(open_.round, answers, closed_at)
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
    return new_state, ClosedRecord(round=open_.round, answers=open_.answers, summary=summary)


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
    state: LearnerState, items: Sequence[ServedItem], *, round_id: str, now: datetime
) -> tuple[LearnerState, ClosedRecord | None]:
    """Close the open round if one is still open (prepare_start already closed it in the
    service), then open a new one of these items."""
    state, closed = close_open_round(state, now)
    round_ = open_round(items, round_id=round_id, opened_at=now)
    return (
        state.model_copy(
            update={
                "open_round": OpenRound(round=round_, xp_at_open=state.total_xp),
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
    recorded = RecordedAnswer(
        verdict=verdict, seconds_taken=seconds, answered_at=at, xp=answer_xp(answered)
    )
    update: dict[str, object] = {
        "open_round": open_.model_copy(update={"answers": {**open_.answers, item_id: recorded}}),
        "total_xp": state.total_xp + recorded.xp,
    }
    if served.fresh:
        update |= _tally(state, answered, at)
    return state.model_copy(update=update), AnswerOutcome(
        item=served.item, recorded=recorded, new=True
    )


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
    update: dict[str, object] = {"ledger": payout.ledger, "total_xp": state.total_xp + payout.xp}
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


def progression(state: LearnerState, now: datetime) -> Progression:
    """The progress page, in the learner's stored zone, at `now`. Reads only."""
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
    )
