"""Release one of spaced revisits: the stored shapes a revisit leaves, read and scored.

Nothing marks an item as a revisit yet (no round serves one), so no stored record changes:
a record a revisit never touched is stored exactly as before. These tests state what the
release does with a record that carries the marks (a later release writes them, and a
rollback to this one reads them): a revisit's first answer enters its module's record as a
new item's does and never the module's history, and 100 also needs the last eight new
first answers of each kind right (docs/progression.md, Spaced revisits).
"""

import json
from datetime import date, timedelta
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.persisted import storage_document
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.records import AnswerEntry, AnswerPhase
from phishai.domain.progression.rounds import RoundStatus, ServedItem
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other

EMAIL = ScenarioType.EMAIL
MARK = Revisit(last_seen_on=date(2026, 10, 1), days_since_seen=53)


def _enter(
    record: md.ModuleRecord,
    n: int,
    answer: Verdict,
    *,
    correct: bool,
    revisit: bool = False,
    tier: int = 2,
) -> md.ModuleRecord:
    return md.record_answer(
        record,
        item(f"r{n}", answer=answer, tier=tier),
        correct=correct,
        at=T0 + timedelta(minutes=n),
        revisit=revisit,
    )


def _full(*, revisits: int = 0) -> md.ModuleRecord:
    """Eight right new answers of each kind, then `revisits` right revisits of each kind."""
    record = md.ModuleRecord()
    n = 0
    for kind in (PHISHING, LEGITIMATE):
        for _ in range(8):
            n += 1
            record = _enter(record, n, kind, correct=True)
    for kind in (PHISHING, LEGITIMATE):
        for _ in range(revisits):
            n += 1
            record = _enter(record, n, kind, correct=True, revisit=True)
    return record


# What is stored


def test_an_item_that_is_not_a_revisit_is_stored_exactly_as_before() -> None:
    served = ServedItem(item=item("a"), fresh=True)
    entry_fields = {"revisit"}
    assert entry_fields.isdisjoint(storage_document(served))
    record = _enter(md.ModuleRecord(), 1, PHISHING, correct=True)
    stored = json.dumps(storage_document(record))
    assert "revisit" not in stored
    assert "new_run" not in stored
    assert "newRun" not in stored


def test_a_revisit_is_stored_where_it_is_met_and_read_back_whole() -> None:
    served = ServedItem(item=item("a"), fresh=False, revisit=MARK)
    stored = storage_document(served)
    assert ServedItem.model_validate(stored, context={"phishai.storage": True}) == served
    record = _enter(_full(), 99, PHISHING, correct=True, revisit=True)
    dumped = storage_document(record)
    assert any(a.get("revisit") is True for a in dumped["phishing"])
    assert md.ModuleRecord.model_validate(dumped, context={"phishai.storage": True}) == record


def test_a_revisit_is_never_fresh() -> None:
    with pytest.raises(ValueError, match="never fresh"):
        ServedItem(item=item("a"), fresh=True, revisit=MARK)
    assert ServedItem(item=item("a"), fresh=False, revisit=MARK).counts_as_new
    assert ServedItem(item=item("a"), fresh=True).counts_as_new
    assert not ServedItem(item=item("a"), fresh=False).counts_as_new


# The record and the history


def test_a_revisit_enters_the_record_and_never_the_history() -> None:
    record = _full()
    before = record.phishing_history
    after = _enter(record, 50, PHISHING, correct=False, revisit=True)
    assert after.phishing[-1].correct is False
    assert after.phishing[-1].revisit is True
    assert after.phishing_history.answered == before.answered
    assert after.phishing_history.correct == before.correct
    assert after.phishing_history.harder_correct == before.harder_correct
    assert after.last_evidence_at is not None


def test_the_new_run_starts_with_the_first_revisit_and_counts_new_answers_only() -> None:
    record = _full()
    assert record.phishing_history.new_run is None  # the record itself says it
    assert md.new_answers_right(record, PHISHING) == 8
    record = _enter(record, 50, PHISHING, correct=True, revisit=True)
    assert record.phishing_history.new_run == 8
    assert record.genuine_history.new_run is None
    record = _enter(record, 51, PHISHING, correct=False, revisit=True)
    assert md.new_answers_right(record, PHISHING) == 8  # a revisit never moves it
    record = _enter(record, 52, PHISHING, correct=False)
    assert md.new_answers_right(record, PHISHING) == 0
    for n in range(53, 58):
        record = _enter(record, n, PHISHING, correct=True)
    assert md.new_answers_right(record, PHISHING) == 5
    for n in range(58, 70):
        record = _enter(record, n, PHISHING, correct=True)
    assert md.new_answers_right(record, PHISHING) == 8  # capped at the record's size


def test_the_run_a_revisit_finds_is_the_new_answers_right_in_a_row() -> None:
    record = md.ModuleRecord()
    for n, correct in enumerate([True, False, True, True, True], start=1):
        record = _enter(record, n, PHISHING, correct=correct)
    record = _enter(record, 9, PHISHING, correct=True, revisit=True)
    assert record.phishing_history.new_run == 3


def _with_a_mistake_seven_back(*, revisits: int) -> md.ModuleRecord:
    """Per kind, ten right new answers, a wrong one, seven right ones, then `revisits`
    right revisits: the record is clean once they fill it, the last new run is seven."""
    record = md.ModuleRecord()
    n = 0
    for kind in (PHISHING, LEGITIMATE):
        for correct in [True] * 10 + [False] + [True] * 7:
            n += 1
            record = _enter(record, n, kind, correct=correct)
    for kind in (PHISHING, LEGITIMATE):
        for _ in range(revisits):
            n += 1
            record = _enter(record, n, kind, correct=True, revisit=True)
    return record


def test_100_needs_the_last_eight_new_answers_of_each_kind_right() -> None:
    clean = md.assess(_full(), 0)
    assert clean.score == 100
    assert not clean.capped
    assert md.CapReason.NEW_ANSWERS_NEEDED not in clean.cap_reasons
    # Revisits that leave a run of eight new right answers behind them change nothing.
    assert md.assess(_full(revisits=8), 0).score == 100
    # Right revisits fill a clean record while the last new run is seven: not 100.
    short = _with_a_mistake_seven_back(revisits=8)
    assert md.new_answers_right(short, PHISHING) == 7
    capped = md.assess(short, 0)
    assert capped.score == md.DEFAULT_MODULE_RULES.capped_score
    assert capped.capped
    assert md.CapReason.NEW_ANSWERS_NEEDED in capped.cap_reasons
    assert capped.missing.new_phishing == 1
    assert capped.missing.new_genuine == 1
    assert capped.raw_score == 100
    # One more new answer of each kind right, and it is proved.
    record = short
    for n, kind in enumerate((PHISHING, LEGITIMATE), start=500):
        record = _enter(record, n, kind, correct=True)
    assert md.assess(record, 0).score == 100


def test_property_a_right_answer_never_lowers_a_score_and_a_wrong_one_never_raises_it() -> None:
    rng = Random(20261127)
    compared = 0
    for _ in range(3000):
        record = md.ModuleRecord()
        for n in range(1, rng.randint(8, 40) + 1):
            record = _enter(
                record,
                n,
                rng.choice([PHISHING, LEGITIMATE]),
                correct=rng.random() < 0.8,
                revisit=rng.random() < 0.5,
                tier=rng.choice([1, 2, 3]),
            )
        before = md.assess(record, 0).score
        kind = rng.choice([PHISHING, LEGITIMATE])
        revisit = rng.random() < 0.5
        for correct in (True, False):
            after = md.assess(_enter(record, 999, kind, correct=correct, revisit=revisit), 0).score
            if before is None or after is None:
                continue
            compared += 1
            assert after >= before if correct else after <= before
    assert compared > 1000


# The learner


def _pool(prefix: str, count: int = 8) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=PHISHING if n % 2 else LEGITIMATE, tier=2) for n in range(count)
    ]


def test_serve_marks_only_another_item_of_a_premise_the_learner_met() -> None:
    items = _pool("v")
    marks = {i.id: MARK for i in items}
    served = ln.serve(items, {"old"}, {i.template_id for i in items}, revisits=marks)
    assert [s.revisit for s in served] == [MARK] * 8
    assert not any(s.fresh for s in served)
    with pytest.raises(ValueError, match="another item of a premise"):
        ln.serve(items, set(), set(), revisits=marks)  # nothing met: they are new
    with pytest.raises(ValueError, match="another item of a premise"):
        ln.serve(items, {items[0].id}, {items[0].template_id}, revisits=marks)  # served


def _start(items: list[PoolItem], *, marks: bool = True) -> ln.LearnerState:
    served = ln.serve(
        items,
        {"seen"} if marks else set(),
        {i.template_id for i in items} if marks else set(),
        revisits={i.id: MARK for i in items} if marks else None,
    )
    state, _ = ln.start(ln.LearnerState(), served, round_id="round-1", now=T0)
    return state


def _answer(state: ln.LearnerState, target: PoolItem, *, right: bool, n: int) -> ln.LearnerState:
    state, _ = ln.answer(
        state,
        round_id="round-1",
        item_id=target.id,
        verdict=target.answer if right else other(target.answer),
        now=T0 + timedelta(seconds=n),
    )
    return state


def test_a_revisit_earns_xp_enters_the_record_and_a_miss_opens_a_fix_it() -> None:
    items = _pool("w")
    state = _start(items)
    as_new = _start(items, marks=False)
    for n, target in enumerate(items):
        state = _answer(state, target, right=n != 3, n=n)
    for n, target in enumerate(items):
        as_new = _answer(as_new, target, right=n != 3, n=n)
    assert state.total_xp == as_new.total_xp > 0
    assert state.skill == as_new.skill
    assert state.by_channel == as_new.by_channel
    module = state.module(EMAIL)
    assert len(module.phishing) + len(module.genuine) == 8
    assert all(a.revisit for a in (*module.phishing, *module.genuine))
    assert module.phishing_history.answered == 0
    assert module.genuine_history.answered == 0
    assert [f.id for f in state.fix_its] == [items[3].id]
    logged = state.outbox.answers
    assert all(e.revisit == MARK and e.counted and not e.new for e in logged)
    assert all(e.phase is AnswerPhase.FIRST for e in logged)


def test_a_finished_round_of_revisits_counts_as_a_round() -> None:
    items = _pool("x")
    state = _start(items)
    for n, target in enumerate(items):
        state = _answer(state, target, right=True, n=n)
    state, closed = ln.close_open_round(state, T0 + timedelta(minutes=10))
    assert closed is not None
    assert closed.summary.status is RoundStatus.COUNTS


def test_a_revisit_left_unanswered_is_scored_wrong_and_never_enters_the_history() -> None:
    items = _pool("y")
    state = _start(items)
    state = _answer(state, items[0], right=True, n=0)
    state, closed = ln.close_open_round(state, T0 + timedelta(minutes=40))
    assert closed is not None
    module = state.module(EMAIL)
    assert module.phishing_history.answered == 0
    assert module.genuine_history.answered == 0
    assert len(state.fix_its) == 7
    unanswered = [e for e in state.outbox.answers if e.phase is AnswerPhase.UNANSWERED]
    assert len(unanswered) == 7
    assert all(isinstance(e, AnswerEntry) and e.revisit == MARK for e in unanswered)


def test_remembered_revisits_can_lift_a_record_that_a_history_exactly_at_the_bar_carries() -> None:
    """PINNED current behaviour (the second review's reproduction), so a later rule change
    is deliberate: the score shows at most 79 only while the history bar is unmet, and a
    history of 16 new answers of each kind (right, right, right, wrong, four times) clears
    it exactly. The record scores 50; two rounds of remembered, right revisits (four of
    each kind a round) take it to 75 and then 87, Proficient, with no new answer and so
    no change to the history (docs/progression.md, The residual risk)."""
    record = md.ModuleRecord()
    n = 0
    for _ in range(4):
        for correct in (True, True, True, False):
            for kind in (PHISHING, LEGITIMATE):
                n += 1
                record = _enter(record, n, kind, correct=correct)
    assessed = md.assess(record, 0)
    assert assessed.score == 50
    assert assessed.history_bar_met
    history = (record.phishing_history, record.genuine_history)
    scores = []
    for _ in range(2):
        for _ in range(4):
            for kind in (PHISHING, LEGITIMATE):
                n += 1
                record = _enter(record, n, kind, correct=True, revisit=True)
        scores.append(md.assess(record, 0))
    assert [a.score for a in scores] == [75, 87]
    assert scores[-1].status_now is md.ModuleStatus.PROFICIENT
    assert (record.phishing_history.answered, record.genuine_history.answered) == (16, 16)
    assert (record.phishing_history.correct, record.genuine_history.correct) == (
        history[0].correct,
        history[1].correct,
    )
