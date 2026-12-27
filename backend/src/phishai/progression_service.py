"""Use cases for rounds, the shared practice pool, reviews and the progress page.

Every event is a read of the learner state, a pure transition
(phishai.domain.progression.learner) and one conditional transaction that writes the new
state with everything that belongs to the event (the served sets, the closed round). A
concurrent event by the same learner (a second device, a double submit) makes the write
fail; it is re-read and retried after a jittered backoff, and then either finds its event
already recorded and returns that, or applies it to the newer state. Contention that
outlasts the retries is ServiceBusyError (503 with Retry-After) and nothing was written.

Each event also appends what it recorded (the learner state's outbox: answers and module
events) to the learner's logs in that same transaction, numbered from the log counts the
state holds, so an answer or a module decision is logged exactly when its event is
written. A state stored before modules existed is migrated as it is read
(phishai.domain.progression.learner.migrate): reads use the migrated state, and the next
write stores it.

An open round that has expired is settled before anything reads or changes the learner's
progression (phishai.domain.progression.learner.settle): closed as it stood at its expiry,
its unanswered items scored as wrong and dated then. Reads (the progress page, the open
round, the fix-its, the records) settle in memory; the first event after the expiry writes
the settlement, conditioned on the state's version like every other write, before it
applies itself. Settling is deterministic, so every read shows what that write stores, and
a learner who walks away cannot keep a score the round would lower.

Starting a round, answering, completing and reviewing never call a model and count
against no quota. Only pool fills call one: the scheduled filler (stock_pool) and a
learner's addPracticePoolItem, both counted against the `pool` quota (never the
analyzer's `model` quota) after a reservation made the fill visible to every other
request and before the model is called.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from random import Random

from phishai.backoff import full_jitter
from phishai.clips import ClipRenderer
from phishai.domain.errors import (
    ContentBlockedError,
    CountedNotSavedError,
    PhishAIError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
    UpstreamError,
)
from phishai.domain.generation import GenerationPlan
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression.fixits import FixIt, FixItState, state_of
from phishai.domain.progression.items import ItemUse, PoolItem, Revisit
from phishai.domain.progression.modules import MODULES
from phishai.domain.progression.pool import (
    FillTarget,
    NextRound,
    OutOfPracticeError,
    PoolExhaustedError,
    Reservation,
    claim_generation,
    fill_target,
    fresh_rounds_left,
    items_needed,
    live_reservations,
    next_round,
    plan_fill,
    plan_template,
    plan_variant,
    pool_item,
    stock_target,
    unavailable_templates,
)
from phishai.domain.progression.rounds import (
    Round,
    RoundPlan,
    compose_revisits,
    compose_round,
    is_expired,
)
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    NO_PLACES,
    NO_REVISITS,
    Counted,
    ItemState,
    Places,
    PremiseSeen,
    RevisitItems,
    counted,
    item_state,
    new_to_learner,
    premises_seen,
    revisit_moments,
    revisits_for_learner,
    taken_by,
    withdrawn,
    without_templates,
)
from phishai.domain.progression.views import (
    CorrectionView,
    FixItListView,
    FixItView,
    GradedView,
    ItemCorrectionView,
    LearnerRecordsView,
    OpenRoundView,
    PoolFillView,
    PracticeStatus,
    PracticeView,
    ProgressionView,
    ReviewGradeView,
    ReviewItemView,
    RoundItemView,
    RoundStartView,
    RoundState,
    RoundView,
    UnansweredScenarioView,
    XpChange,
)
from phishai.domain.quota import QuotaKind
from phishai.domain.teams.progress import FinishedRound, credited
from phishai.domain.teams.schedule import KEPT_DAYS
from phishai.observability import error_fields, logger
from phishai.ports import (
    AudioStore,
    LearnerWrite,
    PoolAddOutcome,
    PoolEntry,
    PoolSnapshot,
    ProfileVersionConflictError,
    ProgressionStore,
    ScenarioGenerator,
    TeamCredit,
    TeamLookup,
    pool_audio_owner,
)
from phishai.quota_gate import QuotaGate
from phishai.team_membership import find_membership

# Logged (with the count only) on every pool read that finds items not judged under the
# content rules in force (standing.ItemState.UNVERIFIED); infra/function-contract.json
# (logMetrics) names it for the alarm.
POOL_ITEMS_UNVERIFIED = "pool items unverified"
MAX_WRITE_RETRIES = 4
WRITE_CONFLICT_BACKOFF_SECONDS = 0.025  # times 2^retry, with full jitter
# A closed round is kept this long so a retried completion or answer returns what was
# recorded. Its answers already live on in the learner state's tallies, so nothing is lost
# when it expires.
CLOSED_ROUND_RETENTION = timedelta(days=30)
PRACTICE = ItemUse.PRACTICE
# A reservation outlives the function's 29 second timeout, so a live fill never loses it,
# and lapses soon after, so a fill that died frees its template and cell.
FILL_LEASE = timedelta(minutes=2)
MAX_RESERVE_RETRIES = 4
# The quota principal the scheduled filler counts under. Learner ids are Cognito subs
# (UUIDs), so no learner can share it.
POOL_FILLER = "system:pool-filler"
FIX_IT_PAGE = 10  # fix-its listed at once
# Entries of each log one getLearnerRecords page returns: with entries of a few hundred
# bytes, a page stays far below the Lambda response limit (tests pin the worst case).
RECORDS_PAGE = 200


type _Pool = tuple[PoolItem, ...]


class _StockedError(Exception):
    """Internal: the filler found every template and its variants published; nothing to do."""


class PoolItemMissingError(RuntimeError):
    """A pool descriptor names a scenario the pool does not hold: a storage defect."""


class RecordsCursorError(PhishAIError):
    """A getLearnerRecords cursor that is not two offsets within the learner's own logs."""


@dataclass(frozen=True, slots=True)
class OpenRoundBelief:
    """What a client starting a round believes is open (startRound's `ifOpenRound`): the
    round of this id, or None for no round."""

    round_id: str | None


class OpenRoundMismatchError(PhishAIError):
    """startRound's `ifOpenRound` did not hold: the learner's open round is not the one the
    client believes. Nothing was changed; `open_round` is the round that is open (None
    when none is), so the client can resume it."""

    def __init__(self, open_round: OpenRoundView | None) -> None:
        super().__init__("the open round is not the one the client believes")
        self.open_round = open_round


@dataclass(frozen=True, slots=True)
class _Practice:
    """What a learner may be served next: the served sets, the pool as read, the pairs held
    for fix-it checks and the new items ordinary rounds may use (all but the held ones).
    While a practice round is open, the sets and the pairs are as standing.Counted counts
    them (its unanswered items as new, `open_places` their places by channel): what every
    count the learner reads is computed from, never what a round is composed from."""

    # What was read of the learner, whole (the days each premise was met included): what a
    # fill recomputes its response from, over the pool it changed (_practice_of).
    counted: Counted
    seen_ids: frozenset[str]
    seen_templates: frozenset[str]
    pool: tuple[PoolItem, ...]
    reserved: tuple[Reservation, ...]
    held: dict[str, fx.CheckPair]
    next: NextRound
    open_places: Places = NO_PLACES
    # Spaced revisits, read the way the new items are (standing.Counted): what the learner
    # met of each premise, the modules whose premises may come back in rounds, the templates
    # on their lists, and the revisits a round may take now (never a premise held for a
    # check), whose supply `next` reads with the new items' (pool.next_round).
    premises: Mapping[str, PremiseSeen] = field(default_factory=dict)
    revisit_modules: frozenset[ScenarioType] = frozenset()
    in_view: frozenset[str] = frozenset()
    revisits: RevisitItems = NO_REVISITS

    @property
    def round_seen_ids(self) -> frozenset[str]:
        return self.seen_ids | {i.id for i in fx.held_items(self.held)}

    @property
    def round_seen_templates(self) -> frozenset[str]:
        return self.seen_templates | {i.template_id for i in fx.held_items(self.held)}


@dataclass(frozen=True, slots=True)
class _Change:
    """A transition's new state and what is written with it."""

    state: ln.LearnerState
    served: tuple[PoolItem, ...] = ()
    served_from: int = 0
    served_on: date | None = None  # the UTC date of the round that served them
    closed: ln.ClosedRecord | None = None


class StockOutcome(StrEnum):
    """What one run of the scheduled filler did."""

    FILLED = "filled"  # one item generated for a template the pool did not hold
    VOICED = "voiced"  # the clip of one pooled voice item rendered
    STOCKED = "stocked"  # every template and variant published, every clip rendered
    QUOTA = "quota"  # the day's pool quota is used up: nothing generated
    BUSY = "busy"  # the pool stayed contended: nothing generated, the next run retries
    FAILED = "failed"  # the model's output was unusable or blocked, or could not be saved:
    # counted, not retried


@dataclass(frozen=True, slots=True)
class StockResult:
    outcome: StockOutcome
    adopted: int = 0  # parked items indexed this run


@dataclass(frozen=True, slots=True)
class _Fill:
    pool: tuple[PoolItem, ...]
    item: PoolItem
    outcome: PoolAddOutcome


@dataclass(frozen=True, slots=True)
class RoundStartResult:
    created: bool
    view: RoundStartView


def _unanswered(open_: ln.OpenRound | None) -> tuple[PoolItem, ...]:
    """The items of an open practice round not answered yet, whose kinds the counts a
    learner reads must not tell (standing.Counted). A fix-it check's two items are one of
    each kind by rule, so counting them by kind tells nothing: they count as met."""
    if open_ is None or open_.kind is not ln.RoundKind.PRACTICE:
        return ()
    return tuple(s.item for s in open_.round.items if s.item.id not in open_.answers)


def _revisiting(open_: ln.OpenRound | None) -> frozenset[str]:
    """The ids of the open practice round's items that are spaced revisits."""
    if open_ is None or open_.kind is not ln.RoundKind.PRACTICE:
        return frozenset()
    return frozenset(s.item.id for s in open_.round.items if s.revisit is not None)


def _revisit(round_: Round, item_id: str) -> Revisit | None:
    """What makes the round's item a spaced revisit, if it is one."""
    return next((s.revisit for s in round_.items if s.item.id == item_id), None)


def _late(record: ln.ClosedRecord) -> ln.RoundExpiredError | ln.RoundClosedError:
    """Why an item of a closed round can no longer be answered: it expired (settled at its
    expiry), or it was closed earlier."""
    if record.summary.closed_at >= record.round.expires_at:
        return ln.RoundExpiredError()
    return ln.RoundClosedError()


def _records_cursor(cursor: str | None) -> tuple[int, int]:
    """The answer and module event offsets a records cursor names ("<answers>.<events>")."""
    if cursor is None:
        return 0, 0
    answers, _, events = cursor.partition(".")
    if not (answers.isdigit() and events.isdigit()):
        raise RecordsCursorError
    return int(answers), int(events)


class ProgressionService:
    def __init__(
        self,
        *,
        store: ProgressionStore,
        generator: ScenarioGenerator,
        quota: QuotaGate,
        clock: Callable[[], datetime],
        rng: Random,
        new_id: Callable[[], str],
        sleep: Callable[[float], None],
        audio: AudioStore,
        filler_daily_quota: int,
        teams: TeamLookup | None = None,
    ) -> None:
        self._teams = teams  # None while team mode is off: nothing below looks for a team
        self._filler_daily_quota = filler_daily_quota
        self._audio = audio
        self._clips = ClipRenderer(audio, clock, new_id)
        self._store = store
        self._generator = generator
        self._quota = quota
        self._clock = clock
        self._rng = rng
        self._new_id = new_id
        self._sleep = sleep

    def _mutate[R](
        self, user_id: str, change: Callable[[ln.LearnerState], tuple[_Change | None, R]]
    ) -> R:
        """Apply `change` to the current state and write it, retrying on conflict. A change
        that returns no _Change found its event already recorded and writes nothing. An
        expired open round is settled, and the settlement written, before `change` sees the
        state, so every change reads a store in which that round is closed."""
        for retry in range(MAX_WRITE_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, WRITE_CONFLICT_BACKOFF_SECONDS, self._rng))
            state = self._load(user_id)
            settled, record = ln.settle(state, self._clock())
            if record is not None:
                try:
                    state = self._write(user_id, state, _Change(state=settled, closed=record))
                except ProfileVersionConflictError:
                    continue
            pending, result = change(state)
            if pending is None:
                return result
            try:
                self._write(user_id, state, pending)
            except ProfileVersionConflictError:
                continue
            return result
        raise ServiceBusyError

    def _write(self, user_id: str, before: ln.LearnerState, pending: _Change) -> ln.LearnerState:
        """Write `pending` over `before` (conditioned on its version) with what the event
        appends to the logs; returns the state as stored."""
        closed = pending.closed
        answers_from = pending.state.answer_log_count
        events_from = pending.state.module_event_count
        stored, outbox = pending.state.drained()
        stored = stored.model_copy(update={"version": before.version + 1})
        self._store.save_learner(
            user_id,
            LearnerWrite(
                state=stored,
                expected_version=before.version,
                served=pending.served,
                served_from=pending.served_from,
                served_on=pending.served_on,
                closed=closed,
                closed_expires_at=(
                    closed.summary.closed_at + CLOSED_ROUND_RETENTION if closed else None
                ),
                answers=outbox.answers,
                answers_from=answers_from,
                events=outbox.events,
                events_from=events_from,
                credit=self._team_credit(user_id, closed) if closed else None,
            ),
        )
        return stored

    def _team_credit(self, user_id: str, closed: ln.ClosedRecord) -> TeamCredit | None:
        """What a closed round adds to the learner's team record, when they are in a team,
        the round counts and they began it after joining (docs/architecture.md, Team mode).
        Written with the round, so it is added exactly once; someone who leaves meanwhile
        makes the write conflict, and the retry finds no team. A team that was deleted gets
        nothing, whatever its deletion left behind."""
        if self._teams is None or (round_ := FinishedRound.of(closed)) is None:
            return None
        mine, _ = find_membership(self._teams, user_id)
        if mine is None:
            return None
        team, me = mine.state, mine.me
        before = self._teams.get_member_progress(team.id, me.id)
        if before is None:
            return None
        now = self._clock()
        after = credited(before, round_, team.time_zone, me.joined_at, now)
        if after is None:
            return None
        return TeamCredit(
            team_id=team.id,
            member_id=me.id,
            progress=after,
            expected_version=before.version,
            expires_at=now + timedelta(days=KEPT_DAYS),
        )

    def _current(self, user_id: str) -> ln.LearnerState:
        """The learner's state for a read: migrated, and with an expired open round settled,
        both in memory. Settling is deterministic, so what a read shows is exactly what the
        next write stores (its log entries are the state's outbox, read after the stored
        ones). A read never writes, so it is never refused for contention."""
        state, _ = ln.settle(self._load(user_id), self._clock())
        return state

    def _load(self, user_id: str) -> ln.LearnerState:
        """The learner's state, migrated in memory when it predates modules."""
        state = self._store.get_learner(user_id)
        if state.modules_migrated:
            return state
        items = {}
        for review in state.reviews:
            if review.pending:
                entry = self._store.get_pool_entry(PRACTICE, review.item_id)
                if entry is not None:
                    items[review.item_id] = entry.item
        return ln.migrate(state, items)

    def _practice_snapshot(self, user_id: str, state: ln.LearnerState) -> _Practice:
        """What this learner may be served next, read once: every path that picks an item
        (rounds, fix-it checks, practice status, fix-it states, fills) reads it from here.
        The items of the open practice round not answered yet are counted as
        standing.Counted says (what a start over that round does, whatever kinds it drew),
        so nothing read from it depends on a kind the round has not told; with none, it is
        what the learner has really met, which rounds are composed from.

        New items and spaced revisits are read together, here and nowhere else: the pairs
        held for fix-it checks (new, else returning), the revisits a round may take (the
        premises held for checks left out) and what the next round is made of
        (pool.next_round), so readiness, `itemsNeeded`, fill admission, the start of a round
        and the checks that read them cannot disagree."""
        open_ = state.open_round
        seen = self._seen(
            user_id,
            state.served_count,
            _unanswered(open_),
            revisiting=_revisiting(open_),
            served_on=open_.round.opened_at.astimezone(UTC).date() if open_ else None,
        )
        snapshot = self._pool()
        now = self._clock()
        return self._practice_of(
            state, seen, snapshot.items, tuple(live_reservations(snapshot.reserved, now)), now
        )

    def _practice_of(
        self,
        state: ln.LearnerState,
        seen: Counted,
        pool: tuple[PoolItem, ...],
        reserved: tuple[Reservation, ...],
        now: datetime,
    ) -> _Practice:
        """What a learner may be served from what was read: no I/O, so the snapshot, and
        what a fill reports of the pool it just changed, are the one computation."""
        tiers = preferred_tiers(state.skill)
        premises = premises_seen(pool, seen.ids, seen.templates, seen.days)
        in_view = ln.templates_in_view(state, {i.id: i for i in pool})
        modules = ln.revisit_modules(state)
        everything = self._revisits(pool, seen, premises, in_view=in_view, modules=MODULES, at=now)
        held = fx.holds(
            state.fix_its,
            new_to_learner(pool, seen.ids, seen.templates),
            tiers,
            seen.open_places,
            returning=everything,
        )
        practice = _Practice(
            seen_ids=seen.ids,
            seen_templates=seen.templates,
            counted=seen,
            pool=pool,
            reserved=reserved,
            held=held,
            next=NextRound.NONE,
            open_places=seen.open_places,
            premises=premises,
            revisit_modules=modules,
            in_view=in_view,
        )
        return self._with_next(practice, seen, now)

    @staticmethod
    def _revisits(
        pool: Collection[PoolItem],
        seen: Counted,
        premises: Mapping[str, PremiseSeen],
        *,
        in_view: frozenset[str],
        modules: Collection[ScenarioType],
        at: datetime,
    ) -> RevisitItems:
        return revisits_for_learner(
            list(pool), seen.ids, premises, now=at, modules=modules, in_view=in_view
        )

    def _with_next(self, practice: _Practice, seen: Counted, at: datetime) -> _Practice:
        """`practice` with the revisits a round may take at `at` (those due, in the modules
        whose history allows them, never a premise held for a check) and what its next
        round is made of."""
        held_templates = {i.template_id for i in fx.held_items(practice.held)}
        round_revisits = without_templates(
            self._revisits(
                practice.pool,
                seen,
                practice.premises,
                in_view=practice.in_view,
                modules=practice.revisit_modules,
                at=at,
            ),
            held_templates,
        )
        with_revisits = replace(practice, revisits=round_revisits)
        return replace(
            with_revisits,
            next=next_round(
                practice.pool,
                list(practice.reserved),
                with_revisits.round_seen_ids,
                with_revisits.round_seen_templates,
                revisits=round_revisits,
                open_places=taken_by(practice.open_places),
            ),
        )

    def _pool(self) -> PoolSnapshot:
        """The practice pool as read. Items not judged under the content rules in force are
        never served or replaced (standing.ItemState.UNVERIFIED); each read that finds any logs
        POOL_ITEMS_UNVERIFIED with their count, which the stack's alarm counts
        (infra/function-contract.json, logMetrics), until the owner's revalidation
        (seed_practice_pool.py --backfill) has judged them."""
        snapshot = self._store.get_pool(PRACTICE)
        unverified = sum(item_state(i) is ItemState.UNVERIFIED for i in snapshot.items)
        if unverified:
            logger.warning(POOL_ITEMS_UNVERIFIED, extra={"pool_items": unverified})
        return snapshot

    def _seen(
        self,
        user_id: str,
        served_from: int,
        unanswered: Collection[PoolItem] = (),
        *,
        revisiting: Collection[str] = (),
        served_on: date | None = None,
    ) -> Counted:
        """What the learner has been served, each alias met standing for its entry too
        (canonical_seen), as every readiness, fill and round rule reads it: with the
        `unanswered` items' places counted by channel alone (standing.counted), a spaced
        revisit among them (`revisiting`) as still due to come back."""
        served = self._store.get_served(user_id, served_from)
        return counted(
            served.ids,
            served.templates,
            unanswered,
            served_days=served.days,
            revisiting=revisiting,
            served_on=served_on,
        )

    def _entry(self, item_id: str) -> PoolEntry:
        entry = self._store.get_pool_entry(PRACTICE, item_id)
        if entry is None:
            raise PoolItemMissingError
        return entry

    def _round_view(
        self,
        round_: Round,
        answers: dict[str, ln.RecordedAnswer],
        status: RoundState,
        time_zone: str,
        *,
        corrections: dict[str, ln.Correction] | None = None,
        kind: ln.RoundKind = ln.RoundKind.PRACTICE,
    ) -> RoundView:
        items = []
        for served in round_.items:
            scenario = self._entry(served.item.id).scenario
            recorded = answers.get(served.item.id)
            # A revisit is said only of a graded item (GradedView.revisit).
            result = (
                GradedView.of(scenario, recorded.verdict, recorded.xp, revisit=served.revisit)
                if recorded
                else None
            )
            correction = (corrections or {}).get(served.item.id)
            view = scenario.view()
            items.append(
                RoundItemView(
                    scenario=view if recorded else UnansweredScenarioView.of(view),
                    result=result,
                    correction=ItemCorrectionView.of(correction) if correction else None,
                )
            )
        return RoundView(
            id=round_.id,
            status=status,
            opened_at=round_.opened_at,
            expires_at=round_.expires_at,
            time_zone=time_zone,
            items=tuple(items),
            corrections=ln.corrections_of(round_, answers, corrections),
            kind=kind,
        )

    # Rounds

    def start_round(
        self,
        user_id: str,
        round_id: str,
        time_zone: str | None,
        *,
        corrections: bool = False,
        fix_it_check: bool = False,
        fix_it_id: str | None = None,
        if_open_round: OpenRoundBelief | None = None,
    ) -> RoundStartResult:
        """Open a new round. The open round is closed first under its own zone and state,
        then the zone is taken (None keeps the stored one), then the round is composed from
        the resulting skill: all in the one write of the event. `corrections` gives the
        round a correction phase (a client that shows one asks for it). An ordinary round
        never serves the items held for fix-it checks; `fix_it_check` opens the check of the
        fix-it named (or of the oldest that is ready) instead: its two held items in random
        order. FixItCheckNotReadyError when no check can start.

        `if_open_round` makes the start conditional on what the client believes is open
        (none, or a named round): when it does not hold, nothing changes and
        OpenRoundMismatchError carries the round that is open, so a start can never
        abandon a round another device opened a moment earlier. It is checked on the state
        the start's write is conditioned on (after any expired round is settled), so a
        round opened between the read and the write fails the write, and the retry reads
        it and refuses. A repeat of a start that was made (its id already used) returns
        that round whatever it believes, so a retried start is never refused. None keeps
        the behaviour of every client before 1.7.0: the open round is closed."""
        now = self._clock()

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[bool, ln.LearnerState, ln.ClosedRecord | None]]:
            if state.open_round is not None and state.open_round.round.id == round_id:
                return None, (False, state, None)
            if self._store.get_closed_round(user_id, round_id) is not None:
                return None, (False, state, None)
            if if_open_round is not None and not ln.open_round_is(state, if_open_round.round_id):
                raise OpenRoundMismatchError(self._open_round_view(state, now))
            served_from = state.served_count
            before = state
            # A start over a round with items left unanswered is decided on exactly what the
            # learner reads (standing.Counted: what a start does whatever kinds that round
            # drew), so a refusal, which leaves it open, tells none of them, and reads, fills
            # and their responses agree with it. What that admits, the learner really has
            # once the round is closed, and the round is composed from that.
            abandoned = bool(_unanswered(before.open_round))
            public = self._practice_snapshot(user_id, before) if abandoned else None
            state, closed = ln.prepare_start(state, time_zone, now)
            practice = self._practice_snapshot(user_id, state)
            public = public or practice
            told = before if abandoned else state  # the state the decision was read from
            check = None
            revisits: dict[str, Revisit] = {}
            if fix_it_check:
                check, items, revisits = self._check_items(state, practice, fix_it_id, now, public)
            else:
                try:
                    if abandoned:
                        self._admit(user_id, told, public)
                    plan = self._round_plan(state, practice)
                except (OutOfPracticeError, PoolExhaustedError) as error:
                    # Explained by what the start was decided on: what the learner reads
                    # when a round with unanswered items is open; otherwise the state with
                    # the open round closed (its fix-its holding their pairs), which the
                    # store does not hold yet.
                    raise error.explained(self._practice_view(user_id, told, public)) from None
                items, revisits = plan.items, dict(plan.revisits)
            served = ln.serve(items, practice.seen_ids, practice.seen_templates, revisits)
            new_state, _ = ln.start(
                state, served, round_id=round_id, now=now, corrections=corrections, check=check
            )
            return _Change(
                state=new_state,
                served=items,
                served_from=served_from,
                served_on=now.astimezone(UTC).date(),
                closed=closed,
            ), (True, new_state, closed)

        created, state, closed = self._mutate(user_id, change)
        if created:
            open_ = state.open_round
            assert open_ is not None  # noqa: S101 - start always opens one
            view = self._round_view(
                open_.round,
                {},
                RoundState.OPEN,
                state.time_zone,
                corrections=open_.corrections,
                kind=open_.kind,
            )
            closed_summary = closed.summary if closed else None
            return RoundStartResult(
                created=True, view=RoundStartView(round=view, closed_round=closed_summary)
            )
        return RoundStartResult(
            created=False, view=RoundStartView(round=self._replay(user_id, round_id))
        )

    def _admit(self, user_id: str, state: ln.LearnerState, public: _Practice) -> None:
        """Refuse a start that closes a round with items left unanswered unless what the
        learner can read says a round can start (PoolExhaustedError, OutOfPracticeError)."""
        if self._practice_view(user_id, state, public).status is PracticeStatus.READY:
            return
        if public.next is NextRound.FILL:
            raise PoolExhaustedError
        raise OutOfPracticeError

    def _round_plan(self, state: ln.LearnerState, practice: _Practice) -> RoundPlan:
        """An ordinary round, never an item held for a fix-it check: of new items while one
        can be made (pool.next_round), else of spaced revisits only, both composed the same
        way (channel, then a coin for the kind, then the item)."""
        assert not practice.open_places  # noqa: S101 - composed from what was really met
        weak, tiers = ln.weakest_categories(state), preferred_tiers(state.skill)
        match practice.next:
            case NextRound.NEW:
                plan = compose_round(
                    new_to_learner(
                        practice.pool, practice.round_seen_ids, practice.round_seen_templates
                    ),
                    weak_categories=weak,
                    tiers=tiers,
                    rng=self._rng,
                )
            case NextRound.REVISITS:
                plan = compose_revisits(
                    practice.revisits, weak_categories=weak, tiers=tiers, rng=self._rng
                )
            case NextRound.FILL:
                raise PoolExhaustedError
            case NextRound.NONE:
                raise OutOfPracticeError
        if not plan.items:  # what next_round counted composes: never reached unless it lied
            raise PoolExhaustedError
        return plan

    def _check_items(
        self,
        state: ln.LearnerState,
        practice: _Practice,
        fix_it_id: str | None,
        now: datetime,
        public: _Practice,
    ) -> tuple[ln.FixItCheckOf, tuple[PoolItem, ...], dict[str, Revisit]]:
        """The check of the fix-it named, or of the oldest ready one: its held pair, in an
        order drawn at random, so neither place says which item is the similar one, with
        what makes each item a revisit when the pair is a returning one. Ready
        as the learner can read it (`public`, standing.Counted, when the start closes a
        round with items left unanswered); the pair is then held from what they really
        met (`practice`), which holds one whenever `public` does."""
        assert not practice.open_places  # noqa: S101 - served from what was really met
        ready = [
            f
            for f in sorted(state.fix_its, key=lambda f: (f.opened_at, f.id))
            if f.id in practice.held
            and f.id in public.held
            and fx.is_ready(f, now)
            and fix_it_id in {None, f.id}
        ]
        if not ready:
            raise ln.FixItCheckNotReadyError
        fix_it = ready[0]
        pair = practice.held[fix_it.id]
        items = list(pair.items)
        self._rng.shuffle(items)
        check = ln.FixItCheckOf(
            fix_it_id=fix_it.id, similar_id=pair.similar.id, contrast_id=pair.contrast.id
        )
        return check, tuple(items), dict(pair.revisits)

    def _open_view(self, state: ln.LearnerState) -> RoundView:
        """The learner's open round, as expired once past its expiry (answers refused)."""
        assert state.open_round is not None  # noqa: S101 - callers check
        open_ = state.open_round
        status = RoundState.EXPIRED if is_expired(open_.round, self._clock()) else RoundState.OPEN
        return self._round_view(
            open_.round,
            open_.answers,
            status,
            state.time_zone,
            corrections=open_.corrections,
            kind=open_.kind,
        )

    def _replay(self, user_id: str, round_id: str) -> RoundView:
        state = self._store.get_learner(user_id)
        if state.open_round is not None and state.open_round.round.id == round_id:
            return self._open_view(state)
        record = self._store.get_closed_round(user_id, round_id)
        if record is None:
            raise ln.RoundNotOpenError
        return self._round_view(
            record.round,
            record.answers,
            RoundState.CLOSED,
            state.time_zone,
            corrections=record.corrections,
            kind=record.kind,
        )

    def current_round(self, user_id: str) -> RoundView:
        """The open round; not found once it has expired (it is then settled and closed)."""
        state = self._current(user_id)
        if state.open_round is None:
            raise ln.RoundNotOpenError
        return self._open_view(state)

    def answer(self, user_id: str, round_id: str, item_id: str, verdict: Verdict) -> GradedView:
        now = self._clock()

        type Answered = tuple[
            ln.RecordedAnswer,
            XpChange,
            ln.LearnerState,
            ln.RoundCorrections | None,
            Revisit | None,
        ]

        def change(state: ln.LearnerState) -> tuple[_Change | None, Answered]:
            unchanged = XpChange.of(state.total_xp, state.total_xp)
            try:
                new_state, outcome = ln.answer(
                    state, round_id=round_id, item_id=item_id, verdict=verdict, now=now
                )
            except ln.RoundNotOpenError:
                record = self._closed_record(user_id, round_id)
                recorded, phase = self._recorded_in_closed(record, item_id)
                return None, (recorded, unchanged, state, phase, _revisit(record.round, item_id))
            open_ = new_state.open_round
            assert open_ is not None  # noqa: S101 - answering keeps the round open
            phase = ln.corrections_of(open_.round, open_.answers, open_.corrections)
            revisit = _revisit(open_.round, item_id)
            if not outcome.new:
                return None, (outcome.recorded, unchanged, state, phase, revisit)
            xp = XpChange.of(state.total_xp, new_state.total_xp)
            return _Change(state=new_state), (outcome.recorded, xp, new_state, phase, revisit)

        recorded, xp, state, phase, revisit = self._mutate(user_id, change)
        entry = self._entry(item_id)
        return GradedView.of(
            entry.scenario,
            recorded.verdict,
            recorded.xp,
            xp,
            module=recorded.module or ln.unscored_change(state, entry.item),
            corrections=phase,
            revisit=revisit,
        )

    def _closed_record(self, user_id: str, round_id: str) -> ln.ClosedRecord:
        record = self._store.get_closed_round(user_id, round_id)
        if record is None:
            raise ln.RoundNotOpenError
        return record

    @staticmethod
    def _recorded_in_closed(
        record: ln.ClosedRecord, item_id: str
    ) -> tuple[ln.RecordedAnswer, ln.RoundCorrections | None]:
        """The answer a closed round recorded for the item (a retry after the round
        closed) and the round's correction phase; refused when the round closed without
        it, not found otherwise."""
        recorded = record.answers.get(item_id)
        if recorded is not None:
            return recorded, ln.corrections_of(record.round, record.answers, record.corrections)
        if any(served.item.id == item_id for served in record.round.items):
            raise _late(record)
        raise ln.RoundItemNotFoundError

    def correct(
        self, user_id: str, round_id: str, item_id: str, verdict: Verdict, attempt: int
    ) -> CorrectionView:
        """answerRoundItemCorrection: answer again an item answered wrongly, in the round's
        correction phase. Earns nothing; a retried attempt returns what was recorded."""
        now = self._clock()
        type Corrected = tuple[ln.CorrectionOutcome, ln.RoundCorrections | None]

        def change(state: ln.LearnerState) -> tuple[_Change | None, Corrected]:
            try:
                new_state, outcome = ln.correct(
                    state,
                    round_id=round_id,
                    item_id=item_id,
                    verdict=verdict,
                    attempt=attempt,
                    now=now,
                )
            except ln.RoundNotOpenError:
                return None, self._correction_in_closed(
                    user_id, round_id, item_id, attempt, verdict
                )
            open_ = new_state.open_round
            assert open_ is not None  # noqa: S101 - correcting keeps the round open
            phase = ln.corrections_of(open_.round, open_.answers, open_.corrections)
            if new_state is state:
                return None, (outcome, phase)
            return _Change(state=new_state), (outcome, phase)

        outcome, phase = self._mutate(user_id, change)
        assert phase is not None  # noqa: S101 - only a round with the phase is corrected
        graded = GradedView.of(self._entry(item_id).scenario, outcome.verdict, 0)
        return CorrectionView(
            **graded.model_dump(
                include={"verdict", "correct", "answer", "red_flags", "explanation"}
            ),
            attempt=outcome.attempt,
            xp_awarded=0,
            corrections=phase,
        )

    def _correction_in_closed(
        self, user_id: str, round_id: str, item_id: str, attempt: int, verdict: Verdict
    ) -> tuple[ln.CorrectionOutcome, ln.RoundCorrections | None]:
        """A correction retried after its round closed returns what was recorded; any other
        is refused, as an answer after the round closed is."""
        record = self._closed_record(user_id, round_id)
        served = next((s for s in record.round.items if s.item.id == item_id), None)
        if served is None:
            raise ln.RoundItemNotFoundError
        correction = (record.corrections or {}).get(item_id)
        if correction is None:
            raise ln.CorrectionNotOpenError
        replay = ln.recorded_correction(served.item, correction, attempt, verdict)
        if replay is None:
            raise _late(record)
        return replay, ln.corrections_of(record.round, record.answers, record.corrections)

    def complete(
        self, user_id: str, round_id: str, *, corrections: bool = False
    ) -> ln.RoundSummary:
        """completeRound. `corrections` says the client shows the correction phase: such a
        client is refused while corrections are pending; any other completes the round as
        one without the phase (docs/architecture.md, Deploys and versions)."""
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.RoundSummary]:
            if state.open_round is not None and state.open_round.round.id == round_id:
                ln.ensure_completable(state, round_id, now, corrections=corrections)
                new_state, record = ln.close_open_round(
                    state, now, corrections_required=corrections
                )
                assert record is not None  # noqa: S101 - a round was open
                return _Change(state=new_state, closed=record), record.summary
            record = self._store.get_closed_round(user_id, round_id)
            if record is None:
                raise ln.RoundNotOpenError
            return None, record.summary

        return self._mutate(user_id, change)

    # The shared pool

    def _fill(
        self,
        choose: Callable[[_Pool, list[Reservation]], tuple[FillTarget, GenerationPlan]],
        charge: Callable[[], None],
    ) -> _Fill:
        """Generate one pool item: plan from the pool as read, reserve the plan's template
        and cell against that read (a concurrent fill makes the reservation fail, and the
        plan is made again from the newer pool, now counting the other fill), count the
        quota, call the model, publish. Everything that refuses does so before the quota
        counts; a refused or failed fill releases its reservation."""
        for retry in range(MAX_RESERVE_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, WRITE_CONFLICT_BACKOFF_SECONDS, self._rng))
            now = self._clock()
            snapshot = self._pool()
            target, plan = choose(snapshot.items, live_reservations(snapshot.reserved, now))
            token = self._new_id()
            reservation = Reservation(
                template_id=plan_template(plan),
                verdict=target.verdict,
                channel=target.channel,
                tier=target.tier,
                token=token,
                expires_at=now + FILL_LEASE,
            )
            if self._store.reserve_fill(PRACTICE, reservation, snapshot.revision, now):
                break
        else:
            raise ServiceBusyError
        try:
            charge()
            scenario = self._generator.generate(plan, self._new_id())
        except BaseException:
            self._release(token)
            raise
        # The reservation was made against this read's revision, so no other item of the
        # template was published since: the generation is the one this read implies.
        generation = claim_generation(snapshot.items, reservation.template_id)
        item = pool_item(scenario, reservation.template_id, PRACTICE, generation)
        try:
            outcome = self._store.add_pool_item(PRACTICE, scenario, item, token)
        except ServiceBusyError as error:
            # Paid and counted, but neither published nor parked: say so, and free the
            # template now rather than when the reservation lapses.
            self._release(token)
            raise CountedNotSavedError from error
        if outcome is not PoolAddOutcome.ADDED:
            # Counts only: no scenario text, no learner.
            logger.warning("pool item not indexed", extra={"pool_outcome": outcome})
        return _Fill(pool=snapshot.items, item=item, outcome=outcome)

    def _release(self, token: str) -> None:
        try:
            self._store.release_fill(PRACTICE, token, self._clock())
        except Exception as error:  # noqa: BLE001 - best effort: the reservation lapses; keep the real error
            logger.warning("pool reservation release failed", extra=error_fields(error))

    def add_pool_item(self, user_id: str) -> PoolFillView:
        """Generate one item for what this learner's next round lacks, counted against the
        `pool` quota. Refusals (out of practice, already enough, a fill for them in
        progress) come before the quota counts."""
        self._store.adopt_parked(PRACTICE)  # also when the scheduled filler is off
        state = self._current(user_id)
        practice = self._practice_snapshot(user_id, state)
        # What an ordinary round can serve: the items held for fix-it checks count as seen.
        seen = Counted(
            ids=practice.round_seen_ids,
            templates=practice.round_seen_templates,
            open_places=practice.open_places,
        )
        tiers = preferred_tiers(state.skill)
        weak = ln.weakest_categories(state)

        def choose(
            pool: tuple[PoolItem, ...], reserved: list[Reservation]
        ) -> tuple[FillTarget, GenerationPlan]:
            target = fill_target(
                pool,
                reserved=reserved,
                seen_ids=seen.ids,
                seen_templates=seen.templates,
                tiers=tiers,
                rng=self._rng,
                open_places=taken_by(seen.open_places),
                revisits_ready=practice.next is NextRound.REVISITS,
            )
            return target, plan_fill(
                target,
                weak_categories=weak,
                unavailable=unavailable_templates(pool, reserved),
                seen_templates=seen.templates,
                rng=self._rng,
                today=None,
            )

        try:
            fill = self._fill(choose, lambda: self._quota.consume(user_id, QuotaKind.POOL))
        except OutOfPracticeError as error:
            raise error.explained(self._practice_view(user_id, state, practice)) from None
        # The count the next read reports, from the same computation (_practice_of,
        # _items_needed) over what was already read and the item just published (a parked
        # one is part of the pool as read, as an indexed one is): it changes which pairs
        # the fix-it checks hold. The fill's own reservation is left out: the pool holds
        # its item now, and the read counts a reservation only for a template the pool
        # does not hold (pool._to_come), so a parked item, which keeps its reservation
        # until adopted, is one unit of supply either way. No response-building read
        # follows a successful publication, so a failing store cannot turn a paid,
        # published fill into an error that a retry would pay for again.
        kept = fill.outcome is not PoolAddOutcome.DUPLICATE
        after = self._practice_of(
            state,
            practice.counted,
            (*fill.pool, fill.item) if kept else fill.pool,
            practice.reserved,
            self._clock(),
        )
        return PoolFillView(items_needed=self._items_needed(after))

    def stock_pool(self, charge: Callable[[], None] | None = None) -> StockResult:
        """One run of the scheduled filler: index any parked items, then make one paid
        call for the shared pool. A pooled voice item without its clip comes first (its
        clip is rendered once, for everyone, so learners never wait on the small `audio`
        quota for it); otherwise one item is generated for a template the pool does not
        hold yet, then a revisit variant (stock_target). Counted against the `pool` quota under
        the filler's own principal and daily cap, which leaves room under the global limit for
        learners' fills (or by `charge`, which the seed script passes to enforce its own cap).
        Generates nothing, and counts nothing, once every template and its revisit variants
        (pool.variants_left) are published and every voice item has its clip."""
        adopted = self._store.adopt_parked(PRACTICE)
        pay = charge or (
            lambda: self._quota.consume_system(
                POOL_FILLER, QuotaKind.POOL, self._filler_daily_quota
            )
        )

        def choose(
            pool: tuple[PoolItem, ...], reserved: list[Reservation]
        ) -> tuple[FillTarget, GenerationPlan]:
            target = stock_target(pool, reserved, rng=self._rng)
            if target is None:
                raise _StockedError
            if target.template_id is not None:  # a revisit variant
                return target, plan_variant(target, pool, rng=self._rng)
            return target, plan_fill(
                target,
                weak_categories=(),
                unavailable=unavailable_templates(pool, reserved),
                seen_templates=(),
                rng=self._rng,
                today=None,
            )

        try:
            outcome = self._stock_once(choose, pay)
        except _StockedError:
            outcome = StockOutcome.STOCKED
        except QuotaExceededError:
            outcome = StockOutcome.QUOTA
        except CountedNotSavedError:
            logger.warning("pool stock run could not save its item")
            outcome = StockOutcome.FAILED
        except ServiceBusyError:
            outcome = StockOutcome.BUSY
        except (UpstreamError, ContentBlockedError) as error:
            # Expected failures of a paid call end the run normally, so the scheduler's
            # asynchronous invocation is never retried into another paid call; the next
            # scheduled run tries again. Anything else propagates (the errors alarm).
            logger.warning("pool stock run failed", extra=error_fields(error))
            outcome = StockOutcome.FAILED
        return StockResult(outcome, adopted)

    def _stock_once(
        self,
        choose: Callable[[_Pool, list[Reservation]], tuple[FillTarget, GenerationPlan]],
        pay: Callable[[], None],
    ) -> StockOutcome:
        unvoiced = self.unvoiced_items()
        if unvoiced:
            self._render_pool_clip(unvoiced[0], pay)
            return StockOutcome.VOICED
        self._fill(choose, pay)
        return StockOutcome.FILLED

    def unvoiced_items(self) -> list[PoolItem]:
        """Pooled voice items whose clip has not been rendered yet, in pool order; withdrawn
        items are never newly served, so their clips are not paid for (one already served
        is rendered on request, pool_clip)."""
        owner = pool_audio_owner(PRACTICE)
        return [
            i
            for i in self._pool().items
            if i.channel is ScenarioType.VOICE
            and not withdrawn(i)
            and not self._audio.exists(owner, i.id)
        ]

    def _render_pool_clip(self, item: PoolItem, charge: Callable[[], None]) -> None:
        self._clips.ensure(
            pool_audio_owner(PRACTICE),
            self._entry(item.id).scenario,
            claim=lambda token, now, until: self._store.claim_pool_audio(
                PRACTICE, item.id, token, now, until
            ),
            release=lambda token, now: self._store.release_pool_audio_claim(
                PRACTICE, item.id, token, now
            ),
            charge=charge,
        )

    def pool_clip(self, user_id: str, item_id: str) -> Scenario:
        """createPoolItemAudio: make sure the clip of a pool item this learner was served
        exists, rendering it (once, for everyone) against the learner's `audio` quota when
        the filler has not yet. Returns the scenario."""
        scenario = self.served_pool_scenario(user_id, item_id)
        self._clips.ensure(
            pool_audio_owner(PRACTICE),
            scenario,
            claim=lambda token, now, until: self._store.claim_pool_audio(
                PRACTICE, item_id, token, now, until
            ),
            release=lambda token, now: self._store.release_pool_audio_claim(
                PRACTICE, item_id, token, now
            ),
            charge=lambda: self._quota.consume(user_id, QuotaKind.AUDIO),
        )
        return scenario

    def served_pool_scenario(self, user_id: str, item_id: str) -> Scenario:
        """A pool scenario this learner has been served (an item of one of their rounds or
        reviews); not found for any other, so a learner can reach only what they were
        given."""
        state = self._store.get_learner(user_id)
        if item_id not in self._store.get_served(user_id, state.served_count).ids:
            raise ScenarioNotFoundError
        return self._entry(item_id).scenario

    # Progress, reviews and analyses

    def progression(self, user_id: str) -> ProgressionView:
        """The progress page, whether a round can start (practice) and the open round, so
        the dashboard needs no other request to choose what to show."""
        now = self._clock()
        state = self._current(user_id)
        practice = self._practice_snapshot(user_id, state)
        page = ln.progression(state, now, practice.held)
        return ProgressionView(
            **{name: getattr(page, name) for name in ln.Progression.model_fields},
            practice=self._practice_view(user_id, state, practice),
            open_round=self._open_round_view(state, now),
        )

    @staticmethod
    def _open_round_view(state: ln.LearnerState, now: datetime) -> OpenRoundView | None:
        """The learner's open round without its items (getProgression's `openRound`, and
        what a refused conditional start returns), or None when none is open."""
        open_ = state.open_round
        if open_ is None:
            return None
        round_ = open_.round
        return OpenRoundView(
            id=round_.id,
            status=RoundState.EXPIRED if is_expired(round_, now) else RoundState.OPEN,
            opened_at=round_.opened_at,
            expires_at=round_.expires_at,
            item_count=len(round_.items),
            answered=len(open_.answers),
            corrections=ln.corrections_of(round_, open_.answers, open_.corrections),
            kind=open_.kind,
        )

    def practice(self, user_id: str) -> PracticeView:
        state = self._current(user_id)
        return self._practice_view(user_id, state, self._practice_snapshot(user_id, state))

    @staticmethod
    def _items_needed(practice: _Practice) -> int:
        """New scenarios needed before a round can start: what every read and fill reports.
        None while a round can start as it is, of new items or of revisits."""
        if practice.next in (NextRound.NEW, NextRound.REVISITS):
            return 0
        return items_needed(
            practice.pool,
            practice.round_seen_ids,
            practice.round_seen_templates,
            reserved=list(practice.reserved),
            open_places=taken_by(practice.open_places),
        )

    def _practice_view(
        self, user_id: str, state: ln.LearnerState, practice: _Practice
    ) -> PracticeView:
        """Whether a round that counts can start for this learner, in aggregate counts, and
        how many fix-it checks can start now (a way forward when no round can)."""
        seen_ids, seen_templates = practice.round_seen_ids, practice.round_seen_templates
        reserved = list(practice.reserved)
        pool, places = practice.pool, taken_by(practice.open_places)
        now = self._clock()
        needed = self._items_needed(practice)
        next_revisit = None
        match practice.next:
            case NextRound.NEW | NextRound.REVISITS:  # what startRound composes now
                status = PracticeStatus.READY
            case NextRound.FILL:
                status = PracticeStatus.PREPARING
            case NextRound.NONE:
                # No fill can make a round of new items, and too few revisits are due: the
                # only way back is time.
                status = PracticeStatus.OUT_OF_PRACTICE
                next_revisit = self._next_revisit_at(state, practice, now)
        checks = ln.fix_it_summary(state, now, practice.held).ready
        return PracticeView(
            status=status,
            items_needed=needed,
            fills_available=self._quota.available(user_id, QuotaKind.POOL),
            fresh_rounds_left=fresh_rounds_left(
                pool, reserved, seen_ids, seen_templates, open_places=places
            ),
            fix_it_checks_ready=checks,
            next_revisit_at=next_revisit,
        )

    def _next_revisit_at(
        self, state: ln.LearnerState, practice: _Practice, now: datetime
    ) -> datetime | None:
        """The earliest instant a round of revisits can start by time alone, with the pool
        and the learner's lists as they are now: of the moments more revisits come due, the
        first at which the whole read (the pairs held for fix-it checks included, which
        time also changes) says NextRound.REVISITS, so what is promised is what a start
        then does."""
        seen = Counted(
            ids=practice.seen_ids,
            templates=practice.seen_templates,
            open_places=practice.open_places,
        )
        tiers = preferred_tiers(state.skill)
        moments = revisit_moments(
            practice.pool,
            practice.seen_ids,
            practice.premises,
            after=now,
            modules=MODULES,
            in_view=practice.in_view,
        )
        for moment in moments:
            held = fx.holds(
                state.fix_its,
                new_to_learner(practice.pool, seen.ids, seen.templates),
                tiers,
                seen.open_places,
                returning=self._revisits(
                    practice.pool,
                    seen,
                    practice.premises,
                    in_view=practice.in_view,
                    modules=MODULES,
                    at=moment,
                ),
            )
            then = self._with_next(replace(practice, held=held), seen, moment)
            if then.next is NextRound.REVISITS:
                return moment
        return None

    # Fix-its and records

    def _fix_it_view(
        self, fix_it: FixIt, state: ln.LearnerState, held: dict[str, fx.CheckPair]
    ) -> FixItView:
        scenario = self._entry(fix_it.id).scenario
        return FixItView.of(fix_it, scenario, state_of(fix_it, self._clock(), fix_it.id in held))

    def fix_its(self, user_id: str) -> FixItListView:
        """getFixIts: the open fix-its, those waiting on the learner first."""
        state = self._current(user_id)
        held = self._practice_snapshot(user_id, state).held
        now = self._clock()
        order = {
            FixItState.SEE_WHY: 0,
            FixItState.READY: 1,
            FixItState.WAITING: 2,
            FixItState.WAITING_FOR_CONTENT: 3,
        }
        ranked = sorted(
            state.fix_its,
            key=lambda f: (order[state_of(f, now, f.id in held)], f.opened_at, f.id),
        )
        return FixItListView(
            items=tuple(self._fix_it_view(f, state, held) for f in ranked[:FIX_IT_PAGE]),
            total=len(state.fix_its),
        )

    def acknowledge_fix_it(self, user_id: str, item_id: str) -> FixItView:
        """acknowledgeFixIt: the fix-it's first step, recorded once."""
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, tuple[FixIt, ln.LearnerState]]:
            new_state, fix_it = ln.acknowledge_fix_it(state, item_id, now)
            if new_state == state:
                return None, (fix_it, state)
            return _Change(state=new_state), (fix_it, new_state)

        fix_it, state = self._mutate(user_id, change)
        return self._fix_it_view(fix_it, state, self._practice_snapshot(user_id, state).held)

    def records(self, user_id: str, cursor: str | None = None) -> LearnerRecordsView:
        """getLearnerRecords: the learner's own module scores and one page of each log, from
        `cursor` (None: the start); `next_cursor` names the next page until both logs are
        read. A page holds at most RECORDS_PAGE entries of each log, so a response stays
        small however long the learner's history. What a migration in memory recorded and
        has not written yet is read after the stored entries, numbered as it will be."""
        state = self._current(user_id)
        answers_from, events_from = _records_cursor(cursor)
        pending = state.outbox
        answers = self._log_page(
            answers_from,
            state.answer_log_count,
            pending.answers,
            lambda start, stop: self._store.get_answer_log(user_id, start, stop),
        )
        events = self._log_page(
            events_from,
            state.module_event_count,
            pending.events,
            lambda start, stop: self._store.get_module_events(user_id, start, stop),
        )
        answers_to = answers_from + len(answers)
        events_to = events_from + len(events)
        more = answers_to < state.answer_log_count + len(pending.answers) or (
            events_to < state.module_event_count + len(pending.events)
        )
        return LearnerRecordsView.of(
            generated_at=self._clock(),
            modules=tuple(ln.module_view(state, m) for m in MODULES),
            answers=answers,
            answers_from=answers_from,
            events=events,
            events_from=events_from,
            next_cursor=f"{answers_to}.{events_to}" if more else None,
        )

    @staticmethod
    def _log_page[E](
        start: int,
        stored: int,
        pending: tuple[E, ...],
        read: Callable[[int, int], tuple[E, ...]],
    ) -> tuple[E, ...]:
        """Entries start .. start + RECORDS_PAGE of a log whose first `stored` entries are
        in the store and whose next ones are `pending`."""
        total = stored + len(pending)
        if start > total:
            raise RecordsCursorError
        stop = min(total, start + RECORDS_PAGE)
        from_store = read(start, min(stop, stored)) if start < stored else ()
        return (*from_store, *pending[max(0, start - stored) : max(0, stop - stored)])

    def reviews(self, user_id: str) -> list[ReviewItemView]:
        state = self._current(user_id)
        return [
            ReviewItemView(
                scenario=self._entry(e.item_id).scenario.view(),
                missed_at=e.missed_at,
                attempts=e.attempts,
            )
            for e in ln.pending_reviews(state)
        ]

    def review(
        self, user_id: str, item_id: str, verdict: Verdict, attempt: int | None = None
    ) -> ReviewGradeView:
        """answerReviewItem: one numbered attempt (None: the next one, as a client before
        1.7.0 sends it). A retried attempt returns what was recorded and writes nothing; one
        out of step is refused (learner.AttemptOutOfStepError)."""
        now = self._clock()
        ln_state = self._store.get_learner(user_id)
        ln.find_review(ln_state, item_id)  # 404 before reading the pool
        entry = self._entry(item_id)

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[ln.ReviewGrade, XpChange]]:
            new_state, grade = ln.review(state, entry.item, verdict, now, attempt)
            xp = XpChange.of(state.total_xp, new_state.total_xp)
            return (None if new_state == state else _Change(state=new_state)), (grade, xp)

        grade, xp = self._mutate(user_id, change)
        graded = GradedView.of(entry.scenario, grade.verdict, grade.xp, xp)
        return ReviewGradeView(**graded.model_dump(), attempt=grade.attempt)

    def record_analysis(self, user_id: str) -> ln.AnalysisAward:
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.AnalysisAward]:
            new_state, award = ln.record_analysis(state, now)
            return _Change(state=new_state), award

        return self._mutate(user_id, change)
