"""Spaced revisits through ProgressionService: a learner who has used up the library is
told when practice comes back, then served rounds of revisits that count, labelled only
once graded, in the answer log and the records export; nothing a learner can see before
answering says which kind a returning item is; a mistake after the library is used up is
still cleared by a check; and readiness, fills and composition agree.

The three reproductions of the second review (Codex) are here as tests: the first
cohort's sign-in pages (D1), the fix-it no check could clear (D3), and the learner told
out of practice while a fill would have unblocked them (D4)."""

from collections import Counter
from datetime import datetime, timedelta

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    OutOfPracticeError,
    PoolAlreadySufficientError,
    PoolExhaustedError,
)
from phishai.domain.progression.records import AnswerPhase
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    current_premise,
    revisit_due_at,
    template_companies,
)
from phishai.domain.progression.views import AnswerRecordView, PracticeStatus
from phishai.ports import PoolEntry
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
    store: FakeProgressionStore, clock: Clock, *, leave_out: int = 0
) -> tuple[ProgressionService, dict[str, PoolItem]]:
    """Every catalog template live, and a second item of each about another company its
    entry admits (where it admits two), as the filler stocks revisits. `leave_out` genuine
    sign-in templates are left unpublished (still to be generated)."""
    service, items = _library_service(store, clock)
    demo = {(s.answer, s.type): s for s in DEMO.values()}
    if leave_out:
        web = sorted(
            {
                i.template_id
                for i in items.values()
                if i.answer is Verdict.LEGITIMATE and i.channel is ScenarioType.WEB
            }
        )
        gone = set(web[-leave_out:])
        store.pool[ItemUse.PRACTICE] = [
            e for e in store.pool[ItemUse.PRACTICE] if e.item.template_id not in gone
        ]
        items = {k: i for k, i in items.items() if i.template_id not in gone}
        store.templates = {k: v for k, v in store.templates.items() if k[1] not in gone}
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
    service: ProgressionService,
    clock: Clock,
    items: dict[str, PoolItem],
    *,
    rounds: int = 80,
    prefix: str = "round",
) -> dict[str, str]:
    """Every round of new items that can be made (or `rounds` of them), all right, 35
    minutes apart; returns the item served for each template."""
    met: dict[str, str] = {}
    for n in range(rounds):
        round_id = f"{prefix}-{n:04d}"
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
    # Every item is a revisit: another item of a premise met, about another company.
    assert all(items[i].template_id in met for i in ids)
    assert all(met[items[i].template_id] != i for i in ids)
    assert all(items[met[items[i].template_id]].organization != items[i].organization for i in ids)
    before = store.get_learner(USER).module(items[ids[0]].channel)

    result = service.answer(USER, "revisits", ids[0], items[ids[0]].answer)
    assert result.revisit is not None
    assert result.revisit.last_seen_on == NOW.date()
    assert result.revisit.days_since_seen == (due.date() - NOW.date()).days == 22
    assert result.module is not None
    assert result.module.counted
    assert result.xp_awarded > 0
    after = store.get_learner(USER).module(items[ids[0]].channel)
    for kind in ("phishing_history", "genuine_history"):
        was, now = getattr(before, kind), getattr(after, kind)
        assert (was.answered, was.correct) == (now.answered, now.correct)
    shown = {i.scenario.id: i for i in service.current_round(USER).items}
    graded = shown[ids[0]].result
    assert graded is not None
    assert graded.revisit == result.revisit  # the label, once graded
    assert all(shown[i].result is None for i in ids[1:])  # no label before an answer

    for item_id in ids[1:]:
        service.answer(USER, "revisits", item_id, items[item_id].answer)
    summary = service.complete(USER, "revisits")
    assert summary.status.value == "counts"
    _assert_exported_as_revisits(service, set(ids))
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


def _due(met_on: dict[str, datetime], at: datetime) -> set[str]:
    return {t for t, on in met_on.items() if revisit_due_at(on.date()) <= at}


def test_nothing_seen_before_answering_says_which_kind_a_returning_item_is(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Codex's first reproduction, and the invariant behind it (docs/progression.md, Can a
    revisit give the answer away?). One round, then ten days later the rest of the library;
    when the first round's premises come due they are the only ones due (in some module
    all of one kind), and before the fix the first returning sign-in pages were phishing
    without being read. Now: no round is made until what is due offers both kinds, every
    item of a round with a revisit is one, and an adversary who knows the learner's whole
    history and the serving rules (each premise's kind and when it comes due) but not the
    items' text, guessing the kind due more of in the item's module, or the kind of which
    no new item is left, does no better than half."""
    service, items = _with_variants(store, clock)
    met_on: dict[str, datetime] = {}
    kind_of = {i.template_id: i.answer for i in items.values()}
    channel_of = {i.template_id: i.channel for i in items.values()}

    def play(round_id: str) -> list[str] | None:
        try:
            view = service.start_round(USER, round_id, "UTC").view.round
        except OutOfPracticeError, PoolExhaustedError:
            return None
        ids = [i.scenario.id for i in view.items]
        for item_id in ids:
            service.answer(USER, round_id, item_id, items[item_id].answer)
        service.complete(USER, round_id)
        return ids

    first = play("first")
    assert first is not None
    met_on |= {items[i].template_id: clock.now for i in first}
    clock.now = NOW + timedelta(days=10)
    for n in range(80):
        ids = play(f"rest-{n:04d}")
        if ids is None:
            break
        met_on |= {
            items[i].template_id: clock.now for i in ids if items[i].template_id not in met_on
        }
        clock.now += timedelta(minutes=35)
    first_due = revisit_due_at(NOW.date())
    only_first = {items[i].template_id for i in first}
    assert _due(met_on, first_due) == only_first
    guesses: Counter[str] = Counter()
    revisited = 0
    clock.now = first_due
    n = 0
    while clock.now <= first_due + timedelta(days=60):
        due = _due(met_on, clock.now)
        n += 1
        ids = play(f"back-{n:04d}")
        if ids is None:
            clock.now += timedelta(hours=12)
            continue
        assert all(items[i].template_id in met_on for i in ids)  # every item a revisit
        for item_id in ids:
            item = items[item_id]
            in_module = Counter(kind_of[t] for t in due if channel_of[t] is item.channel)
            more = max(Verdict, key=lambda v: (in_module[v], v is Verdict.PHISHING))
            guesses["more due"] += item.answer is more
            guesses["genuine"] += item.answer is Verdict.LEGITIMATE
            revisited += 1
        clock.now += timedelta(minutes=35)
    assert revisited >= 150  # one variant per premise here (the domain test draws 1,500 more)
    bound = 4 * (0.25 / revisited) ** 0.5
    for name, right in guesses.items():
        assert abs(right / revisited - 0.5) <= bound, (name, right, revisited)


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
            assert items[item_id].template_id in met
            served.append(item_id)
            service.answer(USER, round_id, item_id, items[item_id].answer)
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
    assert served
    assert items[missed].template_id not in {items[i].template_id for i in served}
    assert all(items[i].organization != met[items[i].template_id] for i in served)
    assert len({items[i].template_id for i in served}) == len(served)


def test_a_missed_revisit_after_the_library_is_used_up_is_still_cleared_by_a_check(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Codex's second reproduction: a missed revisit opened a fix-it with no new pair left
    in its module, so it waited for content for good and the module could never show 100.
    The learner here misses every item of a round of revisits: the checks take the new
    pairs still left (the few new items no balanced round could use), and once those are
    gone, returning pairs (two revisits of other premises of the module, one of each
    kind), on a later day, both to be answered right. Every fix-it is cleared, none waits
    for content, and no returning check's answers enter the history."""
    service, items = _with_variants(store, clock)
    _play_everything(service, clock, items)
    clock.now = revisit_due_at(NOW.date())
    view = service.start_round(USER, "back", "UTC").view.round
    missed = [i.scenario.id for i in view.items]
    for item_id in missed:
        service.answer(
            USER, "back", item_id, next(v for v in Verdict if v is not items[item_id].answer)
        )
    service.complete(USER, "back")
    for item_id in missed:
        service.acknowledge_fix_it(USER, item_id)
    states = {f.id: f.state for f in service.fix_its(USER).items}
    assert fx.FixItState.WAITING_FOR_CONTENT not in states.values()
    clock.now += timedelta(days=1)
    returning = 0
    for n in range(len(missed)):
        ready = [f for f in service.fix_its(USER).items if f.state is fx.FixItState.READY]
        if not ready:
            break
        fix_it = ready[0]
        before = store.get_learner(USER).module(fix_it.module)
        check = service.start_round(
            USER, f"check-{n}", "UTC", fix_it_check=True, fix_it_id=fix_it.id
        ).view.round
        pair = [i.scenario.id for i in check.items]
        assert {items[i].answer for i in pair} == set(Verdict)
        assert all(items[i].channel is fix_it.module for i in pair)
        assert items[fix_it.id].template_id not in {items[i].template_id for i in pair}
        results = [service.answer(USER, f"check-{n}", i, items[i].answer) for i in pair]
        assert results[-1].module is not None
        assert results[-1].module.fix_it_cleared
        kinds = {r.revisit is not None for r in results}
        assert len(kinds) == 1  # two new items or two revisits, never one of each
        if kinds == {True}:
            returning += 1
            after = store.get_learner(USER).module(fix_it.module)
            for kind in ("phishing_history", "genuine_history"):
                was, now = getattr(before, kind), getattr(after, kind)
                assert (was.answered, was.correct) == (now.answered, now.correct)
        clock.now += timedelta(minutes=5)
    assert returning > 0
    assert not store.get_learner(USER).fix_its
    _log_matches_state(store)


def _status_agrees(service: ProgressionService, round_id: str) -> PracticeStatus:
    """The practice status, checked against what startRound and addPracticePoolItem do now:
    ready exactly when a round starts, out of practice exactly when neither a round nor a
    fill can be had. Starts the round when ready (and returns its status)."""
    practice = service.practice(USER)
    if practice.status is PracticeStatus.OUT_OF_PRACTICE:
        with pytest.raises(OutOfPracticeError):
            service.start_round(USER, round_id, "UTC")
        with pytest.raises(OutOfPracticeError):
            service.add_pool_item(USER)
    elif practice.status is PracticeStatus.PREPARING:
        assert practice.items_needed > 0
        with pytest.raises(PoolExhaustedError):
            service.start_round(USER, round_id, "UTC")
    else:
        assert practice.items_needed == 0
        if practice.fresh_rounds_left == 0:  # a round of revisits: no fill adds to it
            with pytest.raises(PoolAlreadySufficientError):
                service.add_pool_item(USER)
        service.start_round(USER, round_id, "UTC")
    return practice.status


def test_readiness_fills_and_composition_agree_at_every_step(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Codex's third reproduction: with no new phishing left, a few new or unpublished
    genuine items and enough revisits due, the learner was told out of practice and a fill
    was refused, while publishing one genuine template made them ready (composition counted
    revisits, readiness and fills did not). Readiness, fill admission and startRound now
    read one answer (pool.practice_supply), checked at every step of a learner who plays
    the library with three genuine sign-in templates still to be generated (each published
    when a fill is what the learner needs), then waits for revisits; and once no round of
    new items can be made, publishing a new item changes nothing."""
    service, items = _with_variants(store, clock, leave_out=3)
    demo = {(s.answer, s.type): s for s in DEMO.values()}
    web = template_companies(Verdict.LEGITIMATE, ScenarioType.WEB)
    left = sorted(set(web) - {i.template_id for i in items.values()})
    assert len(left) == 3
    base = next(
        i
        for i in items.values()
        if i.id.startswith("lib-")
        and (i.answer, i.channel) == (Verdict.LEGITIMATE, ScenarioType.WEB)
        and i.generation == 0
    )
    seen: Counter[PracticeStatus] = Counter()
    for n in range(160):
        round_id = f"round-{n:04d}"
        status = _status_agrees(service, round_id)
        seen[status] += 1
        if status is PracticeStatus.READY:
            for item in service.current_round(USER).items:
                item_id = item.scenario.id
                service.answer(USER, round_id, item_id, items[item_id].answer)
            service.complete(USER, round_id)
            clock.now += timedelta(minutes=35)
        elif status is PracticeStatus.PREPARING:  # a fill lands
            template = left.pop()
            fill = base.model_copy(
                update={
                    "id": f"filled-{template}",
                    "template_id": template,
                    "organization": min(web[template]),
                    "premise": current_premise(template),
                }
            )
            scenario = demo[Verdict.LEGITIMATE, ScenarioType.WEB].model_copy(update={"id": fill.id})
            store.add(ItemUse.PRACTICE, scenario, fill)
            items[fill.id] = fill
        else:
            due = service.practice(USER).next_revisit_at
            if due is None:
                break
            clock.now = due
    assert seen[PracticeStatus.READY] > 30
    assert seen[PracticeStatus.OUT_OF_PRACTICE] >= 1
    _log_matches_state(store)


def test_a_channel_whose_genuine_items_are_withdrawn_is_never_served(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """The content review's reproduction (PR #31), through the service: with every genuine
    email withdrawn (a content backfill window), rounds kept the verdict balance and every
    email served was phishing (100 seeded rounds, 161 emails, all phishing), so the channel
    gave the answer away. Now no email is served at all while only phishing emails are
    servable; rounds come from the calls and sign-in pages, and the readiness says what is
    needed once those run out."""
    service, items = _library_service(store, clock)
    store.pool[ItemUse.PRACTICE] = [
        PoolEntry(scenario=e.scenario, item=e.item.model_copy(update={"rejected": "x"}))
        if e.item.channel is ScenarioType.EMAIL and e.item.answer is Verdict.LEGITIMATE
        else e
        for e in store.pool[ItemUse.PRACTICE]
    ]
    served = Counter[ScenarioType]()
    rounds = 0
    for n in range(100):
        round_id = f"round-{n:04d}"
        try:
            view = service.start_round(USER, round_id, "UTC").view.round
        except OutOfPracticeError, PoolExhaustedError:
            break
        for item in view.items:
            served[items[item.scenario.id].channel] += 1
            service.answer(USER, round_id, item.scenario.id, items[item.scenario.id].answer)
        service.complete(USER, round_id)
        clock.now += timedelta(minutes=35)
        rounds += 1
    assert rounds >= 10
    assert served[ScenarioType.EMAIL] == 0
    assert served[ScenarioType.VOICE] > 0
    assert served[ScenarioType.WEB] > 0
    assert service.practice(USER).status is not PracticeStatus.READY
