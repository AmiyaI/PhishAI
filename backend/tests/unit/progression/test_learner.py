"""The stored learner aggregate: every event applied once, XP never lost or paid twice."""

from datetime import datetime, timedelta
from random import Random

import pytest

from phishai.domain.models import (
    EMITTED_CATEGORIES,
    RETIRED_CATEGORIES,
    IndicatorCategory,
    ScenarioType,
    Verdict,
)
from phishai.domain.progression import learner as ln
from phishai.domain.progression.achievements import AchievementId
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.rounds import Bias, RoundStatus
from phishai.domain.progression.streak import StreakChange, StreakStatus
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other

LOOKALIKE = IndicatorCategory.LOOKALIKE_DOMAIN
URGENCY = IndicatorCategory.URGENCY_OR_THREAT


def _items(prefix: str = "a", legitimate: int = 4, size: int = 8) -> list[PoolItem]:
    return [
        item(
            f"{prefix}{n}",
            answer=LEGITIMATE if n < legitimate else PHISHING,
            channel=list(ScenarioType)[n % 3],
            categories=() if n < legitimate else (LOOKALIKE,),
        )
        for n in range(size)
    ]


def _started(
    state: ln.LearnerState | None = None, prefix: str = "a", at: datetime = T0, **kwargs: int
) -> ln.LearnerState:
    state = state or ln.LearnerState()
    served = ln.serve(_items(prefix, **kwargs), set(), set())
    state, _ = ln.start(state, served, round_id=f"round-{prefix}", now=at)
    return state


def _play(
    state: ln.LearnerState, *, correct: bool = True, step: timedelta = timedelta(seconds=20)
) -> ln.LearnerState:
    assert state.open_round is not None
    at = state.open_round.round.opened_at
    for served in state.open_round.round.items:
        at += step
        verdict = served.item.answer if correct else other(served.item.answer)
        state, _ = ln.answer(
            state,
            round_id=state.open_round.round.id,
            item_id=served.item.id,
            verdict=verdict,
            now=at,
        )
    return state


def test_a_new_learner_starts_empty_in_utc() -> None:
    state = ln.LearnerState()
    view = ln.progression(state, T0)
    assert view.total_xp == 0
    assert view.level.level == 1
    assert view.streak.status is StreakStatus.NOT_STARTED
    assert view.time_zone == "UTC"
    assert view.calibration.bias is None
    assert view.today.review_xp_left == 3
    assert view.today.analysis_xp_left == 2
    # Hidden achievements are left out until earned.
    assert AchievementId.COMEBACK not in {a.id for a in view.achievements}
    assert len(view.achievements) == 14
    assert not any(a.earned for a in view.achievements)


def test_a_perfect_first_round_earns_100_xp_a_streak_day_and_first_catch() -> None:
    state = _play(_started())
    assert state.total_xp == 80  # paid as answered
    state, record = ln.close_open_round(state, T0 + timedelta(minutes=5))
    assert record is not None
    summary = record.summary
    assert summary.status is RoundStatus.COUNTS
    assert summary.xp.answers == 80
    assert summary.xp.completion_bonus == 10
    assert summary.xp.first_round_bonus == 10
    assert summary.xp.total == 100
    assert summary.total_xp == state.total_xp == 100
    assert summary.levels_gained == (2,)
    assert summary.streak.change is StreakChange.EXTENDED
    assert summary.streak.days == 1
    earned = {a.id for a in summary.achievements_earned}
    assert {AchievementId.FIRST_CATCH, AchievementId.CLEAN_ROUND} <= earned
    assert state.open_round is None


def test_answering_twice_records_and_pays_once() -> None:
    state = _started()
    assert state.open_round is not None
    target = state.open_round.round.items[0].item
    state, first = ln.answer(
        state, round_id="round-a", item_id=target.id, verdict=target.answer, now=T0
    )
    again, second = ln.answer(
        state, round_id="round-a", item_id=target.id, verdict=other(target.answer), now=T0
    )
    assert first.new
    assert not second.new
    assert second.recorded == first.recorded
    assert again == state
    assert state.total_xp == 10


def test_an_expired_round_refuses_answers_and_closes_abandoned() -> None:
    state = _started()
    assert state.open_round is not None
    target = state.open_round.round.items[0].item
    late = T0 + timedelta(minutes=30, seconds=1)
    with pytest.raises(ln.RoundExpiredError):
        ln.answer(state, round_id="round-a", item_id=target.id, verdict=PHISHING, now=late)
    _, record = ln.close_open_round(state, late)
    assert record is not None
    assert record.summary.status is RoundStatus.ABANDONED
    assert record.summary.xp.total == 0


def test_unknown_rounds_and_items_are_refused() -> None:
    state = _started()
    with pytest.raises(ln.RoundNotOpenError):
        ln.answer(state, round_id="round-x", item_id="a0", verdict=PHISHING, now=T0)
    with pytest.raises(ln.RoundItemNotFoundError):
        ln.answer(state, round_id="round-a", item_id="zz", verdict=PHISHING, now=T0)
    with pytest.raises(ln.RoundNotOpenError):
        ln.open_round_of(ln.LearnerState(), "round-a")


def test_a_finished_round_closed_late_still_counts_on_the_day_it_was_played() -> None:
    """A slow or missing completion request never turns a finished round into an
    abandoned one: it closes at its last answer."""
    state = _play(_started())
    days_later = T0 + timedelta(days=2)
    state, record = ln.close_open_round(state, days_later)
    assert record is not None
    assert record.summary.status is RoundStatus.COUNTS
    assert record.summary.closed_at == T0 + timedelta(seconds=160)
    assert state.streak.day is not None
    assert state.streak.day.day == T0.date()


def test_starting_a_round_closes_the_open_one_first() -> None:
    state = _started()
    assert state.open_round is not None
    target = state.open_round.round.items[0].item
    state, _ = ln.answer(
        state, round_id="round-a", item_id=target.id, verdict=target.answer, now=T0
    )
    served = ln.serve(_items("b"), set(), set())
    state, closed = ln.start(state, served, round_id="round-b", now=T0 + timedelta(minutes=1))
    assert closed is not None
    assert closed.summary.status is RoundStatus.ABANDONED
    assert closed.summary.round_id == "round-a"
    assert state.open_round is not None
    assert state.open_round.round.id == "round-b"
    assert state.served_count == 16
    # Answers already paid stay paid; unanswered fresh items counted as misses for skill.
    assert state.total_xp == 10
    assert state.skill != ln.LearnerState().skill


def test_items_served_before_are_not_fresh_and_pay_nothing() -> None:
    items = _items()
    served = ln.serve(items, {items[0].id}, {items[1].template_id})
    assert [s.fresh for s in served[:3]] == [False, False, True]
    state, _ = ln.start(ln.LearnerState(), served, round_id="round-a", now=T0)
    state, outcome = ln.answer(
        state, round_id="round-a", item_id=items[0].id, verdict=items[0].answer, now=T0
    )
    assert outcome.recorded.xp == 0
    assert state.by_channel == {}  # stale answers are not tallied


def test_wrong_answers_are_tallied_and_queued_for_review_newest_first() -> None:
    state = _play(_started(), correct=False)
    assert state.total_xp == 0
    assert [r.item_id for r in ln.pending_reviews(state)][:2] == ["a7", "a6"]
    assert len(ln.pending_reviews(state)) == 8
    tally = state.by_category[LOOKALIKE]
    assert (tally.seen, tally.caught) == (4, 0)
    assert sum(t.answered for t in state.by_channel.values()) == 8
    view = ln.progression(state, T0 + timedelta(minutes=5))
    assert view.calibration.bias is Bias.BALANCED  # everything wrong both ways
    assert view.by_category[0].category is LOOKALIKE


def test_a_correct_review_pays_once_and_only_three_a_day() -> None:
    state = _play(_started(), correct=False)
    at = T0 + timedelta(hours=1)
    xp = []
    for entry in ln.pending_reviews(state)[:4]:
        target = next(s for s in _items() if s.id == entry.item_id)
        state, outcome = ln.review(state, target, target.answer, at)
        xp.append(outcome.xp)
        repeat_state, repeat = ln.review(state, target, other(target.answer), at)
        assert repeat == outcome  # recorded once; a repeat returns it
        assert repeat_state == state
    assert xp == [5, 5, 5, 0]
    assert state.total_xp == 15
    # Next day the limit resets.
    entry = ln.pending_reviews(state)[0]
    target = next(s for s in _items() if s.id == entry.item_id)
    state, outcome = ln.review(state, target, target.answer, at + timedelta(days=1))
    assert outcome.xp == 5


def test_a_wrong_review_pays_nothing_and_stays_pending() -> None:
    state = _play(_started(), correct=False)
    entry = ln.pending_reviews(state)[0]
    target = next(s for s in _items() if s.id == entry.item_id)
    state, outcome = ln.review(state, target, other(target.answer), T0 + timedelta(hours=1))
    assert not outcome.correct
    assert outcome.xp == 0
    assert entry.item_id in {r.item_id for r in ln.pending_reviews(state)}
    with pytest.raises(ln.ReviewItemNotFoundError):
        ln.review(state, item("nope"), PHISHING, T0)


def test_review_logging_is_bounded_but_the_next_attempt_is_always_accepted() -> None:
    """Third review: past LOGGED_WRONG_ATTEMPTS a wrong review is counted, not logged, by
    numbered and unnumbered clients alike (an unnumbered one a later day each time), and
    a right one is still accepted, recorded and logged."""
    state = _play(_started(), correct=False).drained()[0]
    target = next(s for s in _items() if s.id == ln.pending_reviews(state)[0].item_id)
    at = T0 + timedelta(hours=1)
    extra = 5
    for n in range(1, ln.LOGGED_WRONG_ATTEMPTS + extra + 1):
        at += timedelta(days=1)
        numbered = n if n % 2 else None
        state, grade = ln.review(state, target, other(target.answer), at, numbered)
        assert (grade.correct, grade.attempt) == (False, n)
    logged = [a.attempt for a in state.outbox.answers]
    assert logged == list(range(1, ln.LOGGED_WRONG_ATTEMPTS + 1))
    assert ln.find_review(state, target.id).attempts == ln.LOGGED_WRONG_ATTEMPTS + extra
    last = ln.LOGGED_WRONG_ATTEMPTS + extra + 1
    state, grade = ln.review(state, target, target.answer, at, last)
    assert (grade.correct, grade.attempt) == (True, last)
    assert [a.attempt for a in state.outbox.answers][-1] == last
    assert target.id not in {r.item_id for r in ln.pending_reviews(state)}


def test_analyses_pay_for_two_a_day_and_count_toward_reporter() -> None:
    state = ln.LearnerState()
    paid = []
    for n in range(5):
        state, award = ln.record_analysis(state, T0 + timedelta(minutes=n))
        paid.append(award.xp_awarded)
        if n == 4:
            assert [a.id for a in award.achievements_earned] == [AchievementId.REPORTER]
    assert paid == [10, 10, 0, 0, 0]
    assert ln.progression(state, T0).today.analysis_xp_left == 0
    assert ln.progression(state, T0 + timedelta(days=1)).today.analysis_xp_left == 2


def test_the_zone_changes_at_most_once_in_24_hours() -> None:
    state = ln.with_time_zone(ln.LearnerState(), "America/New_York", T0)
    assert state.time_zone == "America/New_York"
    same = ln.with_time_zone(state, "Asia/Tokyo", T0 + timedelta(hours=23, minutes=59))
    assert same.time_zone == "America/New_York"
    moved = ln.with_time_zone(state, "Asia/Tokyo", T0 + timedelta(hours=24))
    assert moved.time_zone == "Asia/Tokyo"
    assert ln.with_time_zone(moved, "Asia/Tokyo", T0 + timedelta(hours=25)) == moved


def test_the_streak_follows_the_learners_local_date() -> None:
    """23:50 and 00:10 in New York are two days, though both are the same UTC date."""
    zone = "America/New_York"
    evening = T0.replace(hour=4, minute=50) - timedelta(days=1)  # 23:50 the day before in NY
    state = ln.with_time_zone(ln.LearnerState(), zone, evening - timedelta(days=2))
    state = _play(_started(state, "a", at=evening))
    state, first = ln.close_open_round(state, evening + timedelta(minutes=5))
    after_midnight = evening + timedelta(minutes=20)
    state = _play(_started(state, "b", at=after_midnight))
    state, second = ln.close_open_round(state, after_midnight + timedelta(minutes=5))
    assert first is not None
    assert second is not None
    assert first.summary.streak.days == 1
    assert second.summary.streak.change is StreakChange.EXTENDED
    assert second.summary.streak.days == 2
    assert second.summary.xp.first_round_bonus == 10


def test_a_second_round_the_same_day_earns_no_first_round_bonus() -> None:
    state = _play(_started())
    state, _ = ln.close_open_round(state, T0 + timedelta(minutes=5))
    state = _play(_started(state, "b", at=T0 + timedelta(minutes=10)))
    state, record = ln.close_open_round(state, T0 + timedelta(minutes=15))
    assert record is not None
    assert record.summary.xp.first_round_bonus == 0
    assert record.summary.streak.change is StreakChange.ALREADY_COUNTED


def test_weakest_categories_rank_misses_first_then_unseen_then_mastered() -> None:
    state = ln.LearnerState(
        by_category={
            LOOKALIKE: ln.CategoryTally(seen=10, caught=10),
            URGENCY: ln.CategoryTally(seen=4, caught=0),
        }
    )
    ranked = ln.weakest_categories(state)
    assert ranked[0] is URGENCY
    assert ranked[-1] is LOOKALIKE
    assert set(ranked) == set(EMITTED_CATEGORIES)  # the six request categories included


def test_a_retired_category_is_never_a_weakness_but_its_accuracy_still_reads() -> None:
    """Rounds aim at weak categories and fills target them, so only categories generation
    still teaches rank; a stored tally of a retired one is still reported as accuracy."""
    retired = next(iter(RETIRED_CATEGORIES))
    state = ln.LearnerState(
        by_category={
            retired: ln.CategoryTally(seen=6, caught=0),
            IndicatorCategory.CODE_REQUEST: ln.CategoryTally(seen=3, caught=1),
            IndicatorCategory.CREDENTIAL_REQUEST: ln.CategoryTally(seen=5, caught=5),
        }
    )
    ranked = ln.weakest_categories(state)
    assert retired not in ranked
    assert ranked[0] is IndicatorCategory.CODE_REQUEST
    shown = [a.category for a in ln.progression(state, T0).by_category]
    assert shown == [
        IndicatorCategory.CODE_REQUEST,
        IndicatorCategory.CREDENTIAL_REQUEST,
        retired,
    ]


def test_property_xp_never_decreases_and_equals_what_was_paid() -> None:
    """Random event sequences (answers, repeats, closes, reviews, analyses, zone changes)
    never lower total XP, and total XP is always the sum of every payout reported."""
    zones = ["UTC", "Asia/Kolkata", "America/Los_Angeles", "Pacific/Kiritimati"]
    for seed in range(40):
        rng = Random(seed)
        state = ln.LearnerState()
        paid = 0
        now = T0
        rounds = 0
        for _ in range(120):
            now += timedelta(minutes=rng.choice([1, 5, 31, 300, 1500]))
            before = state.total_xp
            event = rng.random()
            if event < 0.15 or state.open_round is None:
                served = ln.serve(_items(f"r{rounds}-"), set(), set())
                rounds += 1
                state, closed = ln.start(state, served, round_id=f"round-{rounds}", now=now)
                if closed is not None:
                    paid += closed.summary.xp.completion_bonus + closed.summary.xp.first_round_bonus
            elif event < 0.7:
                open_ = state.open_round
                target = rng.choice(open_.round.items).item
                try:
                    state, outcome = ln.answer(
                        state,
                        round_id=open_.round.id,
                        item_id=target.id,
                        verdict=rng.choice(list(Verdict)),
                        now=now,
                    )
                except ln.RoundExpiredError:
                    continue
                paid += outcome.recorded.xp if outcome.new else 0
            elif event < 0.8:
                state, closed = ln.close_open_round(state, now)
                assert closed is not None
                paid += closed.summary.xp.completion_bonus + closed.summary.xp.first_round_bonus
            elif event < 0.9 and ln.pending_reviews(state):
                entry = rng.choice(ln.pending_reviews(state))
                target = item(entry.item_id, answer=rng.choice(list(Verdict)))
                state, reviewed = ln.review(state, target, rng.choice(list(Verdict)), now)
                paid += reviewed.xp
            elif event < 0.95:
                state, award = ln.record_analysis(state, now)
                paid += award.xp_awarded
            else:
                state = ln.with_time_zone(state, rng.choice(zones), now)
            assert state.total_xp >= before
            assert state.total_xp == paid
            # What the service stores after each event: the outbox written and emptied.
            state, _ = state.drained()
            assert ln.LearnerState.model_validate_json(state.model_dump_json()) == state
