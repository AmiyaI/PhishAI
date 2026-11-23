from collections.abc import Iterable
from random import Random

import pytest

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.achievements import (
    ACHIEVEMENTS,
    CRITERIA,
    MASTERY,
    AchievementId,
    AchievementRules,
    AchievementStats,
    award,
    is_mastered,
    record_analysis,
    record_answer,
    record_certificate,
    record_round,
    record_streak,
)
from phishai.domain.progression.items import AnsweredItem

from .factories import LEGITIMATE, PHISHING, answered, round_of

A = AchievementId
C = IndicatorCategory


def apply(stats: AchievementStats, answers: Iterable[AnsweredItem]) -> AchievementStats:
    for answer in answers:
        stats = record_answer(stats, answer)
    return stats


def earned_now(stats: AchievementStats) -> set[AchievementId]:
    return {a.id for a in award(stats).new}


def catches(category: IndicatorCategory, outcomes: Iterable[bool]) -> list[AnsweredItem]:
    return [answered(PHISHING, correct=c, categories=(category,)) for c in outcomes]


def clears(outcomes: Iterable[bool], *, tier: int = 1) -> list[AnsweredItem]:
    return [answered(LEGITIMATE, correct=c, tier=tier) for c in outcomes]


# The catalogue


def test_the_approved_fifteen_in_order() -> None:
    assert [a.name for a in ACHIEVEMENTS] == [
        "First catch",
        "Clean round",
        "Steady",
        "Week",
        "Month",
        "Level head",
        "No overreach",
        "Triple channel",
        "Domain eye",
        "Cool under pressure",
        "Credential guard",
        "Sender check",
        "Comeback",
        "Reporter",
        "Certified",
    ]
    assert [a.id for a in ACHIEVEMENTS] == list(AchievementId)


def test_copy_is_sentence_case_without_exclamation_marks() -> None:
    for achievement in ACHIEVEMENTS:
        for text in (achievement.name, achievement.criterion):
            assert "!" not in text
            assert text[0].isupper()
        words = achievement.name.split()
        assert all(w.islower() for w in words[1:]), achievement.name
        assert achievement.criterion.endswith(".")


def test_every_achievement_has_a_criterion() -> None:
    assert list(CRITERIA) == list(AchievementId)


def test_only_comeback_is_hidden() -> None:
    assert [a.id for a in ACHIEVEMENTS if a.hidden] == [A.COMEBACK]


def test_mastery_achievements_cover_four_categories() -> None:
    assert dict(MASTERY) == {
        A.DOMAIN_EYE: C.LOOKALIKE_DOMAIN,
        A.COOL_UNDER_PRESSURE: C.URGENCY_OR_THREAT,
        A.CREDENTIAL_GUARD: C.CREDENTIAL_REQUEST,
        A.SENDER_CHECK: C.SENDER_MISMATCH,
    }


# Each criterion


def test_first_catch_needs_a_credited_phishing_call() -> None:
    assert earned_now(record_answer(AchievementStats(), answered(LEGITIMATE))) == set()
    fast = record_answer(AchievementStats(), answered(PHISHING, too_fast=True))
    assert earned_now(fast) == set()
    assert earned_now(record_answer(AchievementStats(), answered(PHISHING))) == {A.FIRST_CATCH}


def test_clean_round_needs_a_full_round_all_right() -> None:
    full = round_of((True,) * 4, (True,) * 4)
    assert earned_now(record_round(AchievementStats(), full)) >= {A.CLEAN_ROUND}
    short = round_of((True,) * 3, (True,) * 4)
    assert A.CLEAN_ROUND not in earned_now(record_round(AchievementStats(), short))
    one_miss = round_of((True,) * 4, (True, True, True, False))
    assert A.CLEAN_ROUND not in earned_now(record_round(AchievementStats(), one_miss))


def test_no_overreach_needs_three_legitimate_no_false_alarm_and_most_phishing() -> None:
    def earns(phishing: tuple[bool, ...], legitimate: tuple[bool, ...]) -> bool:
        stats = record_round(AchievementStats(), round_of(phishing, legitimate))
        return A.NO_OVERREACH in earned_now(stats)

    assert earns((True, True, True, False, False), (True, True, True))
    assert not earns((True, True, False, False, False), (True, True, True))  # always legitimate
    assert not earns((True,) * 6, (True, True))  # too few legitimate
    assert not earns((True,) * 4, (True, True, True, False))  # one false alarm


@pytest.mark.parametrize(("days", "earned"), [(2, set()), (3, {A.STEADY}), (7, {A.STEADY, A.WEEK})])
def test_streak_achievements(days: int, earned: set[AchievementId]) -> None:
    assert earned_now(record_streak(AchievementStats(), days)) == earned


def test_a_reset_streak_keeps_the_longest() -> None:
    stats = record_streak(record_streak(AchievementStats(), 30), 1)
    assert stats.longest_streak == 30
    assert earned_now(stats) == {A.STEADY, A.WEEK, A.MONTH}


def test_level_head_needs_five_hard_legitimate_in_a_row() -> None:
    stats = apply(AchievementStats(), clears([True] * 4, tier=3))
    assert A.LEVEL_HEAD not in earned_now(stats)
    # Easier items in between neither count nor break the run.
    stats = apply(stats, [*clears([True], tier=2), answered(PHISHING, correct=False)])
    assert A.LEVEL_HEAD not in earned_now(stats)
    stats = apply(stats, clears([True], tier=3))
    assert A.LEVEL_HEAD in earned_now(stats)


def test_a_hard_legitimate_miss_breaks_the_run() -> None:
    stats = apply(AchievementStats(), clears([True, True, True, False, True, True], tier=3))
    assert (stats.hard_legitimate_run, stats.best_hard_legitimate_run) == (2, 3)


def test_triple_channel_needs_five_correct_in_each_channel() -> None:
    stats = AchievementStats()
    for channel in (ScenarioType.EMAIL, ScenarioType.VOICE):
        stats = apply(stats, [answered(LEGITIMATE, channel=channel)] * 5)
    stats = apply(stats, [answered(PHISHING, channel=ScenarioType.WEB)] * 4)
    assert A.TRIPLE_CHANNEL not in earned_now(stats)
    stats = apply(stats, [answered(PHISHING, channel=ScenarioType.WEB, correct=False)])
    assert A.TRIPLE_CHANNEL not in earned_now(stats)
    stats = apply(stats, [answered(LEGITIMATE, channel=ScenarioType.WEB)])
    assert A.TRIPLE_CHANNEL in earned_now(stats)


def test_reporter_and_certified() -> None:
    stats = AchievementStats()
    for _ in range(4):
        stats = record_analysis(stats)
    assert A.REPORTER not in earned_now(stats)
    assert A.REPORTER in earned_now(record_analysis(stats))
    assert earned_now(record_certificate(AchievementStats())) == {A.CERTIFIED}


# Mastery


def test_mastery_needs_both_the_category_and_legitimate_bars() -> None:
    cleared = apply(AchievementStats(), clears([True] * 8))
    stats = apply(cleared, catches(C.LOOKALIKE_DOMAIN, [True] * 7))
    assert not is_mastered(stats, C.LOOKALIKE_DOMAIN)  # 7 answers: below the sample
    stats = apply(stats, catches(C.LOOKALIKE_DOMAIN, [True]))
    assert is_mastered(stats, C.LOOKALIKE_DOMAIN)
    assert A.DOMAIN_EYE in earned_now(stats)
    caught_only = apply(AchievementStats(), catches(C.LOOKALIKE_DOMAIN, [True] * 10))
    assert not is_mastered(caught_only, C.LOOKALIKE_DOMAIN)


def test_always_answering_phishing_never_masters_a_category() -> None:
    stats = AchievementStats()
    for category in MASTERY.values():
        stats = apply(stats, catches(category, [True] * 10))
    stats = apply(stats, clears([False] * 10))  # every legitimate item flagged
    assert not any(is_mastered(stats, c) for c in MASTERY.values())
    assert earned_now(stats) == {A.FIRST_CATCH}


@pytest.mark.parametrize(
    ("outcomes", "mastered"),
    [
        ([True] * 9 + [False], True),  # 9 of 10
        ([True] * 8 + [False] * 2, False),  # 8 of 10
        ([False] + [True] * 10, True),  # the old miss has left the window
        ([True] * 8 + [False], False),  # 8 of 9 is below 90 percent
    ],
)
def test_the_category_window_is_the_last_ten(outcomes: list[bool], mastered: bool) -> None:
    stats = apply(
        apply(AchievementStats(), clears([True] * 10)), catches(C.SENDER_MISMATCH, outcomes)
    )
    assert len(stats.category_windows[C.SENDER_MISMATCH]) == min(10, len(outcomes))
    assert is_mastered(stats, C.SENDER_MISMATCH) is mastered


def test_an_item_with_several_categories_counts_once_for_each() -> None:
    both = answered(
        PHISHING, categories=(C.URGENCY_OR_THREAT, C.URGENCY_OR_THREAT, C.CREDENTIAL_REQUEST)
    )
    stats = record_answer(AchievementStats(), both)
    assert stats.category_windows == {C.URGENCY_OR_THREAT: (True,), C.CREDENTIAL_REQUEST: (True,)}


def test_legitimate_items_do_not_touch_category_windows() -> None:
    stats = record_answer(
        AchievementStats(), answered(LEGITIMATE, categories=(C.URGENCY_OR_THREAT,))
    )
    assert stats.category_windows == {}
    assert stats.legitimate_window == (True,)


def test_comeback_needs_mastery_of_a_category_that_was_weak() -> None:
    stats = apply(AchievementStats(), clears([True] * 10))
    stats = apply(stats, catches(C.SUSPICIOUS_LINK, [False, False, True, False, True]))
    assert stats.once_weak == (C.SUSPICIOUS_LINK,)
    stats = award(stats).stats
    stats = apply(stats, catches(C.SUSPICIOUS_LINK, [True] * 9))
    assert earned_now(stats) == {A.COMEBACK}  # suspicious links have no badge of their own


def test_a_category_strong_from_the_start_is_no_comeback() -> None:
    stats = apply(
        apply(AchievementStats(), clears([True] * 10)), catches(C.LOOKALIKE_DOMAIN, [True] * 10)
    )
    assert stats.once_weak == ()
    assert A.COMEBACK not in earned_now(stats)


# Awarding


def test_awarding_is_idempotent() -> None:
    stats = record_streak(record_answer(AchievementStats(), answered(PHISHING)), 7)
    first = award(stats)
    assert [a.id for a in first.new] == [A.FIRST_CATCH, A.STEADY, A.WEEK]
    assert first.stats.earned == (A.FIRST_CATCH, A.STEADY, A.WEEK)
    again = award(first.stats)
    assert again.new == ()
    assert again.stats == first.stats


def test_earned_achievements_stay_earned_when_the_criterion_lapses() -> None:
    stats = apply(AchievementStats(), clears([True] * 10))
    stats = award(apply(stats, catches(C.CREDENTIAL_REQUEST, [True] * 10))).stats
    assert A.CREDENTIAL_GUARD in stats.earned
    lapsed = apply(stats, catches(C.CREDENTIAL_REQUEST, [False] * 5))
    assert award(lapsed).new == ()
    assert A.CREDENTIAL_GUARD in award(lapsed).stats.earned


def test_stats_round_trip_through_json() -> None:
    stats = award(apply(AchievementStats(), catches(C.LOOKALIKE_DOMAIN, [True, False]))).stats
    assert AchievementStats.model_validate(stats.model_dump(mode="json")) == stats


@pytest.mark.parametrize(
    "changes",
    [{"mastery_min_answers": 11}, {"mastery_min_answers": 0}, {"weak_min_answers": 11}],
)
def test_rules_are_validated(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="minimum sample"):
        AchievementRules(**changes)  # type: ignore[arg-type]


def test_award_invariants_over_random_play() -> None:
    """Each achievement is awarded at most once, earned ones stay, and replaying the award
    on its own result never earns more."""
    rng = Random(4)
    for _ in range(60):
        stats = AchievementStats()
        seen: list[AchievementId] = []
        for _ in range(rng.randint(20, 300)):
            event = rng.random()
            if event < 0.85:
                answer = answered(
                    rng.choice(list(Verdict)),
                    correct=rng.random() < 0.8,
                    tier=rng.randint(1, 3),
                    channel=rng.choice(list(ScenarioType)),
                    categories=tuple(rng.sample(list(IndicatorCategory), rng.randint(0, 2))),
                    too_fast=rng.random() < 0.05,
                )
                stats = record_answer(stats, answer)
            elif event < 0.93:
                stats = record_streak(stats, rng.randint(0, 40))
            elif event < 0.98:
                stats = record_analysis(stats)
            else:
                stats = record_certificate(stats)
            result = award(stats)
            seen += [a.id for a in result.new]
            assert set(stats.earned) <= set(result.stats.earned)
            assert award(result.stats).new == ()
            stats = result.stats
        assert len(seen) == len(set(seen))
        assert set(seen) == set(stats.earned)
