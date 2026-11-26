"""Spaced revisits through ProgressionService: a learner who has used up the library is
told when practice comes back, then served revisits that count, labelled only once
graded, in the answer log and the records export with the days since they last met the
premise."""

from datetime import timedelta

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import OutOfPracticeError, PoolExhaustedError
from phishai.domain.progression.records import AnswerPhase
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    revisit_due_at,
    template_companies,
    withdrawn,
)
from phishai.domain.progression.views import AnswerRecordView, PracticeStatus
from phishai.progression_service import ProgressionService
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_modules_service import _library_service, _log_matches_state
from tests.unit.test_progression_service import NOW, USER, Clock
from tests.unit.test_progression_service import SCENARIOS as DEMO


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> FakeProgressionStore:
    return FakeProgressionStore()


def _with_variants(
    store: FakeProgressionStore, clock: Clock
) -> tuple[ProgressionService, dict[str, PoolItem]]:
    """Every catalog template live, and a second item of each about another company its
    entry admits (where it admits two), as the filler stocks revisits."""
    service, items = _library_service(store, clock)
    demo = {(s.answer, s.type): s for s in DEMO.values()}
    for item in list(items.values()):
        if not item.id.startswith("lib-"):
            continue
        others = sorted(template_companies(item.answer, item.channel)[item.template_id])
        others = [c for c in others if c != item.organization]
        if not others:
            continue
        variant = item.model_copy(
            update={"id": f"var-{item.template_id}", "organization": others[0], "generation": 9}
        )
        scenario = demo[variant.answer, variant.channel].model_copy(update={"id": variant.id})
        store.add(ItemUse.PRACTICE, scenario, variant)
        items[variant.id] = variant
    return service, items


def _play_everything(
    service: ProgressionService, clock: Clock, items: dict[str, PoolItem]
) -> dict[str, str]:
    """Every round that can be made, all right, 35 minutes apart; returns the item served
    for each template."""
    met: dict[str, str] = {}
    for n in range(80):
        round_id = f"round-{n:04d}"
        try:
            view = service.start_round(USER, round_id, "UTC").view.round
        except OutOfPracticeError, PoolExhaustedError:
            break
        assert all(i.result is None for i in view.items)
        for item in view.items:
            item_id = item.scenario.id
            result = service.answer(USER, round_id, item_id, items[item_id].answer)
            assert result.revisit is None  # nothing new is a revisit
            met[items[item_id].template_id] = item_id
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
    return met


def test_a_learner_who_used_up_the_library_is_told_when_revisits_come_and_then_served_them(
    store: FakeProgressionStore, clock: Clock
) -> None:
    service, items = _with_variants(store, clock)
    met = _play_everything(service, clock, items)
    assert len(met) > 200
    practice = service.practice(USER)
    assert practice.status is PracticeStatus.OUT_OF_PRACTICE
    assert practice.fresh_rounds_left == 0
    due = revisit_due_at(NOW.date())
    assert practice.next_revisit_at == due
    assert due - NOW >= DEFAULT_REVISIT_RULES.after

    clock.now = due - timedelta(seconds=1)
    with pytest.raises(OutOfPracticeError):
        service.start_round(USER, "too-soon", "UTC")
    clock.now = due
    assert service.practice(USER).status is PracticeStatus.READY
    round_ = service.start_round(USER, "revisits", "UTC").view.round
    ids = [i.scenario.id for i in round_.items]
    assert len(ids) == 8
    assert all(i.result is None for i in round_.items)  # no label before an answer
    assert 3 <= sum(items[i].answer is Verdict.LEGITIMATE for i in ids) <= 5
    # The items the learner has not met come first; the rest are revisits: another item
    # of a premise met, about another company.
    again = [i for i in ids if items[i].template_id in met]
    assert again
    for verdict in {items[i].answer for i in again}:
        unmet = {
            t
            for t, i in ((i.template_id, i) for i in items.values())
            if i.answer is verdict and t not in met and not withdrawn(i)
        }
        assert unmet <= {items[i].template_id for i in ids}  # every new one taken first
    assert all(met[items[i].template_id] != i for i in again)
    assert all(
        items[met[items[i].template_id]].organization != items[i].organization for i in again
    )
    for item_id in ids:
        if item_id not in again:
            service.answer(USER, "revisits", item_id, items[item_id].answer)
    ids = again + [i for i in ids if i not in again]
    before = store.get_learner(USER).module(items[ids[0]].channel)

    result = service.answer(USER, "revisits", ids[0], items[ids[0]].answer)
    assert result.revisit is not None
    assert result.revisit.last_seen_on == NOW.date()
    assert result.revisit.days_since_seen == DEFAULT_REVISIT_RULES.after.days
    assert result.module is not None
    assert result.module.counted
    assert result.xp_awarded > 0
    after = store.get_learner(USER).module(items[ids[0]].channel)
    assert after.phishing_history == before.phishing_history
    assert after.genuine_history == before.genuine_history
    shown = {i.scenario.id: i for i in service.current_round(USER).items}
    graded = shown[ids[0]].result
    assert graded is not None
    assert graded.revisit == result.revisit  # the label, once graded
    assert all(shown[i].result is None for i in again[1:])  # no label before an answer

    for item_id in again[1:]:
        service.answer(USER, "revisits", item_id, items[item_id].answer)
    summary = service.complete(USER, "revisits")
    assert summary.status.value == "counts"
    _assert_exported_as_revisits(service, set(again))
    _log_matches_state(store)


def _assert_exported_as_revisits(service: ProgressionService, revisits: set[str]) -> None:
    """Every page of the records export: exactly these answers carry their revisit, each a
    first answer that counted though its item was not new."""
    answers: list[AnswerRecordView] = []
    cursor = None
    while True:
        page = service.records(USER, cursor)
        answers += page.answers
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    revisited = [a for a in answers if a.revisit is not None]
    assert {a.item_id for a in revisited} == revisits
    assert all(a.phase is AnswerPhase.FIRST and a.counted and not a.new for a in revisited)
    assert all(a.rules_version == md.RULES_VERSION for a in revisited)


def test_a_premise_is_never_revisited_as_a_company_met_or_while_its_fix_it_is_open(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The learner misses one item: its fix-it (which shows the answer) keeps its premise
    from coming back, and no revisit is ever about a company met for its premise."""
    service, items = _with_variants(store, clock)
    missed: str | None = None
    met: dict[str, str | None] = {}
    for n in range(80):
        round_id = f"round-{n:04d}"
        try:
            view = service.start_round(USER, round_id, "UTC").view.round
        except OutOfPracticeError, PoolExhaustedError:
            break
        for item in view.items:
            item_id = item.scenario.id
            verdict = items[item_id].answer
            if missed is None and items[item_id].channel is ScenarioType.EMAIL:
                missed, verdict = item_id, next(v for v in Verdict if v is not verdict)
            service.answer(USER, round_id, item_id, verdict)
            met[items[item_id].template_id] = items[item_id].organization
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
    assert missed is not None
    clock.now = revisit_due_at(NOW.date()) + timedelta(days=1)
    served: list[str] = []
    for n in range(40):
        round_id = f"revisit-{n:04d}"
        try:
            view = service.start_round(USER, round_id, "UTC").view.round
        except OutOfPracticeError, PoolExhaustedError:
            break
        for item in view.items:
            item_id = item.scenario.id
            if items[item_id].template_id in met:
                served.append(item_id)
            else:
                met[items[item_id].template_id] = items[item_id].organization
            service.answer(USER, round_id, item_id, items[item_id].answer)
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
    assert served
    assert items[missed].template_id not in {items[i].template_id for i in served}
    assert all(items[i].organization != met[items[i].template_id] for i in served)
    assert len({items[i].template_id for i in served}) == len(served)
