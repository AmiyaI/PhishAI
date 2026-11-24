"""Use cases for rounds, the shared practice pool, reviews and the progress page.

Every event is a read of the learner state, a pure transition
(phishai.domain.progression.learner) and one conditional transaction that writes the new
state with everything that belongs to the event (the served sets, the closed round). A
concurrent event by the same learner (a second device, a double submit) makes the write
fail; it is re-read and retried after a jittered backoff, and then either finds its event
already recorded and returns that, or applies it to the newer state. Contention that
outlasts the retries is ServiceBusyError (503 with Retry-After) and nothing was written.

Starting a round, answering, completing and reviewing never call a model and count
against no quota. Only addPracticePoolItem calls one, after the `model` quota counted it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from random import Random

from phishai.backoff import full_jitter
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import Verdict
from phishai.domain.progression import learner as ln
from phishai.domain.progression.days import local_date
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    PoolExhaustedError,
    fill_target,
    items_needed,
    plan_fill,
    plan_template,
    pool_item,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, Round, compose_round
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.views import (
    GradedView,
    PoolFillView,
    ReviewItemView,
    RoundItemView,
    RoundStartView,
    RoundState,
    RoundView,
)
from phishai.domain.quota import QuotaKind
from phishai.ports import (
    LearnerWrite,
    PoolEntry,
    ProfileVersionConflictError,
    ProgressionStore,
    ScenarioGenerator,
)
from phishai.quota_gate import QuotaGate

MAX_WRITE_RETRIES = 4
WRITE_CONFLICT_BACKOFF_SECONDS = 0.025  # times 2^retry, with full jitter
# A closed round is kept this long so a retried completion or answer returns what was
# recorded. Its answers already live on in the learner state's tallies, so nothing is lost
# when it expires.
CLOSED_ROUND_RETENTION = timedelta(days=30)
PRACTICE = ItemUse.PRACTICE


class PoolItemMissingError(RuntimeError):
    """A pool descriptor names a scenario the pool does not hold: a storage defect."""


@dataclass(frozen=True, slots=True)
class _Change:
    """A transition's new state and what is written with it."""

    state: ln.LearnerState
    served: tuple[PoolItem, ...] = ()
    served_from: int = 0
    closed: ln.ClosedRecord | None = None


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
    ) -> None:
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

    def start_round(self, user_id: str, round_id: str, time_zone: str) -> RoundStartResult:
        now = self._clock()

        def change(
            state: ln.LearnerState,
        ) -> tuple[_Change | None, tuple[bool, ln.LearnerState, ln.ClosedRecord | None]]:
            if state.open_round is not None and state.open_round.round.id == round_id:
                return None, (False, state, None)
            if self._store.get_closed_round(user_id, round_id) is not None:
                return None, (False, state, None)
            state = ln.with_time_zone(state, time_zone, now)
            seen = self._store.get_served(user_id, state.served_count)
            pool = self._store.get_pool(PRACTICE)
            plan = compose_round(
                pool,
                weak_categories=ln.weakest_categories(state),
                tiers=preferred_tiers(state.skill),
                seen_ids=seen.ids,
                seen_templates=seen.templates,
                rng=self._rng,
            )
            least = DEFAULT_ROUND_RULES.min_per_class
            if any(sum(i.answer is v for i in plan.items) < least for v in Verdict):
                raise PoolExhaustedError(items_needed(pool, seen.ids, seen.templates))
            served = ln.serve(plan.items, seen.ids, seen.templates)
            new_state, closed = ln.start(state, served, round_id=round_id, now=now)
            return _Change(
                state=new_state,
                served=plan.items,
                served_from=state.served_count,
                closed=closed,
            ), (True, new_state, closed)

        created, state, closed = self._mutate(user_id, change)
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

    def _replay(self, user_id: str, round_id: str) -> RoundView:
        state = self._store.get_learner(user_id)
        if state.open_round is not None and state.open_round.round.id == round_id:
            open_ = state.open_round
            return self._round_view(open_.round, open_.answers, RoundState.OPEN, state.time_zone)
        record = self._store.get_closed_round(user_id, round_id)
        if record is None:
            raise ln.RoundNotOpenError
        return self._round_view(record.round, record.answers, RoundState.CLOSED, state.time_zone)

    def current_round(self, user_id: str) -> RoundView:
        state = self._store.get_learner(user_id)
        if state.open_round is None:
            raise ln.RoundNotOpenError
        open_ = state.open_round
        return self._round_view(open_.round, open_.answers, RoundState.OPEN, state.time_zone)

    def answer(self, user_id: str, round_id: str, item_id: str, verdict: Verdict) -> GradedView:
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.RecordedAnswer]:
            try:
                new_state, outcome = ln.answer(
                    state, round_id=round_id, item_id=item_id, verdict=verdict, now=now
                )
            except ln.RoundNotOpenError:
                return None, self._recorded_in_closed(user_id, round_id, item_id)
            if not outcome.new:
                return None, outcome.recorded
            return _Change(state=new_state), outcome.recorded

        recorded = self._mutate(user_id, change)
        return GradedView.of(self._entry(item_id).scenario, recorded.verdict, recorded.xp)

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

    def add_pool_item(self, user_id: str) -> PoolFillView:
        """Generate one item for what this learner's next full round lacks. Everything that
        can refuse (pool already sufficient, no fresh template) refuses before the quota
        counts; the quota counts before the model is called."""
        state = self._store.get_learner(user_id)
        seen = self._store.get_served(user_id, state.served_count)
        pool = self._store.get_pool(PRACTICE)
        target = fill_target(
            pool,
            seen_ids=seen.ids,
            seen_templates=seen.templates,
            tiers=preferred_tiers(state.skill),
            rng=self._rng,
        )
        plan = plan_fill(
            target,
            weak_categories=ln.weakest_categories(state),
            pool_templates={i.template_id for i in pool},
            seen_templates=seen.templates,
            rng=self._rng,
            today=local_date(self._clock(), state.zone),
        )
        self._quota.consume(user_id, QuotaKind.MODEL)
        scenario = self._generator.generate(plan, self._new_id())
        item = pool_item(scenario, plan_template(plan), PRACTICE)
        self._store.add_pool_item(PRACTICE, scenario, item)
        return PoolFillView(items_needed=items_needed([*pool, item], seen.ids, seen.templates))

    # Progress, reviews and analyses

    def progression(self, user_id: str) -> ln.Progression:
        return ln.progression(self._store.get_learner(user_id), self._clock())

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

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.ReviewOutcome]:
            new_state, outcome = ln.review(state, entry.item, verdict, now)
            return (None if new_state == state else _Change(state=new_state)), outcome

        outcome = self._mutate(user_id, change)
        return GradedView.of(entry.scenario, outcome.verdict, outcome.xp)

    def record_analysis(self, user_id: str) -> ln.AnalysisAward:
        now = self._clock()

        def change(state: ln.LearnerState) -> tuple[_Change | None, ln.AnalysisAward]:
            new_state, award = ln.record_analysis(state, now)
            return _Change(state=new_state), award

        return self._mutate(user_id, change)
