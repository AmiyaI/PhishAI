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
from phishai.domain.progression.rounds import RoundStatus
from phishai.domain.progression.views import LmsView, SuccessStatus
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
    check: ln.FixItCheckOf | None = None,
) -> ln.LearnerState:
    state, _ = ln.start(
        state,
        ln.serve(items, set(), set()),
        round_id=round_id,
        now=at,
        corrections=corrections,
        check=check,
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
    with pytest.raises(ln.AttemptOutOfStepError):  # attempt 3 skips 2
        ln.correct(
            state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=3, now=T0
        )
    replayed, again = ln.correct(
        state, round_id="round-1", item_id=missed.id, verdict=wrong.verdict, attempt=1, now=T0
    )
    assert replayed is state  # a retry, with the verdict recorded for attempt 1
    assert again == wrong
    with pytest.raises(ln.AttemptOutOfStepError):  # attempt 1 again, the other verdict
        ln.correct(
            state, round_id="round-1", item_id=missed.id, verdict=missed.answer, attempt=1, now=T0
        )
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


LATER = T0 + timedelta(days=1)


def _check(
    state: ln.LearnerState, missed: PoolItem, *, at: datetime = LATER, round_id: str = "check-1"
) -> tuple[ln.LearnerState, PoolItem, PoolItem]:
    """A check of `missed`'s fix-it: a similar phishing email and a genuine email."""
    similar = item(f"{round_id}-similar", answer=PHISHING, tier=2)
    contrast = item(f"{round_id}-contrast", answer=LEGITIMATE, tier=2)
    check = ln.FixItCheckOf(fix_it_id=missed.id, similar_id=similar.id, contrast_id=contrast.id)
    state = _start(state, [contrast, similar], round_id=round_id, at=at, check=check)
    return state, similar, contrast


@pytest.mark.parametrize("order", ["similar_first", "contrast_first"])
@pytest.mark.parametrize("finish", ["both_right", "one_wrong", "left"])
def test_a_check_s_answers_never_enter_the_record_whatever_the_learner_chooses(
    order: str, finish: str
) -> None:
    """Review S2: both items of a check are shown and exactly one is phishing, so the
    learner could answer first the one they are surer of (a forced choice, better than an
    answer on its own), or steer which kind enters the record. A check's answers therefore
    count nowhere but for its fix-it: no record, harder evidence, run of right new answers,
    XP, tally, skill or achievement, and a wrong one opens no fix-it of its own. Since
    1.9.0 (review of PR #30, D5) its first answer, which nothing about the pair helps,
    enters the module's history (the condition for 80), and only it: once the first is
    graded the second is known to be the other kind. Left unanswered, the item served
    first enters it as wrong."""
    state, missed = _with_fix_it()
    before = state.model_copy()
    state, similar, contrast = _check(state, missed)
    first, second = (similar, contrast) if order == "similar_first" else (contrast, similar)
    if finish != "left":
        state = _answer(state, first, right=finish == "both_right", at=LATER)
        state = _answer(state, second, right=True, at=LATER + timedelta(seconds=5))
        assert state.open_round is not None
        for answered in state.open_round.answers.values():
            assert answered.xp == 0
            assert answered.module is not None
            assert not answered.module.counted
    state, closed = ln.close_open_round(state, LATER + timedelta(minutes=1))
    assert closed is not None
    assert closed.summary.xp.total == 0
    was, now = before.module(EMAIL), state.module(EMAIL)
    assert (now.phishing, now.genuine) == (was.phishing, was.genuine)
    counted = contrast if finish == "left" else first  # the check served contrast first
    right = finish == "both_right"
    for kind, history in (
        (PHISHING, "phishing_history"),
        (LEGITIMATE, "genuine_history"),
    ):
        old_history, new_history = getattr(was, history), getattr(now, history)
        added = int(counted.answer is kind)
        assert new_history.answered == old_history.answered + added
        assert new_history.correct == old_history.correct + int(added and right)
        assert new_history.harder_correct == old_history.harder_correct
        assert new_history.new_run == old_history.new_run
    assert {m: r for m, r in state.modules.items() if m is not EMAIL} == {
        m: r for m, r in before.modules.items() if m is not EMAIL
    }
    assert (state.by_channel, state.by_category, state.recent_calls) == (
        before.by_channel,
        before.by_category,
        before.recent_calls,
    )
    assert state.skill == before.skill
    assert state.achievements == before.achievements
    assert {f.id for f in state.fix_its} <= {missed.id}  # no fix-it of a check item
    assert not any(a.counted for a in state.outbox.answers if a.round_id == "check-1")
    cleared = all(f.id != missed.id for f in state.fix_its)
    assert cleared is (finish == "both_right")


def test_a_check_closes_its_fix_it_when_both_items_are_answered_right() -> None:
    state, missed = _with_fix_it()
    state, similar, contrast = _check(state, missed)
    assert state.open_round is not None
    assert state.open_round.kind is ln.RoundKind.FIX_IT_CHECK
    state = _answer(state, contrast, right=True, at=LATER)
    first = state.open_round.answers[contrast.id].module  # type: ignore[union-attr]
    assert first is not None
    assert (first.counted, first.fix_it_cleared) == (False, False)  # nothing told yet
    assert any(f.id == missed.id for f in state.fix_its)
    state = _answer(state, similar, right=True, at=LATER + timedelta(seconds=5))
    second = state.open_round.answers[similar.id].module  # type: ignore[union-attr]
    assert second is not None
    assert (second.counted, second.fix_it_cleared) == (False, True)
    assert all(f.id != missed.id for f in state.fix_its)
    cleared = next(e for e in state.outbox.events if e.kind is ModuleEventKind.FIX_IT_CLEARED)
    assert (cleared.item_id, cleared.contrast_item_id) == (similar.id, contrast.id)
    logged = state.outbox.answers[-2:]
    assert [(a.item_id, a.counted, a.fix_it_id) for a in logged] == [
        (contrast.id, False, missed.id),
        (similar.id, False, missed.id),
    ]
    # Neither entered the record (S2) and neither pays.
    record = state.module(EMAIL)
    assert {contrast.id, similar.id}.isdisjoint(
        {a.item_id for a in (*record.genuine, *record.phishing)}
    )
    paid = {i: a.xp for i, a in state.open_round.answers.items()}  # type: ignore[union-attr]
    assert set(paid.values()) == {0}
    state, closed = ln.close_open_round(state, LATER + timedelta(minutes=1))
    assert closed is not None
    assert closed.summary.status is RoundStatus.TOO_SMALL  # no bonus, no streak day
    assert closed.summary.xp.total == 0


@pytest.mark.parametrize("wrong_first", [True, False])
def test_a_check_with_a_wrong_answer_fails_its_fix_it(wrong_first: bool) -> None:
    state, missed = _with_fix_it()
    state, similar, contrast = _check(state, missed)
    first, second = (similar, contrast)
    state = _answer(state, first, right=not wrong_first, at=LATER)
    state = _answer(state, second, right=wrong_first, at=LATER + timedelta(seconds=5))
    kept = next(f for f in state.fix_its if f.id == missed.id)
    assert kept.failed_attempts == 1
    assert not fx.is_ready(kept, LATER + timedelta(hours=9))  # another day
    assert ModuleEventKind.FIX_IT_FAILED in [e.kind for e in state.outbox.events]
    # A check's answers count nowhere, so a wrong one opens no fix-it of its own.
    assert [f.id for f in state.fix_its] == [missed.id]


def test_a_check_left_unanswered_fails_and_counts_nowhere() -> None:
    state, missed = _with_fix_it()
    state, similar, contrast = _check(state, missed)
    state, closed = ln.settle(state, LATER + timedelta(hours=1))
    assert closed is not None
    assert closed.summary.status is RoundStatus.ABANDONED
    assert next(f for f in state.fix_its if f.id == missed.id).failed_attempts == 1
    unanswered = [a for a in state.outbox.answers if a.phase is AnswerPhase.UNANSWERED]
    assert {(a.item_id, a.counted) for a in unanswered} == {
        (similar.id, False),
        (contrast.id, False),
    }
    assert [f.id for f in state.fix_its] == [missed.id]


def test_rounds_never_close_a_fix_it_and_a_check_needs_its_fix_it_ready() -> None:
    state, missed = _with_fix_it()
    items = [item("look-alike", answer=PHISHING, tier=2), *_round_items("k")[1:]]
    state = _start(state, items, round_id="round-2", at=LATER)
    state = _play(state, items, set(), at=LATER)
    assert any(f.id == missed.id for f in state.fix_its)  # a resembling item proves nothing
    state, _ = ln.close_open_round(state, LATER + timedelta(minutes=5))
    with pytest.raises(ValueError, match="check"):
        _check(state, missed, at=T0 + timedelta(hours=1))  # the same day: not ready
    with pytest.raises(ValueError, match="check"):
        ln.start(
            state,
            ln.serve([item("x1"), item("x2", answer=LEGITIMATE)], set(), set()),
            round_id="check-2",
            now=LATER,
            check=ln.FixItCheckOf(fix_it_id=missed.id, similar_id="x1", contrast_id="nope"),
        )


def test_a_correct_review_never_closes_a_fix_it() -> None:
    state, missed = _with_fix_it()
    assert any(r.item_id == missed.id for r in state.reviews)
    state, grade = ln.review(state, missed, missed.answer, LATER, attempt=1)
    assert grade.correct
    assert any(f.id == missed.id for f in state.fix_its)
    assert md.CapReason.OPEN_FIX_ITS in ln.module_view(state, EMAIL).cap_reasons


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
    state, similar, contrast = _check(state, item("r0p0"), at=at)
    state = _answer(state, similar, right=True, at=at)
    state = _answer(state, contrast, right=True, at=at + timedelta(seconds=5))
    view = ln.module_view(state, EMAIL)
    assert (view.score, view.status, view.open_fix_its) == (100, md.ModuleStatus.MASTERED, 0)
    statuses = [e.status for e in state.outbox.events if e.kind is ModuleEventKind.STATUS_CHANGED]
    assert statuses[-1] is md.ModuleStatus.MASTERED
    assert all(
        e.pass_mark == 80 and e.rules_version == md.RULES_VERSION for e in state.outbox.events
    )


def _seven_and_seven() -> ln.LearnerState:
    """Seven right answers of each kind in Email, at tier 2, in one finished round a day
    earlier: one more of each makes a clean full record."""
    state = ln.LearnerState()
    items = _round_items("s", phishing=7, genuine=7)
    for n in range(2):
        part = items[n * 7 : (n + 1) * 7]
        state = _start(state, part, round_id=f"seed-{n}", at=T0 + timedelta(hours=n))
        state = _play(state, part, set(), at=T0 + timedelta(hours=n))
        state, _ = ln.close_open_round(state, T0 + timedelta(hours=n, minutes=5))
    return state.drained()[0]


def test_mastered_waits_while_the_open_round_holds_items_of_the_module() -> None:
    """The reviewers' case: seven right of each, one more of each in an all-email round,
    then six left unanswered. 100 shows, but Mastered is not granted while the six could
    still count, and the expired round settles to 25, In progress, never Mastered."""
    state = _seven_and_seven()
    items = _round_items("t")
    state = _start(state, items, round_id="round-t", at=LATER)
    state = _answer(state, items[0], right=True, at=LATER)
    state = _answer(state, items[4], right=True, at=LATER + timedelta(seconds=5))
    view = ln.module_view(state, EMAIL)
    assert view.score == 100
    assert view.status is md.ModuleStatus.PROFICIENT
    assert view.mastered_at is None
    assert md.CapReason.ANSWERS_PENDING in view.cap_reasons
    week = LATER + timedelta(days=7)
    settled, closed = ln.settle(state, week)
    assert closed is not None
    assert state.open_round is not None
    expiry = state.open_round.round.expires_at
    assert closed.summary.closed_at == expiry
    view = ln.module_view(settled, EMAIL)
    assert (view.score, view.status, view.mastered_at) == (25, md.ModuleStatus.IN_PROGRESS, None)
    # The six fix-its are dated at the expiry, not at the day the learner came back.
    opened = [f for f in settled.fix_its if f.cause is fx.FixItCause.UNANSWERED]
    assert len(opened) == 6
    assert {f.opened_at for f in opened} == {expiry}
    assert ln.settle(settled, week + timedelta(days=1)) == (settled, None)  # once
    assert ln.settle(state, week + timedelta(days=30))[0] == settled  # whenever it is read


def test_settling_an_abandoned_round_never_stamps_a_milestone_on_the_way_down() -> None:
    """The second review's case: six right of each kind (75, no milestone), then an
    all-email round with two of each answered right (100, pending) and four left. Settled,
    the module is 50. Penalties entered one at a time passed through 87 and stamped a
    permanent first Proficient that no settled state ever earned."""
    state = ln.LearnerState()
    seed = _round_items("w", phishing=6, genuine=6)
    for n in range(2):
        part = seed[n * 6 : (n + 1) * 6]
        state = _start(state, part, round_id=f"seed-w{n}", at=T0 + timedelta(hours=n))
        state = _play(state, part, set(), at=T0 + timedelta(hours=n))
        state, _ = ln.close_open_round(state, T0 + timedelta(hours=n, minutes=5))
    assert ln.module_view(state, EMAIL).score == 75
    items = _round_items("x")
    state = _start(state, items, round_id="round-x", at=LATER)
    for n, target in enumerate([items[0], items[1], items[4], items[5]]):
        state = _answer(state, target, right=True, at=LATER + timedelta(seconds=n))
    view = ln.module_view(state, EMAIL)
    assert (view.score, view.first_proficient_at) == (100, None)
    settled, _ = ln.settle(state, LATER + timedelta(hours=2))
    view = ln.module_view(settled, EMAIL)
    assert (view.score, view.status) == (50, md.ModuleStatus.IN_PROGRESS)
    assert view.first_proficient_at is None
    assert view.mastered_at is None
    changes = [e for e in settled.outbox.events if e.kind is ModuleEventKind.STATUS_CHANGED]
    assert [(e.previous_status, e.status) for e in changes][-1:] == [
        (md.ModuleStatus.PROFICIENT, md.ModuleStatus.IN_PROGRESS)
    ]


def test_answering_the_last_pending_item_right_grants_mastered() -> None:
    state = _seven_and_seven()
    items = _round_items("u", phishing=2, genuine=1)
    state = _start(state, items, round_id="round-u", at=LATER)
    state = _answer(state, items[0], right=True, at=LATER)
    state = _answer(state, items[2], right=True, at=LATER + timedelta(seconds=5))
    assert ln.module_view(state, EMAIL).status is md.ModuleStatus.PROFICIENT
    state = _answer(state, items[1], right=True, at=LATER + timedelta(seconds=9))
    view = ln.module_view(state, EMAIL)
    assert (view.score, view.status) == (100, md.ModuleStatus.MASTERED)
    assert view.mastered_at == LATER + timedelta(seconds=9)


def test_a_finished_round_left_open_settles_as_finished_when_it_was_played() -> None:
    items = _round_items("v")
    state = _start(ln.LearnerState(), items, at=T0)
    state = _play(state, items, set(), at=T0)
    settled, closed = ln.settle(state, T0 + timedelta(days=2))
    assert closed is not None
    assert closed.summary.status is RoundStatus.COUNTS
    assert closed.summary.closed_at == T0 + timedelta(seconds=7)
    assert settled.streak.current == 1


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


_RANK = {
    md.ModuleStatus.NOT_SHOWN: 0,
    md.ModuleStatus.IN_PROGRESS: 1,
    md.ModuleStatus.PROFICIENT: 2,
    md.ModuleStatus.MASTERED: 3,
}


def _never_moved_the_wrong_way(change: ln.ModuleChange | None, correct: bool) -> bool:
    """A right first answer never lowers the displayed score or status, and a wrong one
    never raises them. A score showing for the first time is not a rise."""
    assert change is not None
    before, after = change.score_before, change.score_after
    status_before, status_after = _RANK[change.status_before], _RANK[change.status_after]
    if correct:
        return (before is None or (after is not None and after >= before)) and (
            status_after >= status_before
        )
    if before is None:
        return status_after <= _RANK[md.ModuleStatus.IN_PROGRESS]
    return after is not None and after <= before and status_after <= status_before


def test_property_a_right_answer_never_lowers_a_module_and_a_wrong_one_never_raises_it() -> None:
    """Random play through the learner aggregate: rounds of random channels, kinds and
    tiers, mistakes, explanations seen, fix-it checks on later days and rounds left to
    expire. Every first answer moves its module only the way it should, and so does
    settling an expired round (its unanswered items are wrong)."""
    rng = Random(20261125)
    checked = 0
    for learner in range(15):
        state = ln.LearnerState()
        now = T0
        for n in range(30):
            now += timedelta(hours=rng.choice([1, 9, 30]))
            ready = [f for f in state.fix_its if fx.is_ready(f, now)]
            if ready and rng.random() < 0.5:
                fix_it = ready[0]
                similar = item(f"L{learner}c{n}s", answer=fix_it.kind, channel=fix_it.module)
                contrast = item(
                    f"L{learner}c{n}c", answer=other(fix_it.kind), channel=fix_it.module
                )
                pair = [similar, contrast]
                rng.shuffle(pair)
                check = ln.FixItCheckOf(
                    fix_it_id=fix_it.id, similar_id=similar.id, contrast_id=contrast.id
                )
                state = _start(state, pair, round_id=f"L{learner}-{n}", at=now, check=check)
                items = pair
            else:
                items = [
                    item(
                        f"L{learner}r{n}i{k}",
                        answer=rng.choice(list(Verdict)),
                        channel=rng.choice(list(ScenarioType)),
                        tier=rng.choice([1, 2, 3]),
                    )
                    for k in range(8)
                ]
                state = _start(state, items, round_id=f"L{learner}-{n}", at=now)
            leave = rng.random() < 0.15
            for k, target in enumerate(items):
                if leave and k >= len(items) // 2:
                    break
                right = rng.random() < 0.85
                state = _answer(state, target, right=right, at=now + timedelta(seconds=k))
                recorded = state.open_round.answers[target.id]  # type: ignore[union-attr]
                assert _never_moved_the_wrong_way(recorded.module, right)
                checked += 1
            before = {m: ln.module_view(state, m) for m in md.MODULES}
            if leave:
                state, _ = ln.settle(state, now + timedelta(hours=1))
                for m in md.MODULES:
                    after, was = ln.module_view(state, m), before[m]
                    if was.score is not None:
                        assert after.score is not None
                        assert after.score <= was.score
                        assert _RANK[after.status] <= _RANK[was.status]
            else:
                state, _ = ln.close_open_round(state, now + timedelta(minutes=5))
            for fix_it in state.fix_its:
                if not fix_it.seen and rng.random() < 0.9:
                    state, _ = ln.acknowledge_fix_it(state, fix_it.id, now + timedelta(minutes=6))
            state = state.drained()[0]
    assert checked > 2000  # 2,125 first answers with this seed: the run is not vacuous


_LMS_BY_STATUS = {
    md.ModuleStatus.NOT_SHOWN: {SuccessStatus.UNKNOWN},
    md.ModuleStatus.IN_PROGRESS: {SuccessStatus.FAILED},
    md.ModuleStatus.PROFICIENT: {SuccessStatus.PASSED},
    md.ModuleStatus.MASTERED: {SuccessStatus.PASSED, SuccessStatus.FAILED},
}


def _export_agrees_with_itself(state: ln.LearnerState) -> None:
    """Review nit: the export's `status` and `lms.successStatus` are two views with one
    exact relation. successStatus follows the score alone (passed at 80 or more, failed
    below, unknown while none shows); status is the recorded one, so it agrees with it,
    except that Mastered is a badge kept through a later slip: then successStatus says
    what the score says now. `mastered` is exactly status Mastered."""
    for m in md.MODULES:
        view = ln.module_view(state, m)
        lms = LmsView.of(view)
        assert lms.success_status in _LMS_BY_STATUS[view.status], (view.status, view.score)
        if view.score is None:
            assert lms.success_status is SuccessStatus.UNKNOWN
        else:
            passed = view.score >= md.DEFAULT_MODULE_RULES.pass_mark
            assert (lms.success_status is SuccessStatus.PASSED) is passed
        assert (view.mastered_at is not None) is (view.status is md.ModuleStatus.MASTERED)


def _milestones_earned_on_settled_state(before: ln.LearnerState, after: ln.LearnerState) -> int:
    """Every milestone a transition stamped was met by the state it left, and that state
    was fully settled for the module (no item of it pending). Returns how many it stamped.
    Also checks the export's status and LMS verdict agree as documented."""
    _export_agrees_with_itself(after)
    stamped = 0
    for m in md.MODULES:
        was, now = before.module(m), after.module(m)
        new_proficient = was.first_proficient_at is None and now.first_proficient_at is not None
        new_mastered = was.mastered_at is None and now.mastered_at is not None
        if not (new_proficient or new_mastered):
            continue
        assert ln.pending_answers(after, m) == 0, m
        status = md.assess(now, after.open_fix_its(m)).status_now
        if new_proficient:
            assert status in {md.ModuleStatus.PROFICIENT, md.ModuleStatus.MASTERED}, m
        if new_mastered:
            assert status is md.ModuleStatus.MASTERED, m
        stamped += new_proficient + new_mastered
    return stamped


def test_property_a_milestone_is_stamped_only_on_a_settled_state_that_meets_it() -> None:
    """Random play, mostly of one module so milestones are often in reach: rounds answered
    in part or in full, left to expire, completed, replaced by the next start, fix-it
    checks, explanations seen late or never. After every transition, a first Proficient or
    a Mastered it stamped was earned by the state it left, with nothing of the module
    pending: no intermediate state of a transition (one penalty of several) ever awards a
    permanent milestone."""
    rng = Random(20261126)
    stamped = 0
    for learner in range(60):
        state = ln.LearnerState()
        now = T0
        accuracy = rng.choice([0.85, 0.95, 1.0])
        for n in range(30):
            now += timedelta(hours=rng.choice([1, 9, 30]))
            before = state  # a round left open is closed by the next start, as the service does
            state, _ = ln.prepare_start(state, None, now)
            stamped += _milestones_earned_on_settled_state(before, state)
            ready = [f for f in state.fix_its if fx.is_ready(f, now)]
            if ready and rng.random() < 0.5:
                fix_it = ready[0]
                pair = [
                    item(f"M{learner}c{n}s", answer=fix_it.kind, channel=fix_it.module),
                    item(f"M{learner}c{n}c", answer=other(fix_it.kind), channel=fix_it.module),
                ]
                check = ln.FixItCheckOf(
                    fix_it_id=fix_it.id, similar_id=pair[0].id, contrast_id=pair[1].id
                )
                rng.shuffle(pair)
                items = pair
            else:
                check = None
                items = [
                    item(
                        f"M{learner}r{n}i{k}",
                        answer=rng.choice(list(Verdict)),
                        channel=EMAIL if rng.random() < 0.9 else rng.choice(list(ScenarioType)),
                        tier=rng.choice([1, 2, 3]),
                    )
                    for k in range(8)
                ]
            before = state
            state, _ = ln.start(
                state,
                ln.serve(items, set(), set()),
                round_id=f"M{learner}-{n}",
                now=now,
                check=check,
            )
            stamped += _milestones_earned_on_settled_state(before, state)
            answered = len(items) if rng.random() < 0.6 else rng.randrange(len(items))
            for k, target in enumerate(items[:answered]):
                before = state
                state = _answer(
                    state, target, right=rng.random() < accuracy, at=now + timedelta(seconds=k)
                )
                stamped += _milestones_earned_on_settled_state(before, state)
            before = state
            ending = rng.random()
            if ending < 0.4:
                state, _ = ln.settle(state, now + timedelta(hours=1))
            elif ending < 0.8:
                state, _ = ln.close_open_round(state, now + timedelta(minutes=5))
            # else: left open, closed by the next start
            stamped += _milestones_earned_on_settled_state(before, state)
            for fix_it in state.fix_its:
                if not fix_it.seen and rng.random() < 0.5:
                    before = state
                    state, _ = ln.acknowledge_fix_it(state, fix_it.id, now + timedelta(minutes=6))
                    stamped += _milestones_earned_on_settled_state(before, state)
            state = state.drained()[0]
    assert (
        stamped >= 30
    )  # 40 with this seed: milestones were reached often enough to mean something


def test_every_numbered_review_attempt_within_the_logging_bound_is_logged_exactly_once() -> None:
    """Review B: two distinct numbered wrong attempts on one day are two log entries (they
    were one), a retry of either is none, and the right one is one more."""
    state, missed = _with_fix_it()
    wrong = other(missed.answer)
    for attempt in (1, 2, 2, 1):
        state, grade = ln.review(state, missed, wrong, LATER, attempt=attempt)
        assert (grade.attempt, grade.correct) == (attempt, False)
    state, grade = ln.review(state, missed, missed.answer, LATER, attempt=3)
    assert (grade.attempt, grade.correct) == (3, True)
    state, again = ln.review(state, missed, missed.answer, LATER, attempt=3)
    assert again == grade
    logged = [(a.attempt, a.correct) for a in state.outbox.answers if a.phase is AnswerPhase.REVIEW]
    assert logged == [(1, False), (2, False), (3, True)]


def test_an_unnumbered_wrong_review_is_logged_at_most_once_a_learner_day() -> None:
    """The weaker guarantee for a client before 1.7.0, which cannot be told from its own
    retry: a wrong review without a number is logged at most once per item per learner
    day, so a retry the same day is not logged twice, and one the next day is logged as
    another attempt. Every request still counts as an attempt."""
    state, missed = _with_fix_it()
    wrong = other(missed.answer)
    for at in (LATER, LATER + timedelta(minutes=1), LATER + timedelta(days=1)):
        state, grade = ln.review(state, missed, wrong, at)
    assert grade.attempt == 3
    logged = [a.attempt for a in state.outbox.answers if a.phase is AnswerPhase.REVIEW]
    assert logged == [1, 3]


def test_a_second_device_s_answer_is_never_taken_for_a_retry() -> None:
    """Review C: after three wrong attempts on one device, another device that still
    believes attempt 1 is next and answers right is refused as out of step (it is told
    that 3 are recorded), not handed attempt 1's wrong result. The same rule holds for
    corrections, which are numbered the same way."""
    state, missed = _with_fix_it()
    wrong = other(missed.answer)
    for attempt in (1, 2, 3):
        state, _ = ln.review(state, missed, wrong, LATER, attempt=attempt)
    with pytest.raises(ln.AttemptOutOfStepError) as stale:
        ln.review(state, missed, missed.answer, LATER, attempt=1)
    assert stale.value.attempts == 3
    with pytest.raises(ln.AttemptOutOfStepError):
        ln.review(state, missed, missed.answer, LATER, attempt=5)  # skips a number
    state, grade = ln.review(state, missed, missed.answer, LATER, attempt=4)
    assert grade.correct
    with pytest.raises(ln.AttemptOutOfStepError):
        ln.review(state, missed, wrong, LATER, attempt=4)  # the right one, the other verdict
    # Corrections.
    items = _round_items("y")
    state = _start(ln.LearnerState(), items, corrections=True)
    state = _play(state, items, {items[0].id})
    target = items[0]
    state, first = ln.correct(
        state,
        round_id="round-1",
        item_id=target.id,
        verdict=other(target.answer),
        attempt=1,
        now=T0,
    )
    assert not first.correct
    with pytest.raises(ln.AttemptOutOfStepError) as stale:
        ln.correct(
            state, round_id="round-1", item_id=target.id, verdict=target.answer, attempt=1, now=T0
        )
    assert stale.value.attempts == 1
    state, right = ln.correct(
        state, round_id="round-1", item_id=target.id, verdict=target.answer, attempt=2, now=T0
    )
    assert right.correct


def test_a_mastered_module_that_slips_below_80_exports_mastered_and_failed() -> None:
    """The one case where the export's two views differ, pinned: Mastered stays (the
    badge), and the LMS verdict follows the live score."""
    state = _seven_and_seven()
    items = _round_items("z", phishing=1, genuine=1)
    state = _start(state, items, round_id="round-z", at=LATER)
    state = _play(state, items, set(), at=LATER)
    state, _ = ln.close_open_round(state, LATER + timedelta(minutes=1))
    assert ln.module_view(state, EMAIL).status is md.ModuleStatus.MASTERED
    slips = _round_items("zz", phishing=2, genuine=0)
    state = _start(state, slips, round_id="round-zz", at=LATER + timedelta(hours=1))
    state = _play(state, slips, {i.id for i in slips}, at=LATER + timedelta(hours=1))
    view = ln.module_view(state, EMAIL)
    assert (view.status, view.score) == (md.ModuleStatus.MASTERED, 75)
    assert LmsView.of(view).success_status is SuccessStatus.FAILED
    _export_agrees_with_itself(state)
