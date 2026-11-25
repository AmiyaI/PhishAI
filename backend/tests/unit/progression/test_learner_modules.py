"""The learner aggregate with modules: first answers scored, corrections that count
nowhere, fix-its opened, proved and failed, the logs, and the migration of old states."""

from datetime import datetime, timedelta
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.records import AnswerPhase, ModuleEventKind
from phishai.domain.progression.rounds import RoundStatus, compose_round
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other

EMAIL = ScenarioType.EMAIL


def _round_items(prefix: str, *, phishing: int = 4, genuine: int = 4) -> list[PoolItem]:
    return [item(f"{prefix}p{n}", answer=PHISHING, tier=2) for n in range(phishing)] + [
        item(f"{prefix}g{n}", answer=LEGITIMATE, tier=2) for n in range(genuine)
    ]


def _start(
    state: ln.LearnerState,
    items: list[PoolItem],
    *,
    round_id: str = "round-1",
    corrections: bool = False,
    at: datetime = T0,
    slots: dict[str, str] | None = None,
) -> ln.LearnerState:
    state, _ = ln.start(
        state,
        ln.serve(items, set(), set()),
        round_id=round_id,
        now=at,
        corrections=corrections,
        fix_it_slots=slots,
    )
    return state


def _answer(
    state: ln.LearnerState, target: PoolItem, *, right: bool, at: datetime = T0
) -> ln.LearnerState:
    assert state.open_round is not None
    state, _ = ln.answer(
        state,
        round_id=state.open_round.round.id,
        item_id=target.id,
        verdict=target.answer if right else other(target.answer),
        now=at,
    )
    return state


def _play(
    state: ln.LearnerState, items: list[PoolItem], wrong: set[str], at: datetime = T0
) -> ln.LearnerState:
    for n, target in enumerate(items):
        state = _answer(state, target, right=target.id not in wrong, at=at + timedelta(seconds=n))
    return state


def test_a_first_answer_enters_its_module_and_a_wrong_one_opens_a_fix_it() -> None:
    items = _round_items("a")
    state = _start(ln.LearnerState(), items)
    state = _answer(state, items[0], right=False)
    fix_it = state.fix_its[0]
    assert (fix_it.id, fix_it.module, fix_it.kind, fix_it.cause) == (
        items[0].id,
        EMAIL,
        PHISHING,
        fx.FixItCause.WRONG,
    )
    recorded = state.open_round.answers[items[0].id]  # type: ignore[union-attr]
    assert recorded.module is not None
    assert (recorded.module.counted, recorded.module.fix_it_opened) == (True, True)
    assert state.module(EMAIL).phishing[0].correct is False
    assert [e.phase for e in state.outbox.answers] == [AnswerPhase.FIRST]
    assert [e.kind for e in state.outbox.events] == [ModuleEventKind.FIX_IT_OPENED]


def test_a_repeat_or_an_item_seen_before_changes_no_module() -> None:
    items = _round_items("b")
    state = _start(ln.LearnerState(), items)
    state = _answer(state, items[0], right=True)
    again, outcome = ln.answer(
        state, round_id="round-1", item_id=items[0].id, verdict=other(items[0].answer), now=T0
    )
    assert again is state
    assert not outcome.new
    seen = ln.serve(items, {items[1].id}, set())
    replay, _ = ln.start(ln.LearnerState(), seen, round_id="round-2", now=T0)
    replay = _answer(replay, items[1], right=False)
    assert replay.module(EMAIL).phishing == ()
    assert replay.fix_its == ()
    logged = replay.outbox.answers[-1]
    assert (logged.new, logged.counted) == (False, False)


def test_a_round_closed_with_items_unanswered_scores_them_wrong_and_opens_fix_its() -> None:
    items = _round_items("c")
    state = _start(ln.LearnerState(), items)
    state = _play(state, items[:6], set())
    state, record = ln.close_open_round(state, T0 + timedelta(minutes=40))
    assert record is not None
    assert record.summary.status is RoundStatus.ABANDONED
    assert {f.id for f in state.fix_its} == {items[6].id, items[7].id}
    assert all(f.cause is fx.FixItCause.UNANSWERED for f in state.fix_its)
    assert sum(not a.correct for a in state.module(EMAIL).genuine) == 2
    phases = [e.phase for e in state.outbox.answers]
    assert phases.count(AnswerPhase.UNANSWERED) == 2


def test_the_correction_phase_is_a_state_machine() -> None:
    items = _round_items("d")
    state = _start(ln.LearnerState(), items, corrections=True)
    missed = items[0]
    state = _answer(state, missed, right=False)
    with pytest.raises(ln.CorrectionNotOpenError):  # not every item has its first answer
        ln.correct(
            state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=1, now=T0
        )
    state = _play(state, items[1:], set())
    open_ = state.open_round
    assert open_ is not None
    phase = ln.corrections_of(open_.round, open_.answers, open_.corrections)
    assert phase == ln.RoundCorrections(phase=ln.CorrectionPhase.CORRECTING, pending=(missed.id,))
    with pytest.raises(ln.CorrectionsPendingError):
        ln.ensure_completable(state, "round-1", T0 + timedelta(minutes=1))
    with pytest.raises(ln.CorrectionNotOpenError):  # answered right
        ln.correct(
            state,
            round_id="round-1",
            item_id=items[1].id,
            verdict=items[1].answer,
            attempt=1,
            now=T0,
        )
    xp, skill, tallies = state.total_xp, state.skill, state.by_channel
    record = state.module(EMAIL)
    state, wrong = ln.correct(
        state,
        round_id="round-1",
        item_id=missed.id,
        verdict=other(missed.answer),
        attempt=1,
        now=T0,
    )
    assert (wrong.correct, wrong.attempt) == (False, 1)
    with pytest.raises(ln.CorrectionNotOpenError):  # attempt 3 skips 2
        ln.correct(
            state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=3, now=T0
        )
    replayed, again = ln.correct(
        state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=1, now=T0
    )
    assert replayed is state
    assert again == wrong
    end = T0 + timedelta(minutes=2)
    state, right = ln.correct(
        state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=2, now=end
    )
    assert right.correct
    # Earned nothing, counted nowhere; the fix-it's first step is done.
    assert (state.total_xp, state.skill, state.by_channel) == (xp, skill, tallies)
    assert state.module(EMAIL) == record
    assert state.fix_its[0].seen_by is fx.SeenBy.CORRECTED
    assert [e.counted for e in state.outbox.answers if e.phase is AnswerPhase.CORRECTION] == [
        False,
        False,
    ]
    ln.ensure_completable(state, "round-1", end)
    state, closed = ln.close_open_round(state, end + timedelta(hours=1))
    assert closed is not None
    assert closed.summary.status is RoundStatus.COUNTS
    assert closed.summary.closed_at == end  # finished at its last correction


def test_a_round_left_with_corrections_pending_is_abandoned_and_its_answers_still_count() -> None:
    items = _round_items("e")
    state = _start(ln.LearnerState(), items, corrections=True)
    state = _play(state, items, {items[0].id})
    state, closed = ln.close_open_round(state, T0 + timedelta(minutes=5))
    assert closed is not None
    assert closed.summary.status is RoundStatus.ABANDONED
    assert closed.summary.xp.completion_bonus == 0
    assert len(state.module(EMAIL).phishing) == 4  # the first answers were scored
    assert closed.corrections is not None


def test_an_expired_round_is_completable_and_corrections_after_expiry_are_refused() -> None:
    items = _round_items("f")
    state = _start(ln.LearnerState(), items, corrections=True)
    state = _play(state, items, {items[0].id})
    late = T0 + timedelta(minutes=31)
    ln.ensure_completable(state, "round-1", late)
    with pytest.raises(ln.RoundExpiredError):
        ln.correct(
            state,
            round_id="round-1",
            item_id=items[0].id,
            verdict=items[0].answer,
            attempt=1,
            now=late,
        )


def test_a_round_without_the_phase_has_nothing_to_correct() -> None:
    items = _round_items("g")
    state = _start(ln.LearnerState(), items)
    state = _play(state, items, {items[0].id})
    assert state.open_round is not None
    assert state.open_round.corrections is None
    with pytest.raises(ln.CorrectionNotOpenError):
        ln.correct(
            state,
            round_id="round-1",
            item_id=items[0].id,
            verdict=items[0].answer,
            attempt=1,
            now=T0,
        )
    ln.ensure_completable(state, "round-1", T0)
    _, closed = ln.close_open_round(state, T0 + timedelta(minutes=1))
    assert closed is not None
    assert closed.summary.status is RoundStatus.COUNTS


def _with_fix_it(day: int = 0) -> tuple[ln.LearnerState, PoolItem]:
    items = _round_items("h")
    state = _start(ln.LearnerState(), items, at=T0 + timedelta(days=day))
    state = _play(state, items, {items[0].id}, at=T0 + timedelta(days=day))
    state, _ = ln.close_open_round(state, T0 + timedelta(days=day, minutes=5))
    state, _ = ln.acknowledge_fix_it(state, items[0].id, T0 + timedelta(days=day, minutes=6))
    return state.drained()[0], items[0]


def test_an_item_served_for_a_fix_it_proves_it_on_a_later_day() -> None:
    state, missed = _with_fix_it()
    similar = item("similar", answer=PHISHING, tier=2)
    later = T0 + timedelta(days=1)
    items = [similar, *_round_items("i")[1:]]
    state = _start(state, items, round_id="round-2", at=later, slots={similar.id: missed.id})
    state = _answer(state, similar, right=True, at=later)
    assert all(f.id != missed.id for f in state.fix_its)
    change = state.open_round.answers[similar.id].module  # type: ignore[union-attr]
    assert change is not None
    assert change.fix_it_cleared
    assert ModuleEventKind.FIX_IT_CLEARED in [e.kind for e in state.outbox.events]
    assert state.outbox.answers[-1].fix_it_id == missed.id


def test_a_missed_fix_it_item_fails_it_and_opens_its_own() -> None:
    state, missed = _with_fix_it()
    similar = item("similar", answer=PHISHING, tier=2)
    later = T0 + timedelta(days=1)
    state = _start(
        state,
        [similar, *_round_items("j")[1:]],
        round_id="round-2",
        at=later,
        slots={similar.id: missed.id},
    )
    state = _answer(state, similar, right=False, at=later)
    kept = next(f for f in state.fix_its if f.id == missed.id)
    assert kept.failed_attempts == 1
    assert not fx.is_ready(kept, later + timedelta(minutes=5), state.zone)
    assert any(f.id == similar.id for f in state.fix_its)
    kinds = [e.kind for e in state.outbox.events]
    assert kinds[:2] == [ModuleEventKind.FIX_IT_FAILED, ModuleEventKind.FIX_IT_OPENED]


def test_only_the_item_served_for_it_can_prove_a_fix_it() -> None:
    state, missed = _with_fix_it()
    later = T0 + timedelta(days=1)
    items = _round_items("k")
    state = _start(state, items, round_id="round-2", at=later)  # no places for fix-its
    state = _play(state, items, set(), at=later)
    assert any(f.id == missed.id for f in state.fix_its)


def test_a_clean_record_shows_87_until_its_fix_it_closes_then_100() -> None:
    state = ln.LearnerState()
    day = 0
    # Day 0: one phishing miss among harder items; then clean rounds fill the record.
    items = _round_items("r0")
    state = _start(state, items, round_id="round-0", at=T0)
    state = _play(state, items, {items[0].id})
    state, _ = ln.close_open_round(state, T0 + timedelta(minutes=5))
    state, _ = ln.acknowledge_fix_it(state, items[0].id, T0 + timedelta(minutes=6))
    for day in range(1, 3):
        at = T0 + timedelta(days=day)
        items = _round_items(f"r{day}")
        state = _start(state, items, round_id=f"round-{day}", at=at)
        state = _play(state, items, set(), at=at)
        state, _ = ln.close_open_round(state, at + timedelta(minutes=5))
    view = ln.module_view(state, EMAIL)
    assert (view.score, view.capped, view.cap_reasons) == (87, True, (md.CapReason.OPEN_FIX_ITS,))
    at = T0 + timedelta(days=3)
    similar = item("proof", answer=PHISHING, tier=2)
    items = [similar, *_round_items("r3")[1:]]
    state = _start(state, items, round_id="round-3", at=at, slots={similar.id: "r0p0"})
    state = _play(state, items, set(), at=at)
    view = ln.module_view(state, EMAIL)
    assert (view.score, view.status, view.open_fix_its) == (100, md.ModuleStatus.MASTERED, 0)
    statuses = [e.status for e in state.outbox.events if e.kind is ModuleEventKind.STATUS_CHANGED]
    assert statuses[-1] is md.ModuleStatus.MASTERED
    assert all(
        e.pass_mark == 80 and e.rules_version == md.RULES_VERSION for e in state.outbox.events
    )


def test_fix_it_places_must_name_round_items_and_open_fix_its() -> None:
    items = _round_items("l")
    with pytest.raises(ValueError, match="fix-it places"):
        _start(ln.LearnerState(), items, slots={items[0].id: "no-such-fix-it"})


def test_acknowledging_is_once_and_refused_for_no_fix_it() -> None:
    state, missed = _with_fix_it()
    again, fix_it = ln.acknowledge_fix_it(state, missed.id, T0 + timedelta(days=2))
    assert again == state
    assert fix_it.seen_by is fx.SeenBy.ACKNOWLEDGED
    with pytest.raises(ln.FixItNotFoundError):
        ln.acknowledge_fix_it(state, "nothing", T0)


def test_migration_turns_pending_reviews_into_seen_fix_its_once() -> None:
    items = _round_items("m")
    state = _start(ln.LearnerState(), items)
    state = _play(state, items, {items[0].id, items[5].id})
    # As stored before modules: reviews queued, no fix-its, not migrated.
    old = state.model_copy(update={"fix_its": (), "modules": {}, "modules_migrated": False})
    old = old.drained()[0]
    descriptors = {i.id: i for i in items}
    migrated = ln.migrate(old, descriptors)
    assert {f.id for f in migrated.fix_its} == {items[0].id, items[5].id}
    assert all(f.cause is fx.FixItCause.REVIEW and f.seen for f in migrated.fix_its)
    assert all(r == md.ModuleRecord() for r in migrated.modules.values())  # start empty
    assert ln.migrate(old, descriptors) == migrated  # deterministic
    assert ln.migrate(migrated, descriptors) is migrated  # once
    kinds = [e.kind for e in migrated.outbox.events]
    assert kinds == [ModuleEventKind.FIX_IT_OPENED, ModuleEventKind.FIX_IT_SEEN] * 2
    # A review whose item the pool no longer holds stays a review only.
    partial = ln.migrate(old, {items[0].id: items[0]})
    assert [f.id for f in partial.fix_its] == [items[0].id]


def test_the_composer_keeps_fix_it_items_inside_the_drawn_split() -> None:
    pool = [item(f"p{n}", answer=PHISHING) for n in range(10)] + [
        item(f"g{n}", answer=LEGITIMATE) for n in range(10)
    ]
    reserved = (pool[3], pool[12])
    for seed in range(30):
        plain = compose_round(
            pool,
            weak_categories=(),
            tiers=dict.fromkeys(ScenarioType, 1),
            seen_ids=(),
            seen_templates=(),
            rng=Random(seed),
        )
        held = compose_round(
            pool,
            weak_categories=(),
            tiers=dict.fromkeys(ScenarioType, 1),
            seen_ids=(),
            seen_templates=(),
            rng=Random(seed),
            reserved=reserved,
        )
        assert set(reserved) <= set(held.items)
        for verdict in Verdict:  # the split does not move
            assert sum(i.answer is verdict for i in held.items) == sum(
                i.answer is verdict for i in plain.items
            )
    seen = compose_round(
        pool,
        weak_categories=(),
        tiers=dict.fromkeys(ScenarioType, 1),
        seen_ids={pool[3].id},
        seen_templates=(),
        rng=Random(1),
        reserved=reserved,
    )
    assert pool[3] not in seen.items  # a reserved item must still be fresh
