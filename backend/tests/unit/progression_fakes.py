"""An in-memory ProgressionStore with the adapter's semantics, for service tests."""

from collections.abc import Callable

from phishai.domain.models import Scenario
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.ports import LearnerWrite, PoolEntry, ProfileVersionConflictError, ServedSets


class FakeProgressionStore:
    def __init__(self) -> None:
        self.learners: dict[str, ln.LearnerState] = {}
        self.served: dict[str, tuple[set[str], set[str]]] = {}
        self.closed: dict[tuple[str, str], ln.ClosedRecord] = {}
        self.pool: dict[ItemUse, list[PoolEntry]] = {use: [] for use in ItemUse}
        self.writes: list[LearnerWrite] = []
        # Run before the next save, to simulate a concurrent writer (then removed).
        self.before_save: list[Callable[[], object]] = []
        self.conflicts = 0  # saves to refuse as contended, before any other check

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
        if write.closed is not None:
            key = (user_id, write.closed.round.id)
            if key in self.closed:
                raise ProfileVersionConflictError
            self.closed[key] = write.closed
        ids, templates = self.served.setdefault(user_id, (set(), set()))
        ids |= {i.id for i in write.served}
        templates |= {i.template_id for i in write.served}
        self.learners[user_id] = write.state
        self.writes.append(write)

    def get_closed_round(self, user_id: str, round_id: str) -> ln.ClosedRecord | None:
        return self.closed.get((user_id, round_id))

    def get_pool(self, use: ItemUse) -> list[PoolItem]:
        return [entry.item for entry in self.pool[use]]

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None:
        return next((e for e in self.pool[use] if e.item.id == item_id), None)

    def add_pool_item(self, use: ItemUse, scenario: Scenario, item: PoolItem) -> None:
        self.pool[use].append(PoolEntry(scenario=scenario, item=item))
