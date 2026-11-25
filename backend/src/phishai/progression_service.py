"""Use cases for rounds, the shared practice pool, reviews and the progress page.

Every event is a read of the learner state, a pure transition
(phishai.domain.progression.learner) and one conditional transaction that writes the new
state with everything that belongs to the event (the served sets, the closed round). A
concurrent event by the same learner (a second device, a double submit) makes the write
fail; it is re-read and retried after a jittered backoff, and then either finds its event
already recorded and returns that, or applies it to the newer state. Contention that
outlasts the retries is ServiceBusyError (503 with Retry-After) and nothing was written.

Starting a round, answering, completing and reviewing never call a model and count
against no quota. Only pool fills call one: the scheduled filler (stock_pool) and a
learner's addPracticePoolItem, both counted against the `pool` quota (never the
analyzer's `model` quota) after a reservation made the fill visible to every other
request and before the model is called.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from random import Random

from phishai.backoff import full_jitter
from phishai.clips import ClipRenderer
from phishai.domain.errors import (
    ContentBlockedError,
    CountedNotSavedError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
    UpstreamError,
)
from phishai.domain.generation import GenerationPlan
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    FillTarget,
    ItemState,
    OutOfPracticeError,
    PoolExhaustedError,
    Reservation,
    canonical_seen,
    claim_generation,
    fill_target,
    fresh_rounds_left,
    item_state,
    items_needed,
    live_reservations,
    plan_fill,
    plan_template,
    pool_item,
    practice_left,
    servable,
    stock_target,
    unavailable_templates,
    withdrawn,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, Round, compose_round, is_expired
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.views import (
    GradedView,
    OpenRoundView,
    PoolFillView,
    PracticeStatus,
    PracticeView,
    ProgressionView,
    ReviewItemView,
    RoundItemView,
    RoundStartView,
    RoundState,
    RoundView,
    XpChange,
)
from phishai.domain.quota import QuotaKind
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
    ServedSets,
    pool_audio_owner,
)
from phishai.quota_gate import QuotaGate

# Logged (with the count only) on every pool read that finds items not judged under the
# content rules in force (pool.ItemState.UNVERIFIED); infra/function-contract.json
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


type _Pool = tuple[PoolItem, ...]


class _StockedError(Exception):
    """Internal: the filler found every template published; nothing to reserve or count."""


class PoolItemMissingError(RuntimeError):
    """A pool descriptor names a scenario the pool does not hold: a storage defect."""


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
    STOCKED = "stocked"  # every template published and every clip rendered: nothing paid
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
    ) -> None:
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
        that returns no _Change found its event already recorded and writes nothing."""
        for retry in range(MAX_WRITE_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, WRITE_CONFLICT_BACKOFF_SECONDS, self._rng))
            state = self._store.get_learner(user_id)
            pending, result = change(state)
            if pending is None:
                return result
            closed = pending.closed
            write = LearnerWrite(
                state=pending.state.model_copy(update={"version": state.version + 1}),
                expected_version=state.version,
                served=pending.served,
                served_from=pending.served_from,
                served_on=pending.served_on,
                closed=closed,
                closed_expires_at=(
                    closed.summary.closed_at + CLOSED_ROUND_RETENTION if closed else None
                ),
            )
            try:
                self._store.save_learner(user_id, write)
            except ProfileVersionConflictError:
                continue
            return result
        raise ServiceBusyError

    def _pool(self) -> PoolSnapshot:
        """The practice pool as read. Items not judged under the content rules in force are
        never served or replaced (pool.ItemState.UNVERIFIED); each read that finds any logs
        POOL_ITEMS_UNVERIFIED with their count, which the stack's alarm counts
        (infra/function-contract.json, logMetrics), until the owner's revalidation
        (seed_practice_pool.py --backfill) has judged them."""
        snapshot = self._store.get_pool(PRACTICE)
        unverified = sum(item_state(i) is ItemState.UNVERIFIED for i in snapshot.items)
        if unverified:
            logger.warning(POOL_ITEMS_UNVERIFIED, extra={"pool_items": unverified})
        return snapshot

    def _seen(self, user_id: str, served_from: int) -> ServedSets:
        """What the learner has been served, each alias met standing for its entry too
        (canonical_seen), as every readiness, fill and round rule reads it."""
        served = self._store.get_served(user_id, served_from)
        return ServedSets(ids=served.ids, templates=canonical_seen(served.templates))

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
    ) -> RoundView:
        items = []
        for served in round_.items:
            scenario = self._entry(served.item.id).scenario
            recorded = answers.get(served.item.id)
            result = GradedView.of(scenario, recorded.verdict, recorded.xp) if recorded else None
            items.append(RoundItemView(scenario=scenario.view(), result=result))
        return RoundView(
            id=round_.id,
            status=status,
            opened_at=round_.opened_at,
            expires_at=round_.expires_at,
            time_zone=time_zone,
            items=tuple(items),
        )

    # Rounds

    def start_round(self, user_id: str, round_id: str, time_zone: str | None) -> RoundStartResult:
        """Open a new round. The open round is closed first under its own zone and state,
        then the zone is taken (None keeps the stored one), then the round is composed from
        the resulting skill: all in the one write of the event."""
        now = self._clock()

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[bool, ln.LearnerState, ln.ClosedRecord | None]]:
            if state.open_round is not None and state.open_round.round.id == round_id:
                return None, (False, state, None)
            if self._store.get_closed_round(user_id, round_id) is not None:
                return None, (False, state, None)
            served_from = state.served_count
            state, closed = ln.prepare_start(state, time_zone, now)
            seen = self._seen(user_id, served_from)
            snapshot = self._pool()
            pool = snapshot.items
            plan = compose_round(
                servable(pool),
                weak_categories=ln.weakest_categories(state),
                tiers=preferred_tiers(state.skill),
                seen_ids=seen.ids,
                seen_templates=seen.templates,
                rng=self._rng,
            )
            least = DEFAULT_ROUND_RULES.min_per_class
            if any(sum(i.answer is v for i in plan.items) < least for v in Verdict):
                reserved = live_reservations(snapshot.reserved, now)
                if not practice_left(pool, reserved, seen.ids, seen.templates):
                    raise OutOfPracticeError
                raise PoolExhaustedError
            served = ln.serve(plan.items, seen.ids, seen.templates)
            new_state, _ = ln.start(state, served, round_id=round_id, now=now)
            return _Change(
                state=new_state,
                served=plan.items,
                served_from=served_from,
                served_on=now.astimezone(UTC).date(),
                closed=closed,
            ), (True, new_state, closed)

        try:
            created, state, closed = self._mutate(user_id, change)
        except (OutOfPracticeError, PoolExhaustedError) as error:
            raise error.explained(self.practice(user_id)) from None
        if created:
            assert state.open_round is not None  # noqa: S101 - start always opens one
            view = self._round_view(state.open_round.round, {}, RoundState.OPEN, state.time_zone)
            closed_summary = closed.summary if closed else None
            return RoundStartResult(
                created=True, view=RoundStartView(round=view, closed_round=closed_summary)
            )
        return RoundStartResult(
            created=False, view=RoundStartView(round=self._replay(user_id, round_id))
        )

    def _open_view(self, state: ln.LearnerState) -> RoundView:
        """The learner's open round, as expired once past its expiry (answers refused)."""
        assert state.open_round is not None  # noqa: S101 - callers check
        open_ = state.open_round
        status = RoundState.EXPIRED if is_expired(open_.round, self._clock()) else RoundState.OPEN
        return self._round_view(open_.round, open_.answers, status, state.time_zone)

    def _replay(self, user_id: str, round_id: str) -> RoundView:
        state = self._store.get_learner(user_id)
        if state.open_round is not None and state.open_round.round.id == round_id:
            return self._open_view(state)
        record = self._store.get_closed_round(user_id, round_id)
        if record is None:
            raise ln.RoundNotOpenError
        return self._round_view(record.round, record.answers, RoundState.CLOSED, state.time_zone)

    def current_round(self, user_id: str) -> RoundView:
        state = self._store.get_learner(user_id)
        if state.open_round is None:
            raise ln.RoundNotOpenError
        return self._open_view(state)

    def answer(self, user_id: str, round_id: str, item_id: str, verdict: Verdict) -> GradedView:
        now = self._clock()

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[ln.RecordedAnswer, XpChange]]:
            unchanged = XpChange.of(state.total_xp, state.total_xp)
            try:
                new_state, outcome = ln.answer(
                    state, round_id=round_id, item_id=item_id, verdict=verdict, now=now
                )
            except ln.RoundNotOpenError:
                return None, (self._recorded_in_closed(user_id, round_id, item_id), unchanged)
            if not outcome.new:
                return None, (outcome.recorded, unchanged)
            xp = XpChange.of(state.total_xp, new_state.total_xp)
            return _Change(state=new_state), (outcome.recorded, xp)

        recorded, xp = self._mutate(user_id, change)
        return GradedView.of(self._entry(item_id).scenario, recorded.verdict, recorded.xp, xp)

    def _recorded_in_closed(self, user_id: str, round_id: str, item_id: str) -> ln.RecordedAnswer:
        """The answer a closed round recorded for the item (a retry after the round
        closed); refused when the round closed without it, not found otherwise."""
        record = self._store.get_closed_round(user_id, round_id)
        if record is None:
            raise ln.RoundNotOpenError
        recorded = record.answers.get(item_id)
        if recorded is not None:
            return recorded
        if any(served.item.id == item_id for served in record.round.items):
            raise ln.RoundClosedError
        raise ln.RoundItemNotFoundError

    def complete(self, user_id: str, round_id: str) -> ln.RoundSummary:
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.RoundSummary]:
            if state.open_round is not None and state.open_round.round.id == round_id:
                new_state, record = ln.close_open_round(state, now)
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
        state = self._store.get_learner(user_id)
        seen = self._seen(user_id, state.served_count)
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
            raise error.explained(self._practice(user_id, state)) from None
        # A parked item is part of the pool as read, as an indexed one is.
        kept = fill.outcome is not PoolAddOutcome.DUPLICATE
        pool = [*fill.pool, fill.item] if kept else fill.pool
        return PoolFillView(items_needed=items_needed(pool, seen.ids, seen.templates))

    def stock_pool(self, charge: Callable[[], None] | None = None) -> StockResult:
        """One run of the scheduled filler: index any parked items, then make one paid
        call for the shared pool. A pooled voice item without its clip comes first (its
        clip is rendered once, for everyone, so learners never wait on the small `audio`
        quota for it); otherwise one item is generated for a template the pool does not
        hold yet (stock_target). Counted against the `pool` quota under the filler's own
        principal and daily cap, which leaves room under the global limit for learners'
        fills (or by `charge`, which the seed script passes to enforce its own cap).
        Generates nothing, and counts nothing, once every template is published and every
        voice item has its clip."""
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
        state = self._store.get_learner(user_id)
        page = ln.progression(state, now)
        open_round = None
        if state.open_round is not None:
            round_ = state.open_round.round
            open_round = OpenRoundView(
                id=round_.id,
                status=RoundState.EXPIRED if is_expired(round_, now) else RoundState.OPEN,
                opened_at=round_.opened_at,
                expires_at=round_.expires_at,
                item_count=len(round_.items),
                answered=len(state.open_round.answers),
            )
        return ProgressionView(
            **{name: getattr(page, name) for name in ln.Progression.model_fields},
            practice=self._practice(user_id, state),
            open_round=open_round,
        )

    def practice(self, user_id: str) -> PracticeView:
        return self._practice(user_id, self._store.get_learner(user_id))

    def _practice(self, user_id: str, state: ln.LearnerState) -> PracticeView:
        """Whether a round that counts can start for this learner, in aggregate counts."""
        seen = self._seen(user_id, state.served_count)
        snapshot = self._pool()
        reserved = live_reservations(snapshot.reserved, self._clock())
        pool = snapshot.items
        needed = items_needed(pool, seen.ids, seen.templates)
        if not practice_left(pool, reserved, seen.ids, seen.templates):
            status = PracticeStatus.OUT_OF_PRACTICE
        elif needed == 0:
            status = PracticeStatus.READY
        else:
            status = PracticeStatus.PREPARING
        return PracticeView(
            status=status,
            items_needed=needed,
            fills_available=self._quota.available(user_id, QuotaKind.POOL),
            fresh_rounds_left=fresh_rounds_left(pool, reserved, seen.ids, seen.templates),
        )

    def reviews(self, user_id: str) -> list[ReviewItemView]:
        state = self._store.get_learner(user_id)
        return [
            ReviewItemView(scenario=self._entry(e.item_id).scenario.view(), missed_at=e.missed_at)
            for e in ln.pending_reviews(state)
        ]

    def review(self, user_id: str, item_id: str, verdict: Verdict) -> GradedView:
        now = self._clock()
        ln_state = self._store.get_learner(user_id)
        ln.find_review(ln_state, item_id)  # 404 before reading the pool
        entry = self._entry(item_id)

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[ln.ReviewOutcome, XpChange]]:
            new_state, outcome = ln.review(state, entry.item, verdict, now)
            xp = XpChange.of(state.total_xp, new_state.total_xp)
            return (None if new_state == state else _Change(state=new_state)), (outcome, xp)

        outcome, xp = self._mutate(user_id, change)
        return GradedView.of(entry.scenario, outcome.verdict, outcome.xp, xp)

    def record_analysis(self, user_id: str) -> ln.AnalysisAward:
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.AnalysisAward]:
            new_state, award = ln.record_analysis(state, now)
            return _Change(state=new_state), award

        return self._mutate(user_id, change)
