"""Modules, fix-its, corrections and the logs through ProgressionService: exactly once
under retries, double submits and two devices (corrections and reviews up to the logging
bound, learner.LOGGED_WRONG_ATTEMPTS), and the logs agree with the state."""

from collections import Counter
from datetime import timedelta
from random import Random

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    OutOfPracticeError,
    PoolExhaustedError,
    pool_item,
    template_catalog,
)
from phishai.domain.progression.records import AnswerEntry, AnswerPhase, ModuleEventKind
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    new_to_learner,
    template_companies,
    template_id,
    withdrawn,
)
from phishai.domain.progression.views import PracticeStatus
from phishai.ports import PoolEntry
from phishai.progression_service import (
    MAX_WRITE_RETRIES,
    OpenRoundBelief,
    OpenRoundMismatchError,
    ProgressionService,
)
from tests.pool_templates import library_templates
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_service import NOW, USER, Clock
from tests.unit.test_progression_service import SCENARIOS as DEMO
from tests.unit.test_progression_service import _service as _demo_service

ROUND = "round-0001"
COPIES = 8
# The demo pool copied, each copy its own template: room for many rounds.
SCENARIOS = {
    f"{s.id}-{n}": s.model_copy(update={"id": f"{s.id}-{n}"})
    for s in load_demo_pool()
    for n in range(COPIES)
}


def _live_items() -> dict[str, PoolItem]:
    """Each copy's descriptor, as a fill writes it: a library template of its own, of its
    class and channel, about a company the template admits (standing.item_state), so every
    copy is servable."""
    left = {(v, c): iter(library_templates(v, c)) for v in Verdict for c in ScenarioType}
    items = {}
    for item_id, scenario in SCENARIOS.items():
        template = next(left[scenario.answer, scenario.type])
        company = min(template_companies(scenario.answer, scenario.type)[template])
        items[item_id] = pool_item(scenario, template, ItemUse.PRACTICE).model_copy(
            update={"organization": company}
        )
    return items


LIVE = _live_items()


def _service(store: FakeProgressionStore, clock: Clock) -> ProgressionService:
    service = _demo_service(store, clock)
    store.pool[ItemUse.PRACTICE] = []
    store.templates.clear()  # the demo pool's claims go with it
    for item_id, scenario in SCENARIOS.items():
        store.add(ItemUse.PRACTICE, scenario, LIVE[item_id])
    return service


def _wrong(item_id: str) -> Verdict:
    truth = SCENARIOS[item_id].answer
    return Verdict.LEGITIMATE if truth is Verdict.PHISHING else Verdict.PHISHING


def _ids(service: object) -> list[str]:
    return [i.scenario.id for i in service.current_round(USER).items]  # type: ignore[attr-defined]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> FakeProgressionStore:
    return FakeProgressionStore()


def _log_matches_state(store: FakeProgressionStore) -> None:
    """The answer log alone reproduces every module record, and the logs are as long as
    the state says."""
    state = store.get_learner(USER)
    answers = store.get_answer_log(USER, 0, state.answer_log_count)
    assert len(answers) == state.answer_log_count == len(store.answer_logs[USER])
    assert len(store.event_logs[USER]) == state.module_event_count
    # Opened minus closed is the open set: every fix-it decision is in the event log.
    events = store.event_logs[USER]
    opened = [e.fix_it_id for e in events if e.kind is ModuleEventKind.FIX_IT_OPENED]
    closed = {e.fix_it_id for e in events if e.kind is ModuleEventKind.FIX_IT_CLEARED}
    assert {f for f in opened if f not in closed} == {f.id for f in state.fix_its}
    for module in ScenarioType:
        counted = [a for a in answers if a.counted and a.module is module]
        for kind, window in (
            (Verdict.PHISHING, state.module(module).phishing),
            (Verdict.LEGITIMATE, state.module(module).genuine),
        ):
            recent = [a for a in counted if a.kind is kind][-md.RECORD_SIZE :]
            assert [(a.item_id, a.correct) for a in recent] == [
                (r.item_id, r.correct) for r in window
            ]
    # The history too: every new first answer that counted, and each resolved check of new
    # items' first answer (the item served first, as wrong, when none was given).
    history: Counter[tuple[ScenarioType, Verdict, bool]] = Counter()
    for a in answers:
        if a.counted and a.new:
            history[a.module, a.kind, a.correct] += 1
    checks: dict[str, list[AnswerEntry]] = {}
    for a in answers:
        if a.fix_it_id is not None and a.round_id is not None:
            checks.setdefault(a.round_id, []).append(a)
    for entries in checks.values():
        given = [e for e in entries if e.phase is AnswerPhase.FIRST]
        left = [e for e in entries if e.phase is AnswerPhase.UNANSWERED]
        if not all(e.new for e in entries) or len(given) + len(left) < 2:
            continue  # a returning pair, or a check still open
        first = (given or left)[0]
        history[first.module, first.kind, first.correct] += 1
    for module in ScenarioType:
        record = state.module(module)
        for kind, kept in (
            (Verdict.PHISHING, record.phishing_history),
            (Verdict.LEGITIMATE, record.genuine_history),
        ):
            right, wrong = history[module, kind, True], history[module, kind, False]
            assert (kept.answered, kept.correct) == (right + wrong, right), (module, kind)


def test_a_double_submitted_correction_is_recorded_once(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC", corrections=True)
    ids = _ids(service)
    service.answer(USER, ROUND, ids[0], _wrong(ids[0]))
    for item_id in ids[1:]:
        service.answer(USER, ROUND, item_id, SCENARIOS[item_id].answer)
    truth = SCENARIOS[ids[0]].answer
    # Device B's identical attempt lands between device A's read and write.
    store.before_save.append(lambda: service.correct(USER, ROUND, ids[0], truth, 1))
    result = service.correct(USER, ROUND, ids[0], truth, 1)
    assert result.correct
    corrections = [a for a in store.answer_logs[USER] if a.phase is AnswerPhase.CORRECTION]
    assert len(corrections) == 1
    open_ = store.get_learner(USER).open_round
    assert open_ is not None
    assert store.get_learner(USER).total_xp == sum(a.xp for a in open_.answers.values())
    _log_matches_state(store)


def test_a_completion_refused_for_corrections_writes_nothing(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC", corrections=True)
    ids = _ids(service)
    service.answer(USER, ROUND, ids[0], _wrong(ids[0]))
    for item_id in ids[1:]:
        service.answer(USER, ROUND, item_id, SCENARIOS[item_id].answer)
    writes = len(store.writes)
    with pytest.raises(ln.CorrectionsPendingError):
        service.complete(USER, ROUND, corrections=True)
    assert len(store.writes) == writes
    service.correct(USER, ROUND, ids[0], SCENARIOS[ids[0]].answer, 1)
    summary = service.complete(USER, ROUND, corrections=True)
    assert summary.status.value == "counts"
    assert service.complete(USER, ROUND) == summary  # a retry returns what was recorded
    _log_matches_state(store)


def test_two_devices_answering_and_acknowledging_both_count_once(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC")
    ids = _ids(service)
    service.answer(USER, ROUND, ids[0], _wrong(ids[0]))
    store.before_save.append(lambda: service.acknowledge_fix_it(USER, ids[0]))
    service.answer(USER, ROUND, ids[1], _wrong(ids[1]))
    state = store.get_learner(USER)
    assert {f.id for f in state.fix_its} == {ids[0], ids[1]}
    assert next(f for f in state.fix_its if f.id == ids[0]).seen
    seen = [e for e in store.event_logs[USER] if e.kind is ModuleEventKind.FIX_IT_SEEN]
    assert len(seen) == 1
    again = service.acknowledge_fix_it(USER, ids[0])
    assert again.seen_at == next(f for f in state.fix_its if f.id == ids[0]).seen_at
    assert len([e for e in store.event_logs[USER] if e.kind is ModuleEventKind.FIX_IT_SEEN]) == 1
    _log_matches_state(store)


def test_contention_that_outlasts_the_retries_logs_nothing(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC")
    item_id = _ids(service)[0]
    logged = len(store.answer_logs[USER])
    store.conflicts = MAX_WRITE_RETRIES
    with pytest.raises(ServiceBusyError):
        service.answer(USER, ROUND, item_id, _wrong(item_id))
    assert len(store.answer_logs[USER]) == logged
    assert store.get_learner(USER).fix_its == ()


def _round_with_misses(service: ProgressionService, user: str, wrong: int) -> list[str]:
    """A round whose first `wrong` items are missed, completed, every fix-it acknowledged."""
    service.start_round(user, ROUND, "UTC")
    ids = [i.scenario.id for i in service.current_round(user).items]
    for n, item_id in enumerate(ids):
        verdict = _wrong(item_id) if n < wrong else SCENARIOS[item_id].answer
        service.answer(user, ROUND, item_id, verdict)
    service.complete(user, ROUND)
    for item_id in ids[:wrong]:
        service.acknowledge_fix_it(user, item_id)
    return ids


def test_a_fix_it_closes_through_its_check_and_rounds_never_serve_its_items(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    ids = _round_with_misses(service, USER, 1)
    missed = SCENARIOS[ids[0]]
    # Later the same day: no check yet, and a round never serves the items held for it.
    clock.now += timedelta(hours=1)
    with pytest.raises(ln.FixItCheckNotReadyError):
        service.start_round(USER, "check-0001", "UTC", fix_it_check=True)
    state = store.get_learner(USER)
    seen = store.get_served(USER, state.served_count)
    held = fx.holds(
        state.fix_its,
        new_to_learner(store.get_pool(ItemUse.PRACTICE).items, seen.ids, seen.templates),
        preferred_tiers(state.skill),
    )
    assert set(held) == {ids[0]}
    service.start_round(USER, "round-0002", "UTC")
    assert not {i.scenario.id for i in service.current_round(USER).items} & {
        i.id for i in fx.held_items(held)
    }
    service.complete(USER, "round-0002")
    # The next day its check serves two new items of its module, one of each kind.
    clock.now = NOW + timedelta(days=1)
    assert service.progression(USER).fix_its.ready == 1
    started = service.start_round(USER, "check-0001", "UTC", fix_it_check=True).view.round
    assert started.kind is ln.RoundKind.FIX_IT_CHECK
    pair = [i.scenario.id for i in started.items]
    assert {SCENARIOS[i].type for i in pair} == {missed.type}
    assert {SCENARIOS[i].answer for i in pair} == set(Verdict)
    for item_id in pair:
        result = service.answer(USER, "check-0001", item_id, SCENARIOS[item_id].answer)
    assert result.module is not None
    assert result.module.fix_it_cleared
    assert all(f.id != ids[0] for f in store.get_learner(USER).fix_its)
    assert service.complete(USER, "check-0001").status.value == "too_small"
    _log_matches_state(store)


def _play_out(service: ProgressionService, clock: Clock, *, miss_first: bool) -> str | None:
    """Rounds until no round can be made, every answer right but (when `miss_first`) the
    first; nothing acknowledged. Returns the item missed."""
    missed = None
    for n in range(60):
        round_id = f"round-{n:04d}"
        try:
            service.start_round(USER, round_id, "UTC")
        except OutOfPracticeError, PoolExhaustedError:
            return missed
        for item_id in _ids(service):
            verdict = SCENARIOS[item_id].answer
            if miss_first and missed is None:
                missed, verdict = item_id, _wrong(item_id)
            service.answer(USER, round_id, item_id, verdict)
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
    raise AssertionError("the pool never ran out")


def test_a_fix_it_seen_late_still_has_its_check_when_the_pool_has_run_out(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Review S1, through the service with the test pool: one wrong answer in the first
    round, every other answer right, and the explanation acknowledged only once no round
    can be made. Its pair was held from the moment it opened, seen or not, so the check
    starts and clears and the module can reach 100. When a button is pressed changes
    nothing: the learner who acknowledged at once has the same check."""
    service = _service(store, clock)
    missed = _play_out(service, clock, miss_first=True)
    assert missed is not None
    assert service.practice(USER).status is not PracticeStatus.READY
    [fix_it] = service.fix_its(USER).items
    assert fix_it.state is fx.FixItState.SEE_WHY
    service.acknowledge_fix_it(USER, missed)
    clock.now = NOW + timedelta(days=1)
    assert service.fix_its(USER).items[0].state is fx.FixItState.READY
    assert service.practice(USER).fix_it_checks_ready == 1
    check = service.start_round(USER, "check-0001", "UTC", fix_it_check=True).view.round
    for item in check.items:
        truth = SCENARIOS[item.scenario.id].answer
        result = service.answer(USER, "check-0001", item.scenario.id, truth)
    assert result.module is not None
    assert result.module.fix_it_cleared
    module = next(m for m in service.progression(USER).modules if m.module is fix_it.module)
    assert md.CapReason.OPEN_FIX_ITS not in module.cap_reasons
    _log_matches_state(store)


def test_a_check_ready_on_the_progress_page_starts_whatever_zone_the_start_sends(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Review nit: a fix-it opened at 20:00 UTC is ready at 09:00 UTC the next day, and
    a start that also changes the zone to Kiritimati (where 09:00 UTC is still the
    mistake's local date) used to be refused while getProgression said ready. Readiness
    is one instant fixed when the fix-it opened, so the two always agree."""
    service = _service(store, clock)
    clock.now = NOW - timedelta(days=2)
    service.start_round(USER, "round-early", "UTC")  # the zone was set long before
    service.complete(USER, "round-early")
    clock.now = NOW.replace(hour=20)
    ids = _round_with_misses(service, USER, 1)
    clock.now = NOW.replace(hour=9) + timedelta(days=1)
    assert service.progression(USER).fix_its.ready == 1
    started = service.start_round(
        USER, "check-0001", "Pacific/Kiritimati", fix_it_check=True, fix_it_id=ids[0]
    )
    assert started.view.round.kind is ln.RoundKind.FIX_IT_CHECK
    assert started.view.round.time_zone == "Pacific/Kiritimati"


def _blind_checks(
    service: ProgressionService,
    clock: Clock,
    strategy: str,
    learners: int,
) -> tuple[int, int]:
    """Fix-it checks answered from what the API shows alone, never reading a scenario:
    the fix-it's module, kind and state (getFixIts), each item's channel, and the answer of
    an item once it is graded. Returns (checks, cleared)."""
    checks = cleared = 0
    for n in range(learners):
        user = f"blind-{n:04d}"
        clock.now = NOW
        _round_with_misses(service, user, 8)
        clock.now = NOW + timedelta(days=1)
        for k in range(8):
            ready = [f for f in service.fix_its(user).items if f.state is fx.FixItState.READY]
            if not ready:
                break
            kind = ready[0].kind
            opposite = next(v for v in Verdict if v is not kind)
            check_id = f"check-{k:04d}"
            items = service.start_round(
                user, check_id, "UTC", fix_it_check=True, fix_it_id=ready[0].id
            ).view.round.items
            first, second = (i.scenario.id for i in items)
            graded = service.answer(user, check_id, first, kind)
            if strategy == "kind":  # the fix-it's kind for both, as one similar item invited
                verdicts = kind
            elif strategy == "opposite":  # one of each, guessing the order
                verdicts = opposite
            else:  # adaptive: the other of what the first item turned out to be
                verdicts = next(v for v in Verdict if v is not graded.answer)
            result = service.answer(user, check_id, second, verdicts)
            checks += 1
            cleared += bool(result.module and result.module.fix_it_cleared)
            service.complete(user, check_id)
            clock.now += timedelta(minutes=1)
    return checks, cleared


@pytest.mark.parametrize("strategy", ["kind", "opposite", "adaptive"])
def test_property_a_blind_learner_clears_no_more_checks_than_a_two_item_pair_allows(
    store: FakeProgressionStore, clock: Clock, strategy: str
) -> None:
    """Item 1 of the review: what the API exposes (a fix-it's module and kind, that it is
    ready, the items' channels, an item's answer once graded) must not answer a check. A
    check is one similar item and one of the other kind in random order, so the best play
    without reading the scenarios, one of each, clears a check exactly when its guess of
    the order is right: at most half, in expectation. Answering both with the fix-it's
    kind, which answered the old single similar item every time, clears none. The bound is
    checked with four standard deviations of room over the checks played."""
    service = _service(store, clock)
    checks, cleared = _blind_checks(service, clock, strategy, learners=12)
    assert checks >= 60
    rate = cleared / checks
    if strategy == "kind":
        assert cleared == 0
    else:
        assert rate <= 0.5 + 4 * (0.25 / checks) ** 0.5, (cleared, checks)


def _library_service(
    store: FakeProgressionStore, clock: Clock
) -> tuple[ProgressionService, dict[str, PoolItem]]:
    """The pool #19 leaves: one live item per catalog template; for three templates a
    withdrawn first generation beside its live replacement; and an alias entry's item,
    withdrawn by the library. Returns the service and every item by id."""
    service = _demo_service(store, clock)
    store.pool[ItemUse.PRACTICE] = []
    store.templates.clear()  # the demo pool's claims go with it
    demo = {(s.answer, s.type): s for s in DEMO.values()}
    items: dict[str, PoolItem] = {}

    def publish(item: PoolItem) -> None:
        scenario = demo[item.answer, item.channel].model_copy(update={"id": item.id})
        store.add(ItemUse.PRACTICE, scenario, item)
        items[item.id] = item

    replaced = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            companies = template_companies(verdict, channel)
            for n, template in enumerate(library_templates(verdict, channel)):
                live = pool_item(
                    demo[verdict, channel], template, ItemUse.PRACTICE, generation=0
                ).model_copy(
                    update={"id": f"lib-{template}", "organization": min(companies[template])}
                )
                if verdict is Verdict.LEGITIMATE and channel is ScenarioType.WEB and n < 3:
                    publish(live.model_copy(update={"id": f"old-{template}", "rejected": "x"}))
                    live = live.model_copy(update={"generation": 1})
                    replaced += 1
                publish(live)
    alias = next(p for p in PRETEXTS if p.alias_of is not None)
    assert alias.scenario_type is not None
    publish(
        pool_item(
            demo[alias.verdict, alias.scenario_type], template_id(alias), ItemUse.PRACTICE
        ).model_copy(update={"id": "alias-item"})
    )
    assert replaced == 3
    return service, items


def test_out_of_practice_a_ready_fix_it_still_has_its_check_and_nothing_unservable_is_served(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Review S2 and S9 on the library #19 left. A learner who plays every round there is
    still has a check for their fix-it: the composer held its pair back, the practice
    status says out of practice beside one check ready, and the check starts. No round or
    check ever serves a withdrawn item, a replaced first generation or an alias, and a
    fix-it whose item was withdrawn after the mistake is proved by the same rule."""
    service, items = _library_service(store, clock)
    unservable = {i for i, item in items.items() if withdrawn(item)}
    assert {"alias-item"} < unservable
    served: set[str] = set()
    missed: str | None = None
    for n in range(60):
        round_id = f"round-{n:04d}"
        try:
            service.start_round(USER, round_id, "UTC")
        except OutOfPracticeError, PoolExhaustedError:
            break
        ids = _ids(service)
        served |= set(ids)
        for item_id in ids:
            verdict = items[item_id].answer
            if missed is None:
                missed = item_id
                verdict = next(v for v in Verdict if v is not verdict)
            service.answer(USER, round_id, item_id, verdict)
        service.complete(USER, round_id)
        if n == 0:
            assert missed is not None
            service.acknowledge_fix_it(USER, missed)
            # Withdrawn after the mistake (its stored scenario failed when judged again).
            pool = store.pool[ItemUse.PRACTICE]
            k = next(k for k, e in enumerate(pool) if e.item.id == missed)
            pool[k] = PoolEntry(
                scenario=pool[k].scenario,
                item=pool[k].item.model_copy(update={"rejected": "x"}),
            )
        clock.now += timedelta(minutes=35)
    assert missed is not None
    assert len(served) > 150
    assert not served & unservable
    clock.now = NOW + timedelta(days=1)
    practice = service.practice(USER)
    assert practice.status is PracticeStatus.OUT_OF_PRACTICE
    assert practice.fix_it_checks_ready == 1
    [fix_it] = service.fix_its(USER).items
    assert fix_it.state is fx.FixItState.READY
    check = service.start_round(USER, "check-0001", "UTC", fix_it_check=True).view.round
    pair = [i.scenario.id for i in check.items]
    assert not set(pair) & (served | unservable)
    assert {items[i].channel for i in pair} == {items[missed].channel}
    assert {items[i].answer for i in pair} == set(Verdict)
    for item_id in pair:
        result = service.answer(USER, "check-0001", item_id, items[item_id].answer)
    assert result.module is not None
    assert result.module.fix_it_cleared
    service.complete(USER, "check-0001")
    assert service.practice(USER).fix_it_checks_ready == 0
    _log_matches_state(store)


def test_a_learner_who_walks_away_is_settled_at_the_expiry_on_every_read(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Codex's case through the service: the progress page and the records show the round
    as settlement leaves it, a week later and before anything is written, and the first
    write stores exactly that, dated at the expiry."""
    service = _service(store, clock)
    started = service.start_round(USER, ROUND, "UTC").view.round
    ids = [i.scenario.id for i in started.items]
    service.answer(USER, ROUND, ids[0], SCENARIOS[ids[0]].answer)
    clock.now = NOW + timedelta(days=7)
    writes = len(store.writes)
    page = service.progression(USER)
    records = service.records(USER)
    assert len(store.writes) == writes  # reads settle in memory only
    assert page.open_round is None
    assert page.fix_its.open == len(ids) - 1
    unanswered = [a for a in records.answers if a.phase is AnswerPhase.UNANSWERED]
    assert len(unanswered) == len(ids) - 1
    assert {a.at for a in unanswered} == {started.expires_at}
    service.acknowledge_fix_it(USER, ids[1])  # the first write stores the settlement
    stored = service.records(USER)
    assert stored.answers == records.answers  # the same entries, at the same places
    assert [e.seq for e in stored.module_events][: len(records.module_events)] == [
        e.seq for e in records.module_events
    ]
    assert store.get_closed_round(USER, ROUND) is not None
    assert {f.opened_at for f in store.get_learner(USER).fix_its} == {started.expires_at}
    _log_matches_state(store)


def test_a_state_from_before_modules_is_migrated_on_read_and_stored_on_the_next_write(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC")
    ids = _ids(service)
    service.answer(USER, ROUND, ids[0], _wrong(ids[0]))
    # As 1.6.0 stored it: a pending review, no fix-its, never migrated.
    stored = store.learners[USER]
    store.learners[USER] = stored.model_copy(
        update={"fix_its": (), "modules": {}, "modules_migrated": False}
    )
    view = service.fix_its(USER)
    assert [f.id for f in view.items] == [ids[0]]
    assert view.items[0].cause.value == "review"
    assert view.items[0].state.value == "waiting"  # its first step is done
    assert not store.learners[USER].modules_migrated  # a read writes nothing
    service.answer(USER, ROUND, ids[1], SCENARIOS[ids[1]].answer)
    migrated = store.learners[USER]
    assert migrated.modules_migrated
    assert [f.id for f in migrated.fix_its] == [ids[0]]
    opened = [e for e in store.event_logs[USER] if e.kind is ModuleEventKind.FIX_IT_OPENED]
    assert [e.fix_it_id for e in opened] == [ids[0], ids[0]]  # 1.7.0's answer, then migration
    service.answer(USER, ROUND, ids[2], SCENARIOS[ids[2]].answer)
    assert store.learners[USER].fix_its == migrated.fix_its  # not migrated twice


def test_property_logs_agree_with_the_state_under_random_retries_and_devices(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service = _service(store, clock)
    rng = Random(20261125)
    rounds = 0
    for _ in range(160):
        clock.now += timedelta(minutes=rng.choice([1, 3, 40, 60 * 20]))
        state = store.get_learner(USER)
        event = rng.random()
        try:
            if state.open_round is None or event < 0.12:
                rounds += 1
                service.start_round(
                    USER,
                    f"round-{rounds:04d}",
                    "UTC",
                    corrections=rng.random() < 0.5,
                    fix_it_check=rng.random() < 0.3,
                )
            elif event < 0.7:
                target = rng.choice(_ids(service))
                verdict = rng.choice(list(Verdict))
                round_id = state.open_round.round.id
                if rng.random() < 0.3:  # a second device answers too

                    def other_device(
                        r: str = round_id, t: str = target, v: Verdict = verdict
                    ) -> None:
                        service.answer(USER, r, t, v)

                    store.before_save.append(other_device)
                service.answer(USER, round_id, target, verdict)
            elif event < 0.85:
                open_ = state.open_round
                pending = [i for i, c in (open_.corrections or {}).items() if not c.corrected_at]
                if pending:
                    target = rng.choice(pending)
                    attempt = open_.corrections[target].attempts + rng.choice([0, 1, 1])  # type: ignore[index]
                    service.correct(
                        USER, open_.round.id, target, rng.choice(list(Verdict)), max(1, attempt)
                    )
            elif event < 0.93 and state.fix_its:
                service.acknowledge_fix_it(USER, rng.choice(state.fix_its).id)
            else:
                service.complete(USER, state.open_round.round.id, corrections=rng.random() < 0.5)
        except (
            ln.RoundExpiredError,
            ln.RoundClosedError,
            ln.CorrectionNotOpenError,
            ln.CorrectionsPendingError,
            ln.RoundNotOpenError,
            ln.FixItCheckNotReadyError,
        ):
            pass
        except Exception as error:  # out of practice once the demo pool is used up
            if type(error).__name__ not in {"OutOfPracticeError", "PoolExhaustedError"}:
                raise
        _log_matches_state(store)
    state = store.get_learner(USER)
    assert state.answer_log_count > 30
    opened = {
        e.fix_it_id for e in store.event_logs[USER] if e.kind is ModuleEventKind.FIX_IT_OPENED
    }
    assert {f.id for f in state.fix_its} <= opened


def test_the_state_stays_small_with_a_fix_it_for_every_template() -> None:
    """Fix-its are never dropped, so the library bounds them: one per template met. The
    stored state with every template's fix-it open stays far inside DynamoDB's 400 KB."""
    state = ln.LearnerState()
    fix_its = []
    for verdict in Verdict:
        for channel in ScenarioType:
            for n, template in enumerate(template_catalog(verdict, channel)):
                scenario = next(iter(SCENARIOS.values()))
                descriptor = pool_item(scenario, template, ItemUse.PRACTICE).model_copy(
                    update={
                        "id": f"{template}-item-{n:04d}-0000-0000",
                        "answer": verdict,
                        "channel": channel,
                    }
                )
                fix_its.append(
                    fx.open_fix_it(
                        descriptor,
                        cause=fx.FixItCause.WRONG,
                        at=NOW,
                        zone=state.zone,
                        round_id="0d5e1a2b-0000-4000-8000-000000000001",
                        verdict=verdict,
                    )
                )
    full = state.model_copy(update={"fix_its": tuple(fix_its)})
    size = len(full.model_dump_json().encode())
    assert len(fix_its) >= 150
    assert size < 150_000, size


def test_a_refused_start_explains_itself_by_the_state_the_composer_saw(
    clock: Clock,
) -> None:
    """A start first closes the open round, whose unanswered items open fix-its that hold
    their pairs. When the round then cannot be made, the 409's practice view is the one
    the composer saw, not the stored state with the round still open (which said `ready`,
    0 items needed, while the start was refused, so a client would retry for ever)."""
    store = FakeProgressionStore()
    service = _demo_service(store, clock)  # 30 templates (the demo and a copy of each)
    service.start_round(USER, ROUND, "UTC")  # left with every item unanswered
    assert service.practice(USER).status is PracticeStatus.READY  # as stored
    clock.now += timedelta(minutes=1)
    with pytest.raises(PoolExhaustedError) as refused:
        service.start_round(USER, "round-0002", "UTC")
    explained = refused.value.practice
    assert explained is not None
    assert explained.status is not PracticeStatus.READY
    assert explained.items_needed > 0
    assert store.get_learner(USER).open_round is not None  # nothing was written


def test_a_start_that_believes_no_round_is_open_never_abandons_one_another_device_opened(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Item E: a start with a new id closes whatever round is open, and an abandoned round
    costs score, so a client states what it believes is open (`if_open_round`). Device B
    opens a round between device A's read and A's write; A believed none was open, so A's
    write fails on the version, A's retry reads B's round, and A is refused with B's
    round to resume instead of abandoning it. The condition is the start's own write."""
    service = _service(store, clock)
    store.before_save.append(lambda: service.start_round(USER, "round-from-b", "UTC"))
    with pytest.raises(OpenRoundMismatchError) as refused:
        service.start_round(USER, "round-from-a", "UTC", if_open_round=OpenRoundBelief(None))
    assert refused.value.open_round is not None
    assert refused.value.open_round.id == "round-from-b"
    state = store.get_learner(USER)
    assert state.open_round is not None
    assert state.open_round.round.id == "round-from-b"
    assert store.get_closed_round(USER, "round-from-b") is None  # not abandoned
    # Believing B's round is open, A may replace it on purpose; the retry is replay-safe.
    started = service.start_round(
        USER, "round-from-a", "UTC", if_open_round=OpenRoundBelief("round-from-b")
    )
    assert started.created
    assert started.view.closed_round is not None
    assert started.view.closed_round.round_id == "round-from-b"
    again = service.start_round(
        USER, "round-from-a", "UTC", if_open_round=OpenRoundBelief("round-from-b")
    )
    assert not again.created  # the same request again: the round it started, not a 409
    # A belief in a round that is not open, or in none while one is, changes nothing.
    with pytest.raises(OpenRoundMismatchError):
        service.start_round(USER, "round-from-c", "UTC", if_open_round=OpenRoundBelief(None))
    with pytest.raises(OpenRoundMismatchError):
        service.start_round(
            USER, "round-from-c", "UTC", if_open_round=OpenRoundBelief("round-from-b")
        )
    assert store.get_learner(USER).open_round.round.id == "round-from-a"  # type: ignore[union-attr]
    # Without a belief (every client before 1.7.0), a start replaces the open round as before.
    replaced = service.start_round(USER, "round-from-c", "UTC")
    assert replaced.view.closed_round is not None
    assert replaced.view.closed_round.round_id == "round-from-a"


def test_an_expired_round_is_not_open_for_the_start_s_belief(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """A round past its expiry is settled before the start reads the state, so a client
    that believes none is open starts at once, and one that names it is told it is gone."""
    service = _service(store, clock)
    service.start_round(USER, ROUND, "UTC")
    clock.now += timedelta(hours=1)
    with pytest.raises(OpenRoundMismatchError) as refused:
        service.start_round(USER, "round-0002", "UTC", if_open_round=OpenRoundBelief(ROUND))
    assert refused.value.open_round is None
    started = service.start_round(USER, "round-0002", "UTC", if_open_round=OpenRoundBelief(None))
    assert started.created
