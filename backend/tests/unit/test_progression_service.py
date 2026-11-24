"""ProgressionService under concurrency and retries: double submits, two devices, a round
completed twice, writes that keep conflicting."""

from datetime import UTC, datetime, timedelta
from random import Random

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import Scenario, Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.views import RoundState
from phishai.progression_service import MAX_WRITE_RETRIES, PoolItemMissingError, ProgressionService
from tests.unit.progression_fakes import FakeProgressionStore

USER = "user-1"
NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
SCENARIOS = {s.id: s for s in load_demo_pool()}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Unused:
    def generate(self, *_: object) -> Scenario:
        raise AssertionError("no model call expected")

    def consume(self, *_: object) -> None:
        raise AssertionError("no quota expected")


def _service(store: FakeProgressionStore, clock: Clock) -> ProgressionService:
    for scenario in SCENARIOS.values():
        store.add_pool_item(
            ItemUse.PRACTICE, scenario, pool_item(scenario, f"tpl-{scenario.id}", ItemUse.PRACTICE)
        )
    return ProgressionService(
        store=store,
        generator=Unused(),
        quota=Unused(),  # type: ignore[arg-type]
        clock=clock,
        rng=Random(7),
        new_id=lambda: "unused",
        sleep=lambda _: None,
    )


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> FakeProgressionStore:
    return FakeProgressionStore()


def _ids(service: ProgressionService) -> list[str]:
    return [i.scenario.id for i in service.current_round(USER).items]


def test_a_double_submit_during_a_conflict_pays_once(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Device B's answer lands between device A's read and write: A re-reads, finds the
    item answered and returns B's recorded verdict instead of paying again."""
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    item_id = _ids(service)[0]
    truth = SCENARIOS[item_id].answer
    other = Verdict.LEGITIMATE if truth is Verdict.PHISHING else Verdict.PHISHING

    store.before_save.append(lambda: service.answer(USER, "round-0001", item_id, truth))
    result = service.answer(USER, "round-0001", item_id, other)
    assert result.verdict is truth  # the first recorded verdict wins
    state = store.get_learner(USER)
    assert state.total_xp == result.xp_awarded
    assert len(state.open_round.answers) == 1  # type: ignore[union-attr]


def test_two_devices_answering_different_items_both_count(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    first, second = _ids(service)[:2]
    store.before_save.append(
        lambda: service.answer(USER, "round-0001", second, SCENARIOS[second].answer)
    )
    service.answer(USER, "round-0001", first, SCENARIOS[first].answer)
    state = store.get_learner(USER)
    assert set(state.open_round.answers) == {first, second}  # type: ignore[union-attr]
    assert state.version == 3


def test_a_round_completed_twice_at_once_earns_once(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    for item_id in _ids(service):
        service.answer(USER, "round-0001", item_id, SCENARIOS[item_id].answer)
    clock.now += timedelta(minutes=3)
    store.before_save.append(lambda: service.complete(USER, "round-0001"))
    summary = service.complete(USER, "round-0001")
    assert summary == service.complete(USER, "round-0001")
    state = store.get_learner(USER)
    assert state.total_xp == summary.total_xp
    assert summary.xp.completion_bonus == 10
    assert state.streak.current == 1


def test_a_start_retried_while_the_first_is_writing_returns_the_same_round(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    store.before_save.append(lambda: service.start_round(USER, "round-0001", "UTC"))
    second = service.start_round(USER, "round-0001", "UTC")
    assert not second.created
    assert second.view.round.status is RoundState.OPEN
    assert store.get_learner(USER).served_count == len(second.view.round.items)


def test_writes_that_keep_conflicting_save_nothing_and_are_busy(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    store.conflicts = MAX_WRITE_RETRIES
    with pytest.raises(ServiceBusyError):
        service.start_round(USER, "round-0001", "UTC")
    assert store.writes == []
    store.conflicts = MAX_WRITE_RETRIES - 1
    assert service.start_round(USER, "round-0001", "UTC").created


def test_a_missing_pool_scenario_is_a_defect_not_a_silent_gap(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    store.pool[ItemUse.PRACTICE].clear()
    with pytest.raises(PoolItemMissingError):
        service.current_round(USER)


def test_late_completion_of_a_finished_round_counts_across_the_day_boundary(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Finished at 23:59 in Tokyo, completed after midnight: the streak day is the day
    it was played, and it is the first round of that day."""
    service = _service(store, clock)
    clock.now = datetime(2026, 11, 23, 14, 50, tzinfo=UTC)  # 23:50 in Tokyo
    service.start_round(USER, "round-0001", "Asia/Tokyo")
    for item_id in _ids(service):
        clock.now += timedelta(seconds=60)
        service.answer(USER, "round-0001", item_id, SCENARIOS[item_id].answer)
    clock.now += timedelta(minutes=20)  # past midnight, and past the round's expiry
    summary = service.complete(USER, "round-0001")
    assert summary.status.value == "counts"
    state = store.get_learner(USER)
    assert state.streak.day is not None
    assert state.streak.day.day.isoformat() == "2026-11-23"
