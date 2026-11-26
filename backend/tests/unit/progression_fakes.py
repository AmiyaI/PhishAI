"""An in-memory ProgressionStore with the adapter's semantics, for service tests."""

from collections.abc import Callable
from datetime import datetime

from phishai.adapters.dynamodb import PoolRevalidation, RevalidationPlan
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import Scenario
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import Reservation, live_reservations
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.progression.standing import needs_judgement, revalidated
from phishai.ports import (
    LearnerWrite,
    PoolAddOutcome,
    PoolEntry,
    PoolSnapshot,
    ProfileVersionConflictError,
    ServedSets,
)


class FakeProgressionStore:
    def __init__(self) -> None:
        self.learners: dict[str, ln.LearnerState] = {}
        self.commits = 0  # revalidations committed
        self.served: dict[str, tuple[set[str], set[str]]] = {}
        self.closed: dict[tuple[str, str], ln.ClosedRecord] = {}
        self.answer_logs: dict[str, list[AnswerEntry]] = {}
        self.event_logs: dict[str, list[ModuleEvent]] = {}
        self.pool: dict[ItemUse, list[PoolEntry]] = {use: [] for use in ItemUse}
        self.writes: list[LearnerWrite] = []
        # Run before the next save, to simulate a concurrent writer (then removed).
        self.before_save: list[Callable[[], object]] = []
        self.conflicts = 0  # saves to refuse as contended, before any other check
        self.reserved: dict[ItemUse, list[Reservation]] = {use: [] for use in ItemUse}
        self.revision: dict[ItemUse, int] = dict.fromkeys(ItemUse, 0)
        # (pool, template, generation) claimed -> item id
        self.templates: dict[tuple[ItemUse, str, int], str] = {}
        self.parked: dict[ItemUse, list[PoolEntry]] = {use: [] for use in ItemUse}
        # Run before the next reservation, to simulate a concurrent fill (then removed).
        self.before_reserve: list[Callable[[], object]] = []
        self.busy_publishes = 0  # publishes that stay contended (the item is parked)
        self.unsaved_publishes = 0  # publishes that can neither publish nor park
        self.audio_claims: dict[tuple[ItemUse, str], tuple[str, datetime]] = {}

    def get_learner(self, user_id: str) -> ln.LearnerState:
        return self.learners.get(user_id, ln.LearnerState())

    def get_served(self, user_id: str, served_count: int) -> ServedSets:
        ids, templates = self.served.get(user_id, (set(), set()))
        return ServedSets(ids=frozenset(ids), templates=frozenset(templates))

    def save_learner(self, user_id: str, write: LearnerWrite) -> None:
        if self.before_save:
            self.before_save.pop(0)()
        if self.conflicts:
            self.conflicts -= 1
            raise ProfileVersionConflictError
        if self.get_learner(user_id).version != write.expected_version:
            raise ProfileVersionConflictError
        answers = self.answer_logs.setdefault(user_id, [])
        events = self.event_logs.setdefault(user_id, [])
        if len(answers) != write.answers_from or len(events) != write.events_from:
            raise ProfileVersionConflictError  # as the adapter's page conditions
        if write.closed is not None:
            key = (user_id, write.closed.round.id)
            if key in self.closed:
                raise ProfileVersionConflictError
            self.closed[key] = write.closed
        ids, templates = self.served.setdefault(user_id, (set(), set()))
        ids |= {i.id for i in write.served}
        templates |= {i.template_id for i in write.served}
        answers += write.answers
        events += write.events
        self.learners[user_id] = write.state
        self.writes.append(write)

    def get_answer_log(self, user_id: str, start: int, stop: int) -> tuple[AnswerEntry, ...]:
        return tuple(self.answer_logs.get(user_id, [])[start:stop])

    def get_module_events(self, user_id: str, start: int, stop: int) -> tuple[ModuleEvent, ...]:
        return tuple(self.event_logs.get(user_id, [])[start:stop])

    def get_closed_round(self, user_id: str, round_id: str) -> ln.ClosedRecord | None:
        return self.closed.get((user_id, round_id))

    def get_pool(self, use: ItemUse) -> PoolSnapshot:
        indexed = tuple(entry.item for entry in self.pool[use])
        parked = tuple(entry.item for entry in self.parked[use])
        return PoolSnapshot(
            items=indexed + parked,  # parked items are part of the pool as read
            reserved=tuple(self.reserved[use]),
            revision=self.revision[use],
            count=len(indexed),
        )

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None:
        entries = [*self.pool[use], *self.parked[use]]
        return next((e for e in entries if e.item.id == item_id), None)

    def reserve_fill(
        self, use: ItemUse, reservation: Reservation, expected_revision: int, now: datetime
    ) -> bool:
        if self.before_reserve:
            self.before_reserve.pop(0)()
        if self.revision[use] != expected_revision:
            return False
        live = live_reservations(self.reserved[use], now)
        if any(r.template_id == reservation.template_id for r in live):
            return False
        self.reserved[use] = [*live, reservation]
        self.revision[use] += 1
        return True

    def release_fill(self, use: ItemUse, token: str, now: datetime) -> None:
        kept = [r for r in live_reservations(self.reserved[use], now) if r.token != token]
        if kept != self.reserved[use]:
            self.reserved[use] = kept
            self.revision[use] += 1

    def add_pool_item(
        self, use: ItemUse, scenario: Scenario, item: PoolItem, token: str | None = None
    ) -> PoolAddOutcome:
        if self.unsaved_publishes:
            self.unsaved_publishes -= 1
            raise ServiceBusyError  # neither published nor parked
        if self.busy_publishes:
            self.busy_publishes -= 1
            key = (use, item.template_id, item.generation)
            if key in self.templates:
                return PoolAddOutcome.DUPLICATE
            self.templates[key] = item.id  # parking claims the template too
            self.parked[use].append(PoolEntry(scenario=scenario, item=item))
            return PoolAddOutcome.PARKED
        return self._publish(use, PoolEntry(scenario=scenario, item=item), token)

    def _publish(self, use: ItemUse, entry: PoolEntry, token: str | None) -> PoolAddOutcome:
        key = (use, entry.item.template_id, entry.item.generation)
        self.reserved[use] = [r for r in self.reserved[use] if r.token != token]
        self.revision[use] += 1
        if key in self.templates and self.templates[key] != entry.item.id:
            return PoolAddOutcome.DUPLICATE
        if any(e.item.id == entry.item.id for e in self.pool[use]):
            return PoolAddOutcome.ADDED
        self.templates[key] = entry.item.id
        self.pool[use].append(entry)
        return PoolAddOutcome.ADDED

    def adopt_parked(self, use: ItemUse) -> int:
        parked, self.parked[use] = self.parked[use], []
        outcomes = [self._publish(use, entry, None) for entry in parked]
        return sum(o is PoolAddOutcome.ADDED for o in outcomes)

    def claim_pool_audio(
        self, use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        held = self.audio_claims.get((use, item_id))
        if held is not None and held[1] > now:
            return False
        self.audio_claims[(use, item_id)] = (token, expires_at)
        return True

    def release_pool_audio_claim(
        self, use: ItemUse, item_id: str, token: str, now: datetime
    ) -> None:
        held = self.audio_claims.get((use, item_id))
        if held is not None and held[0] == token:
            del self.audio_claims[(use, item_id)]

    def revalidate_pool(self, use: ItemUse) -> PoolRevalidation:
        """As DynamoRepository: each descriptor the revalidation judges (standing.needs_judgement)
        is judged again from its stored scenario; parked ones are then adopted."""
        return self.commit_revalidation(use, self.plan_revalidation(use))

    def plan_revalidation(self, use: ItemUse) -> RevalidationPlan:
        """As DynamoRepository: reads only."""
        indexed = [e.item for e in self.pool[use]]
        after = [
            revalidated(e.item, e.scenario) if needs_judgement(e.item) else e.item
            for e in self.pool[use]
        ]
        judged = tuple(
            (e.item, a, True) for e, a in zip(self.pool[use], after, strict=True) if a is not e.item
        )
        parked = tuple(
            (e.item, revalidated(e.item, e.scenario), True)
            for e in self.parked[use]
            if needs_judgement(e.item)
        )
        return RevalidationPlan(
            pages={0: (indexed, after)},
            judged=judged,
            parked=parked,
            pool_after=(*after, *(j for _, j, _ in parked)),
        )

    def commit_revalidation(self, use: ItemUse, plan: RevalidationPlan) -> PoolRevalidation:
        """As DynamoRepository: every judged descriptor written at once."""
        judged = {j.id: j for _, j, _ in (*plan.judged, *plan.parked)}
        for entries in (self.pool[use], self.parked[use]):
            for n, entry in enumerate(entries):
                if entry.item.id in judged:
                    entries[n] = PoolEntry(scenario=entry.scenario, item=judged[entry.item.id])
        self.commits += 1
        return PoolRevalidation.of(
            list(judged.values()), adopted=self.adopt_parked(use), still_parked=0
        )

    def record_review(self, use: ItemUse, scenario: Scenario) -> None:
        for entries in (self.pool[use], self.parked[use]):
            for n, entry in enumerate(entries):
                if entry.item.id == scenario.id:
                    entries[n] = PoolEntry(scenario=scenario, item=entry.item)
                    return
        raise AssertionError("a review is recorded for an item the pool holds")

    def add(self, use: ItemUse, scenario: Scenario, item: PoolItem) -> None:
        """Test setup: publish an item directly."""
        self._publish(use, PoolEntry(scenario=scenario, item=item), None)


class FakeAudio:
    """An AudioStore in memory: rendered clips by owner and scenario."""

    url_ttl_seconds = 300

    def __init__(self) -> None:
        self.objects: dict[str, str] = {}

    def exists(self, owner: str, scenario_id: str) -> bool:
        return f"{owner}/{scenario_id}" in self.objects

    def synthesize(self, owner: str, scenario_id: str, text: str) -> None:
        self.objects[f"{owner}/{scenario_id}"] = text

    def presign(self, owner: str, scenario_id: str) -> str:
        return f"https://bucket.example/{owner}/{scenario_id}?sig=1"
