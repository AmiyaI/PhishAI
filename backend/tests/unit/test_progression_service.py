"""ProgressionService under concurrency and retries: double submits, two devices, a round
completed twice, writes that keep conflicting."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

import pytest

from phishai import progression_service
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import (
    ContentBlockedError,
    CountedNotSavedError,
    ModelOutputError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
)
from phishai.domain.generation import GenerationPlan
from phishai.domain.models import (
    Scenario,
    ScenarioOrganization,
    ScenarioReview,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import learner as ln
from phishai.domain.progression import standing
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.levels import level_start
from phishai.domain.progression.pool import (
    FillInProgressError,
    OutOfPracticeError,
    PoolAlreadySufficientError,
    PoolExhaustedError,
    mid_migration,
    pool_item,
    template_catalog,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundStatus
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    ItemState,
    item_state,
    template_companies,
    withdrawn,
)
from phishai.domain.progression.views import PracticeStatus, RoundState
from phishai.domain.quota import QuotaKind, QuotaScope
from phishai.domain.review import REVIEW_RUBRIC
from phishai.ports import pool_audio_owner
from phishai.progression_service import (
    MAX_RESERVE_RETRIES,
    MAX_WRITE_RETRIES,
    POOL_FILLER,
    POOL_ITEMS_UNVERIFIED,
    PoolItemMissingError,
    ProgressionService,
    StockOutcome,
    StockResult,
)
from tests.pool_templates import demo_template
from tests.reviews import passing_review, with_review
from tests.unit.progression_fakes import FakeAudio, FakeProgressionStore

USER = "user-1"
OTHER = "user-2"
NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
SCENARIOS = {s.id: with_review(s) for s in load_demo_pool()}
FILLER_CAP = 6


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Unused:
    def generate(self, *_: object) -> Scenario:
        raise AssertionError("no model call expected")

    generate_reviewed = generate

    def review(self, *_: object) -> ScenarioReview:
        raise AssertionError("no model call expected")

    def consume(self, *_: object) -> None:
        raise AssertionError("no quota expected")

    def available(self, *_: object) -> int:
        return 0  # reading what is left counts nothing


def _service(store: FakeProgressionStore, clock: Clock) -> ProgressionService:
    for scenario in SCENARIOS.values():
        store.add(
            ItemUse.PRACTICE,
            scenario,
            pool_item(scenario, demo_template(scenario), ItemUse.PRACTICE),
        )
    return ProgressionService(
        store=store,
        generator=Unused(),
        quota=Unused(),  # type: ignore[arg-type]
        clock=clock,
        rng=Random(7),
        new_id=lambda: "unused",
        sleep=lambda _: None,
        audio=FakeAudio(),
        filler_daily_quota=6,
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


# Starting a round that replaces one: close it first, under its own zone and state.


def _big_pool(store: FakeProgressionStore, copies: int, generation: int = 0) -> None:
    """The demo scenarios several times over, each copy its own scenario and template (of
    the given generation: a later one never collides with a pooled item's claim)."""
    for n in range(copies):
        for scenario in SCENARIOS.values():
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            item = pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE, generation)
            store.add(ItemUse.PRACTICE, copy, item)


def _truth(store: FakeProgressionStore, item_id: str) -> Verdict:
    entry = store.get_pool_entry(ItemUse.PRACTICE, item_id)
    assert entry is not None
    return entry.scenario.answer


def _finish(
    service: ProgressionService, store: FakeProgressionStore, clock: Clock, round_id: str
) -> None:
    for item_id in _ids(service):
        clock.now += timedelta(seconds=60)
        service.answer(USER, round_id, item_id, _truth(store, item_id))


def test_a_replacing_start_with_a_new_zone_keeps_the_finished_rounds_own_day(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Finished just after midnight on November 24 in Tokyo, then replaced by a start that
    moves the learner to Los Angeles (where it is still November 23): the round is closed
    under Tokyo, as an explicit completion would, and only then does the zone change."""
    service = _service(store, clock)
    _big_pool(store, 3)
    clock.now = datetime(2026, 11, 21, 15, tzinfo=UTC)  # Tokyo first set two days earlier
    service.start_round(USER, "round-0001", "Asia/Tokyo")
    _finish(service, store, clock, "round-0001")  # no fix-it holds a pair back
    clock.now = datetime(2026, 11, 23, 15, 5, tzinfo=UTC)  # 00:05 on the 24th in Tokyo
    service.start_round(USER, "round-0002", "Asia/Tokyo")
    _finish(service, store, clock, "round-0002")
    clock.now += timedelta(minutes=5)
    started = service.start_round(USER, "round-0003", "America/Los_Angeles")
    assert started.view.closed_round is not None
    assert started.view.closed_round.status.value == "counts"
    state = store.get_learner(USER)
    assert state.time_zone == "America/Los_Angeles"
    assert state.streak.day is not None
    assert state.streak.day.day.isoformat() == "2026-11-24"


def test_a_replacing_start_composes_from_the_skill_the_closed_round_earned(
    store: FakeProgressionStore, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ "Start next round" and "complete, then start" choose difficulty from the same
    state: the skill estimate after the previous round closed."""
    service = _service(store, clock)
    _big_pool(store, 3)
    service.start_round(USER, "round-0001", "UTC")
    _finish(service, store, clock, "round-0001")
    used: list[object] = []
    real = preferred_tiers

    def spy(estimate: object, *args: object) -> object:
        used.append(estimate)
        return real(estimate, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(progression_service, "preferred_tiers", spy)
    before = store.get_learner(USER).skill
    service.start_round(USER, "round-0002", "UTC")
    after = store.get_learner(USER).skill
    assert after != before  # closing the round updated the estimate
    assert used  # the round and the items held for fix-its both read the estimate...
    assert all(estimate == after for estimate in used)  # ...as the closed round left it


def test_a_start_that_cannot_be_served_closes_and_changes_nothing(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    served = set(_ids(service))
    store.pool[ItemUse.PRACTICE] = [
        e for e in store.pool[ItemUse.PRACTICE] if e.item.id in served
    ]  # nothing fresh is left
    with pytest.raises(PoolExhaustedError) as refused:
        service.start_round(USER, "round-0002", "Europe/Paris")
    assert refused.value.practice is not None
    assert refused.value.practice.status is PracticeStatus.PREPARING
    state = store.get_learner(USER)
    assert state.open_round is not None
    assert state.open_round.round.id == "round-0001"
    assert state.time_zone == "UTC"


def test_a_learner_with_nothing_left_to_make_is_told_so(
    store: FakeProgressionStore, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(store, clock)
    store.pool[ItemUse.PRACTICE].clear()
    monkeypatch.setattr(progression_service, "practice_left", lambda *_: False)
    with pytest.raises(OutOfPracticeError) as refused:
        service.start_round(USER, "round-0001", "UTC")
    assert refused.value.practice is not None
    assert refused.value.practice.status is PracticeStatus.OUT_OF_PRACTICE
    assert service.progression(USER).practice == refused.value.practice


def test_an_open_round_past_its_expiry_is_settled_as_it_stood_when_it_expired(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The client need not compare expiresAt with its own clock: once it has passed, the
    round is closed (abandoned, dated at its expiry) by whatever reads it next; a read only
    settles it in memory, and the first write stores exactly that."""
    service = _service(store, clock)
    view = service.start_round(USER, "round-0001", "UTC").view.round
    assert view.status is RoundState.OPEN
    clock.now = view.expires_at
    assert service.current_round(USER).status is RoundState.OPEN  # answers still accepted
    clock.now += timedelta(days=7)
    with pytest.raises(ln.RoundNotOpenError):
        service.current_round(USER)
    assert store.get_learner(USER).open_round is not None  # reads never write
    assert service.progression(USER).open_round is None
    summary = service.complete(USER, "round-0001")  # the first write settles it
    assert summary.status is RoundStatus.ABANDONED
    assert summary.closed_at == view.expires_at
    assert store.get_learner(USER).open_round is None
    replay = service.start_round(USER, "round-0001", "UTC").view.round
    assert replay.status is RoundState.CLOSED


def test_the_progress_page_says_whether_a_round_can_start_and_shows_the_open_round(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    page = service.progression(USER)
    assert page.practice.status is PracticeStatus.READY
    assert page.practice.items_needed == 0
    assert page.open_round is None
    view = service.start_round(USER, "round-0001", "UTC").view.round
    open_round = service.progression(USER).open_round
    assert open_round is not None
    assert (open_round.id, open_round.status, open_round.answered) == (
        "round-0001",
        RoundState.OPEN,
        0,
    )
    assert open_round.item_count == len(view.items)
    clock.now = view.expires_at + timedelta(seconds=1)
    assert service.progression(USER).open_round is None  # settled as it is read


def test_an_answer_that_crosses_a_level_says_so(store: FakeProgressionStore, clock: Clock) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    item_id = _ids(service)[0]
    state = store.get_learner(USER)
    short = level_start(2) - 1  # 1 XP short of level 2
    store.learners[USER] = state.model_copy(update={"total_xp": short})
    result = service.answer(USER, "round-0001", item_id, SCENARIOS[item_id].answer)
    assert result.levels_gained == (2,)
    assert result.level is not None
    assert result.level.level == 2
    repeat = service.answer(USER, "round-0001", item_id, SCENARIOS[item_id].answer)
    assert repeat.levels_gained == ()


def test_an_unknown_zone_keeps_the_stored_one(store: FakeProgressionStore, clock: Clock) -> None:
    service = _service(store, clock)
    _big_pool(store, 2)
    service.start_round(USER, "round-0001", None)
    assert store.get_learner(USER).time_zone == "UTC"


# Pool fills: reserved before the paid call, published once per template.


class Quota:
    def __init__(self, limit: int = 100) -> None:
        self.charged: list[tuple[str, QuotaKind]] = []
        self.limit = limit

    def consume(self, user_id: str, kind: QuotaKind) -> None:
        if len(self.charged) >= self.limit:
            raise QuotaExceededError(kind, QuotaScope.GLOBAL, 60)
        self.charged.append((user_id, kind))

    def available(self, user_id: str, kind: QuotaKind) -> int:
        return max(0, self.limit - len(self.charged))

    def consume_system(self, principal: str, kind: QuotaKind, daily_cap: int) -> None:
        assert daily_cap == FILLER_CAP
        self.consume(principal, kind)


class Generator:
    """A scenario of the planned channel, answer and difficulty; runs `during` (once each)
    while the model would be working, to simulate a request that overlaps it."""

    def __init__(self) -> None:
        self.calls = 0
        self.reviews = 0
        self.during: list[Callable[[], object]] = []

    def generate_reviewed(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        return with_review(self.generate(plan, scenario_id))

    def review(self, scenario: Scenario, _: object) -> ScenarioReview:
        self.reviews += 1
        return passing_review(scenario)

    def generate(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        self.calls += 1
        if self.during:
            self.during.pop(0)()
        base = next(
            s
            for s in SCENARIOS.values()
            if s.type is plan.scenario_type and s.answer is plan.verdict
        )
        # About the planned company, as a real generation is (standing.withdrawn reads it).
        return base.model_copy(
            update={
                "id": scenario_id,
                "difficulty": plan.difficulty,
                "organization": ScenarioOrganization.of(plan.organization),
            }
        )


def _filling(
    store: FakeProgressionStore,
    clock: Clock,
    quota: Quota,
    generator: Generator,
    audio: FakeAudio | None = None,
) -> ProgressionService:
    ids = iter(f"9a0c0de0-0000-4000-8000-{n:012d}" for n in range(1, 10_000))
    return ProgressionService(
        store=store,
        generator=generator,
        quota=quota,  # type: ignore[arg-type]
        clock=clock,
        rng=Random(11),
        new_id=lambda: next(ids),
        sleep=lambda _: None,
        audio=audio or FakeAudio(),
        filler_daily_quota=FILLER_CAP,
    )


def _one_short(store: FakeProgressionStore) -> None:
    """A pool one legitimate item short of a full round for a new learner."""
    phishing = [s for s in SCENARIOS.values() if s.answer is Verdict.PHISHING][:5]
    legitimate = [s for s in SCENARIOS.values() if s.answer is Verdict.LEGITIMATE][:4]
    for scenario in [*phishing, *legitimate]:
        copy = scenario.model_copy(update={"difficulty": 1})
        store.add(ItemUse.PRACTICE, copy, pool_item(copy, demo_template(copy), ItemUse.PRACTICE))


def test_overlapping_fills_charge_once_and_add_one_item(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The second fill arrives while the first is paying the model: it sees the first's
    reservation, and waits (503) instead of paying for the same need."""
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    _one_short(store)
    second: list[BaseException] = []

    def overlap() -> None:
        try:
            service.add_pool_item(OTHER)
        except FillInProgressError as error:
            second.append(error)

    generator.during.append(overlap)
    assert service.add_pool_item(USER).items_needed == 0
    assert len(second) == 1
    assert quota.charged == [(USER, QuotaKind.POOL)]
    assert generator.calls == 1
    assert len(store.pool[ItemUse.PRACTICE]) == 10
    assert store.reserved[ItemUse.PRACTICE] == []


def test_a_fill_planned_from_a_stale_pool_plans_again_and_never_duplicates(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Both fills read the same pool. The first reserves, pays and publishes; the second's
    reservation is refused (the pool moved on), it plans again from the newer pool and
    finds nothing left to pay for."""
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    _one_short(store)
    store.before_reserve.append(lambda: service.add_pool_item(OTHER))
    with pytest.raises(PoolAlreadySufficientError):
        service.add_pool_item(USER)
    assert quota.charged == [(OTHER, QuotaKind.POOL)]
    templates = [e.item.template_id for e in store.pool[ItemUse.PRACTICE]]
    assert len(templates) == len(set(templates)) == 10


def test_a_refused_or_failed_fill_releases_its_reservation(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(limit=0), Generator()
    service = _filling(store, clock, quota, generator)
    with pytest.raises(QuotaExceededError):
        service.add_pool_item(USER)
    assert generator.calls == 0
    assert store.reserved[ItemUse.PRACTICE] == []

    def fail() -> None:
        raise RuntimeError

    quota.limit = 10
    generator.during.append(fail)
    with pytest.raises(RuntimeError):
        service.add_pool_item(USER)
    assert store.reserved[ItemUse.PRACTICE] == []
    assert quota.charged == [(USER, QuotaKind.POOL)]  # counted before the call, not refunded


def test_fills_count_against_the_pool_quota_never_the_model_quota(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    assert service.add_pool_item(USER).items_needed == 5
    assert quota.charged == [(USER, QuotaKind.POOL)]


def test_fills_that_keep_losing_the_reservation_are_busy_and_charge_nothing(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)

    def bump() -> None:
        store.revision[ItemUse.PRACTICE] += 1

    store.before_reserve.extend([bump] * MAX_RESERVE_RETRIES)
    with pytest.raises(ServiceBusyError):
        service.add_pool_item(USER)
    assert quota.charged == []
    assert generator.calls == 0


# The scheduled filler


def test_the_filler_publishes_every_template_and_voices_every_clip_then_idles(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Every template once, each pooled voice item's clip right after it (one paid call a
    run, all under the filler's own principal), then nothing is paid at all."""
    quota, generator, audio = Quota(limit=10_000), Generator(), FakeAudio()
    service = _filling(store, clock, quota, generator, audio)
    templates = {t for v in Verdict for c in ScenarioType for t in template_catalog(v, c)}
    voice = {t for v in Verdict for t in template_catalog(v, ScenarioType.VOICE)}
    outcomes = []
    while (result := service.stock_pool()).outcome is not StockOutcome.STOCKED:
        outcomes.append(result.outcome)
        assert len(outcomes) <= len(templates) + len(voice)
    assert outcomes.count(StockOutcome.FILLED) == len(templates) == generator.calls
    assert outcomes.count(StockOutcome.VOICED) == len(voice)
    assert quota.charged == [(POOL_FILLER, QuotaKind.POOL)] * len(outcomes)
    items = [e.item for e in store.pool[ItemUse.PRACTICE]]
    assert {i.template_id for i in items} == templates
    owner = pool_audio_owner(ItemUse.PRACTICE)
    assert {i.id for i in items if i.channel is ScenarioType.VOICE} == {
        key.removeprefix(f"{owner}/") for key in audio.objects
    }
    assert service.stock_pool() == StockResult(StockOutcome.STOCKED)  # idles, pays nothing
    assert len(quota.charged) == len(outcomes)


def test_the_filler_voices_a_learners_voice_item_under_its_own_budget(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """A voice item a learner's fill published has no clip yet; the next filler run
    renders it, counted to the filler, never to the learner's audio quota."""
    quota, generator, audio = Quota(), Generator(), FakeAudio()
    service = _filling(store, clock, quota, generator, audio)
    for scenario in (s for s in SCENARIOS.values() if s.type is ScenarioType.VOICE):
        store.add(
            ItemUse.PRACTICE,
            scenario,
            pool_item(scenario, demo_template(scenario), ItemUse.PRACTICE),
        )
    result = service.stock_pool()
    assert result.outcome is StockOutcome.VOICED
    assert quota.charged == [(POOL_FILLER, QuotaKind.POOL)]
    assert generator.calls == 0
    assert len(audio.objects) == 1


def test_a_learner_taking_over_an_expired_clip_claim_after_the_filler_saved_pays_nothing(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The filler claims a pooled clip at second 0. At second 28 a learner looks and finds
    no clip. The filler saves it and finishes. At second 30 the learner takes over the
    claim, which has just expired. The learner must find the clip, synthesize nothing and
    count nothing: one synthesis and one charge in all, the filler's."""
    quota, generator, audio = Quota(), Generator(), FakeAudio()
    service = _filling(store, clock, quota, generator, audio)
    voice = next(s for s in SCENARIOS.values() if s.type is ScenarioType.VOICE)
    item = pool_item(voice, demo_template(voice), ItemUse.PRACTICE)
    store.add(ItemUse.PRACTICE, voice, item)
    store.served[USER] = ({item.id}, {item.template_id})
    learner_missed, filler_done = threading.Event(), threading.Event()
    learner_errors: list[BaseException] = []
    syntheses: list[str] = []
    save, claim = audio.synthesize, store.claim_pool_audio

    def learner() -> None:
        try:
            service.pool_clip(USER, item.id)
        except BaseException as error:  # noqa: BLE001 - reported to the test thread
            learner_errors.append(error)

    learner_thread = threading.Thread(target=learner)

    def learner_claims_late(
        use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        if threading.current_thread() is learner_thread:
            learner_missed.set()  # its look found nothing
            assert filler_done.wait(10)
            clock.now = NOW + timedelta(seconds=30)
            now, expires_at = clock.now, clock.now + (expires_at - now)
        return claim(use, item_id, token, now, expires_at)

    def filler_synthesizes(owner: str, scenario_id: str, text: str) -> None:
        syntheses.append(scenario_id)
        if threading.current_thread() is not learner_thread:
            clock.now = NOW + timedelta(seconds=28)
            learner_thread.start()
            assert learner_missed.wait(10)
        save(owner, scenario_id, text)

    store.claim_pool_audio = learner_claims_late  # type: ignore[method-assign]
    audio.synthesize = filler_synthesizes  # type: ignore[method-assign]
    assert service.stock_pool().outcome is StockOutcome.VOICED
    filler_done.set()
    learner_thread.join(10)
    assert not learner_thread.is_alive()
    assert learner_errors == []
    assert syntheses == [item.id]
    assert quota.charged == [(POOL_FILLER, QuotaKind.POOL)]


def test_the_filler_stops_at_the_pool_quota_without_calling_the_model(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(limit=1), Generator()
    service = _filling(store, clock, quota, generator)
    assert service.stock_pool().outcome is StockOutcome.FILLED
    assert service.stock_pool().outcome is StockOutcome.QUOTA
    assert generator.calls == 1
    assert store.reserved[ItemUse.PRACTICE] == []


def test_a_parked_item_is_adopted_by_the_next_filler_run(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    store.busy_publishes = 1
    assert service.stock_pool().outcome is StockOutcome.FILLED
    assert store.pool[ItemUse.PRACTICE] == []
    parked = store.parked[ItemUse.PRACTICE][0].item
    result = service.stock_pool()
    assert result.adopted == 1
    assert parked in [e.item for e in store.pool[ItemUse.PRACTICE]]


def test_a_parked_item_keeps_its_template_and_counts_toward_readiness(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Until adopted, a parked item is in the pool as read: no fill plans its template
    again (so it is never paid for twice) and the learner's count of items needed drops."""
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    store.busy_publishes = 1
    assert service.add_pool_item(USER).items_needed == 5
    parked = store.parked[ItemUse.PRACTICE][0].item
    clock.now += timedelta(minutes=10)  # its reservation has long lapsed
    store.adopt_parked = lambda _use: 0  # type: ignore[method-assign,assignment] # index busy
    for _ in range(5):
        service.add_pool_item(USER)
    templates = [e.item.template_id for e in store.pool[ItemUse.PRACTICE]]
    assert parked.template_id not in templates
    assert len(set(templates)) == len(templates) == 5


def test_an_item_that_cannot_be_saved_says_it_was_counted(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Storage busy after the paid call: the 503 is the counted kind, the template is free
    again at once, and the filler ends its run as failed (counted, never retried)."""
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    store.unsaved_publishes = 1
    with pytest.raises(CountedNotSavedError):
        service.add_pool_item(USER)
    assert quota.charged == [(USER, QuotaKind.POOL)]
    assert store.reserved[ItemUse.PRACTICE] == []
    store.unsaved_publishes = 1
    assert service.stock_pool().outcome is StockOutcome.FAILED
    assert store.reserved[ItemUse.PRACTICE] == []


def test_the_seed_script_can_charge_its_own_cap(store: FakeProgressionStore, clock: Clock) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    charged: list[None] = []
    assert service.stock_pool(charge=lambda: charged.append(None)).outcome is StockOutcome.FILLED
    assert charged == [None]
    assert quota.charged == []


def test_the_filler_reports_a_busy_pool(store: FakeProgressionStore, clock: Clock) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)

    def bump() -> None:
        store.revision[ItemUse.PRACTICE] += 1

    store.before_reserve.extend([bump] * MAX_RESERVE_RETRIES)
    assert service.stock_pool().outcome is StockOutcome.BUSY
    assert quota.charged == []


# Pool audio reaches only what the learner was served.


def test_a_pool_scenario_is_reachable_only_once_served(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, "round-0001", "UTC")
    served = _ids(service)[0]
    assert service.served_pool_scenario(USER, served).id == served
    unserved = next(i for i in SCENARIOS if i not in _ids(service))
    with pytest.raises(ScenarioNotFoundError):
        service.served_pool_scenario(USER, unserved)
    with pytest.raises(ScenarioNotFoundError):
        service.served_pool_scenario(OTHER, served)


@pytest.mark.parametrize("error", [ModelOutputError(), ContentBlockedError()])
def test_a_failed_paid_call_ends_the_filler_run_without_a_retry(
    store: FakeProgressionStore, clock: Clock, error: Exception
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)

    def fail() -> None:
        raise error

    generator.during.append(fail)
    assert service.stock_pool().outcome is StockOutcome.FAILED
    assert quota.charged == [(POOL_FILLER, QuotaKind.POOL)]  # counted, never refunded
    assert store.reserved[ItemUse.PRACTICE] == []


def test_a_learner_fill_adopts_parked_items_first(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    store.busy_publishes = 1
    service.add_pool_item(USER)
    assert store.pool[ItemUse.PRACTICE] == []
    assert service.add_pool_item(USER).items_needed == 4
    assert len(store.pool[ItemUse.PRACTICE]) == 2


# Items seeded before their entry was retired, aliased or stopped fitting their company.


def test_withdrawn_items_are_never_newly_served_or_voiced_but_served_ones_still_open(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The pool holds items the library no longer stands behind: a retired entry's, an
    alias's, and the live entry that the learner met through its alias. Rounds never serve
    them to this learner, the filler pays for none of their clips, and an item the learner
    was served before it was withdrawn still opens (its clip included)."""
    voice = next(
        s
        for s in SCENARIOS.values()
        if s.type is ScenarioType.VOICE and s.answer is Verdict.LEGITIMATE
    )
    copies = {
        "retired": "tpl-voice-travel-booking-reminder",
        "alias": "tpl-voice-streaming-support-returned-call",
        "target": "tpl-voice-support-case-callback",
    }
    for suffix, template in copies.items():
        copy = voice.model_copy(
            update={
                "id": f"{voice.id}-{suffix}",
                "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID["microsoft"]),
            }
        )
        store.add(ItemUse.PRACTICE, copy, pool_item(copy, template, ItemUse.PRACTICE))
    quota, audio = Quota(), FakeAudio()
    service = _filling(store, clock, quota, Generator(), audio)
    _big_pool(store, 3)
    served_before = f"{voice.id}-retired"
    store.served[USER] = ({served_before}, {"tpl-voice-streaming-support-returned-call"})
    unvoiced = {i.id for i in service.unvoiced_items()}
    assert f"{voice.id}-target" in unvoiced
    assert not unvoiced & {f"{voice.id}-retired", f"{voice.id}-alias"}
    never = {f"{voice.id}-retired", f"{voice.id}-alias", f"{voice.id}-target"}
    for n in range(4):
        round_id = f"round-{n:04d}"
        service.start_round(USER, round_id, "UTC")
        assert not set(_ids(service)) & never
        _finish(service, store, clock, round_id)
    assert service.served_pool_scenario(USER, served_before).id == served_before
    assert service.pool_clip(USER, served_before).id == served_before


def _full_pool(store: FakeProgressionStore, audio: FakeAudio, *, rejected: str) -> None:
    """One item for every catalog template, about a company its entry admits, voiced;
    except `rejected`, whose item is about a company it does not admit (YouTube)."""
    n = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            base = next(s for s in SCENARIOS.values() if s.type is channel and s.answer is verdict)
            for t in template_catalog(verdict, channel):
                company = (
                    "youtube" if t == rejected else min(template_companies(verdict, channel)[t])
                )
                copy = base.model_copy(
                    update={
                        "id": f"full-{n:03d}",
                        "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
                    }
                )
                n += 1
                store.add(ItemUse.PRACTICE, copy, pool_item(copy, t, ItemUse.PRACTICE))
                if channel is ScenarioType.VOICE:
                    audio.synthesize(pool_audio_owner(ItemUse.PRACTICE), copy.id, "clip")


def test_two_fills_racing_to_replace_a_withdrawn_template_pay_once(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Every catalog template has a live item but one, whose only item is about a company
    its entry no longer admits (a genuine sign-in alert about YouTube). Two filler runs
    plan its replacement from the same pool read: the second reserves first and publishes
    generation 1 for an admitted company; the first's reservation fails, it plans again,
    finds nothing left and pays nothing."""
    template = "tpl-email-new-signin-alert"
    quota, generator, audio = Quota(limit=10_000), Generator(), FakeAudio()
    _full_pool(store, audio, rejected=template)
    service = _filling(store, clock, quota, generator, audio)
    rivals: list[StockResult] = []
    store.before_reserve.append(lambda: rivals.append(service.stock_pool()))
    first = service.stock_pool()
    assert [r.outcome for r in rivals] == [StockOutcome.FILLED]
    assert first.outcome is StockOutcome.STOCKED
    assert generator.calls == 1
    assert quota.charged == [(POOL_FILLER, QuotaKind.POOL)]
    items = [e.item for e in store.pool[ItemUse.PRACTICE] if e.item.template_id == template]
    assert [i.generation for i in items] == [0, 1]
    assert withdrawn(items[0])
    assert not withdrawn(items[1])
    assert items[1].organization != "youtube"
    assert service.stock_pool() == StockResult(StockOutcome.STOCKED)


def test_a_learner_who_met_a_withdrawn_item_is_never_served_its_replacement(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Meeting the YouTube item was meeting its template, so its replacement is not fresh
    for that learner, while another learner gets it."""
    template = "tpl-email-new-signin-alert"
    quota, generator, audio = Quota(limit=10_000), Generator(), FakeAudio()
    _full_pool(store, audio, rejected=template)
    service = _filling(store, clock, quota, generator, audio)
    old = next(e.item for e in store.pool[ItemUse.PRACTICE] if e.item.template_id == template)
    store.served[USER] = ({old.id}, {template})
    assert service.stock_pool().outcome is StockOutcome.FILLED
    replacement = store.pool[ItemUse.PRACTICE][-1].item
    assert replacement.template_id == template
    served: set[str] = set()
    for n in range(service.practice(USER).fresh_rounds_left):  # an upper bound
        round_id = f"round-{n:04d}"
        try:
            service.start_round(USER, round_id, "UTC")
        except OutOfPracticeError, PoolExhaustedError:
            break
        served |= set(_ids(service))
        _finish(service, store, clock, round_id)
    assert len(served) > 100
    assert replacement.id not in served


def test_a_pool_read_with_unverified_items_is_logged_for_the_alarm(
    store: FakeProgressionStore, clock: Clock, log_records: list[str]
) -> None:
    """Items not judged under the content rules in force (here one published before
    descriptors recorded their company or judgement) are never served, and every pool read
    that finds any logs the one record the stack's alarm counts, with the count only, until
    the revalidation judges them; no stored scenario is read for them."""
    voice = next(
        s
        for s in SCENARIOS.values()
        if s.type is ScenarioType.VOICE and s.answer is Verdict.LEGITIMATE
    )
    old = pool_item(voice, "tpl-voice-support-case-callback", ItemUse.PRACTICE)
    store.add(
        ItemUse.PRACTICE, voice, old.model_copy(update={"organization": None, "checked": None})
    )
    service = _service(store, clock)
    service.practice(USER)
    [record] = [r for r in log_records if r.startswith(f"{POOL_ITEMS_UNVERIFIED} ")]
    assert "'pool_items': 1" in record
    assert voice.id not in record
    store.revalidate_pool(ItemUse.PRACTICE)
    log_records.clear()
    service.practice(USER)
    assert not [r for r in log_records if r.startswith(POOL_ITEMS_UNVERIFIED)]


_DEV_TEMPLATES = [
    line
    for line in (Path(__file__).parent / "progression" / "stored_templates.txt").read_text().split()
    if line.startswith("tpl-")
]


def _dev_pool_not_servable(store: FakeProgressionStore, audio: FakeAudio) -> set[str]:
    """Dev's 158 stored templates, each with an item a new learner may not be served:
    every other one unverified (published before descriptors recorded their company or
    judgement), the rest withdrawn (refused when judged again, or about a company its entry
    no longer admits, or of a retired or alias entry). Voice items are half voiced, as on
    dev. Returns their ids."""
    by_template = {f"tpl-{p.id}": p for p in PRETEXTS}
    ids = set()
    for n, template in enumerate(_DEV_TEMPLATES):
        entry = by_template[template]
        assert entry.scenario_type is not None
        base = next(
            s
            for s in SCENARIOS.values()
            if s.type is entry.scenario_type and s.answer is entry.verdict
        )
        admitted = template_companies(entry.verdict, entry.scenario_type).get(template)
        company = min(admitted) if admitted else "microsoft"
        scenario = base.model_copy(
            update={
                "id": f"dev-{n:03d}",
                "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
            }
        )
        item = pool_item(scenario, template, ItemUse.PRACTICE)
        if n % 2:
            item = item.model_copy(update={"organization": None, "checked": None})
        elif admitted:
            item = item.model_copy(update={"rejected": "service_host"})
        assert withdrawn(item)
        store.add(ItemUse.PRACTICE, scenario, item)
        if entry.scenario_type is ScenarioType.VOICE and n % 4 == 0:
            audio.synthesize(pool_audio_owner(ItemUse.PRACTICE), scenario.id, "clip")
        ids.add(scenario.id)
    return ids


def test_on_a_dev_shaped_pool_no_unservable_item_reaches_a_learner_who_has_not_met_it(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The pool is mostly items the library does not stand behind (dev before its
    revalidation, or after it withdrew some), with just enough live ones for rounds. A
    learner who has not met them is never served one (the service composes from servable
    only), the practice counts are those of the live items alone, the filler pays for none
    of their clips, and only a learner who was served one can open it."""
    audio = FakeAudio()
    blocked = _dev_pool_not_servable(store, audio)
    alone = FakeProgressionStore()
    _big_pool(alone, 2)
    _big_pool(store, 2, generation=1)  # the dev items claim generation 0 of their templates
    live = {e.item.id for e in alone.pool[ItemUse.PRACTICE]}
    assert live <= {e.item.id for e in store.pool[ItemUse.PRACTICE]}
    service = _filling(store, clock, Quota(), Generator(), audio)
    reference = _filling(alone, clock, Quota(), Generator(), FakeAudio())
    counts = service.practice(USER)
    assert counts.status is PracticeStatus.READY
    assert counts.items_needed == reference.practice(USER).items_needed == 0
    # The bound counts the live items, and the catalog templates no live or unverified item
    # holds as practice still to come; an unservable item itself counts nowhere.
    held = {
        e.item.template_id
        for e in store.pool[ItemUse.PRACTICE]
        if e.item.id in live or (e.item.id in blocked and e.item.checked is None)
    }
    per_class = {
        v: len({e.item.template_id for e in alone.pool[ItemUse.PRACTICE] if e.item.answer is v})
        + sum(len(set(template_catalog(v, c)) - held) for c in ScenarioType)
        for v in Verdict
    }
    rules = DEFAULT_ROUND_RULES
    assert counts.fresh_rounds_left == min(
        *(n // rules.min_per_class for n in per_class.values()),
        sum(per_class.values()) // rules.size,
    )
    assert not {i.id for i in service.unvoiced_items()} & blocked
    for n in range(3):
        round_id = f"round-{n:04d}"
        service.start_round(USER, round_id, "UTC")
        served = set(_ids(service))
        assert served <= live, served & blocked
        _finish(service, store, clock, round_id)
    met = sorted(blocked)[0]
    store.served["met-before"] = ({met}, set())
    assert service.served_pool_scenario("met-before", met).id == met
    with pytest.raises(ScenarioNotFoundError):
        service.served_pool_scenario(USER, met)


# The publish review and the migration.


def _awaiting_review(store: FakeProgressionStore) -> None:
    """A pool whose items were published before the publish review: judged under the rules
    in force, never reviewed, so none is served (standing.ItemState.UNVERIFIED)."""
    for scenario in SCENARIOS.values():
        stored = scenario.model_copy(update={"review": None})
        store.add(
            ItemUse.PRACTICE, stored, pool_item(stored, demo_template(stored), ItemUse.PRACTICE)
        )


def test_a_pool_fill_is_reviewed_under_the_one_unit_it_counts(
    store: FakeProgressionStore, clock: Clock
) -> None:
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    _one_short(store)
    service.add_pool_item(USER)
    assert quota.charged == [(USER, QuotaKind.POOL)]
    [new] = [e for e in store.pool[ItemUse.PRACTICE] if e.item.id.startswith("9a0c0de0")]
    assert new.scenario.review is not None
    assert new.item.reviewed == REVIEW_RUBRIC
    assert item_state(new.item) is ItemState.LIVE


def test_a_fill_while_the_pool_awaits_its_revalidation_is_held(
    store: FakeProgressionStore, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A filler run while items await their review publishes its item unverified, so the
    servable pool changes only when the owner's revalidation releases it all at once. (The
    fake's demo text stands in for its template, so the stored rules are not run here.)"""
    monkeypatch.setattr(standing, "check_stored_scenario", lambda *_: None)
    _awaiting_review(store)
    service = _filling(store, clock, Quota(), Generator())
    assert mid_migration([e.item for e in store.pool[ItemUse.PRACTICE]])
    assert service.stock_pool().outcome is StockOutcome.FILLED
    [new] = [e.item for e in store.pool[ItemUse.PRACTICE] if e.item.id.startswith("9a0c0de0")]
    assert new.checked is None
    assert new.reviewed == REVIEW_RUBRIC
    assert item_state(new) is ItemState.UNVERIFIED
    store.revalidate_pool(ItemUse.PRACTICE)
    released = next(e.item for e in store.pool[ItemUse.PRACTICE] if e.item.id == new.id)
    assert item_state(released) is ItemState.LIVE


def test_a_learner_is_never_charged_for_a_fill_while_the_pool_awaits_its_revalidation(
    store: FakeProgressionStore, clock: Clock
) -> None:
    _awaiting_review(store)
    quota, generator = Quota(), Generator()
    service = _filling(store, clock, quota, generator)
    with pytest.raises(OutOfPracticeError):
        service.add_pool_item(USER)
    assert quota.charged == []
    assert generator.calls == 0


def test_the_owners_review_of_a_stored_item_is_one_paid_call_and_changes_no_descriptor(
    store: FakeProgressionStore, clock: Clock
) -> None:
    _awaiting_review(store)
    generator = Generator()
    service = _filling(store, clock, Quota(), generator)
    before = [e.item for e in store.pool[ItemUse.PRACTICE]]
    paid: list[str] = []
    review = service.review_pool_item("demo-email-05", lambda: paid.append("call"))
    assert paid == ["call"]
    assert generator.reviews == 1
    assert review.rejected is None
    assert [e.item for e in store.pool[ItemUse.PRACTICE]] == before
    entry = store.get_pool_entry(ItemUse.PRACTICE, "demo-email-05")
    assert entry is not None
    assert entry.scenario.review == review
    with pytest.raises(PoolItemMissingError):
        service.review_pool_item("no-such-item", lambda: paid.append("call"))
    assert paid == ["call"]


def test_a_replacement_is_planned_for_its_template_and_held_under_the_next_generation(
    store: FakeProgressionStore, clock: Clock
) -> None:
    _awaiting_review(store)
    service = _filling(store, clock, Quota(), Generator())
    template = demo_template(SCENARIOS["demo-email-05"])
    item = service.replace_template(template, lambda: None)
    assert item.template_id == template
    assert item.generation == 1
    assert item.checked is None
    assert item_state(item) is ItemState.UNVERIFIED
    with pytest.raises(OutOfPracticeError):
        service.replace_template("tpl-no-such-entry", lambda: None)
