from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import IndicatorCategory, ScenarioType
from phishai.domain.profile import (
    MAX_RECENT,
    IndicatorStats,
    LearnerProfile,
    TypeProgress,
    apply_attempt,
    to_progress,
)

POOL = {s.id: s for s in load_demo_pool()}
T0 = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


def test_new_profile_is_empty_for_every_type() -> None:
    profile = LearnerProfile()
    assert profile.version == 0
    assert set(profile.by_type) == set(ScenarioType)
    assert profile.by_type[ScenarioType.EMAIL] == TypeProgress()


def test_profile_rejects_missing_type() -> None:
    with pytest.raises(ValidationError, match="every scenario type"):
        LearnerProfile(by_type={ScenarioType.EMAIL: TypeProgress()})


def test_correct_attempt_updates_totals_streak_type_and_indicators() -> None:
    call = POOL["demo-voice-03"]
    # code_request appears twice, and counts once.
    scenario = call.model_copy(update={"red_flags": (*call.red_flags, call.red_flags[0])})
    profile = apply_attempt(LearnerProfile(), scenario, correct=True, attempted_at=T0)
    assert profile.version == 1
    assert (profile.total_attempts, profile.correct_attempts, profile.current_streak) == (1, 1, 1)
    voice = profile.by_type[ScenarioType.VOICE]
    assert (voice.attempts, voice.correct, voice.window) == (1, 1, (True,))
    assert profile.indicators[IndicatorCategory.CODE_REQUEST] == IndicatorStats(seen=1)
    assert profile.recent[0].scenario_id == scenario.id
    assert profile.recent[0].attempted_at == T0


def test_wrong_attempt_resets_streak_and_counts_misses() -> None:
    profile = apply_attempt(LearnerProfile(), POOL["demo-email-02"], correct=True, attempted_at=T0)
    profile = apply_attempt(profile, POOL["demo-email-01"], correct=False, attempted_at=T0)
    assert profile.current_streak == 0
    assert profile.correct_attempts == 1
    assert profile.indicators[IndicatorCategory.URGENCY_OR_THREAT] == IndicatorStats(
        seen=2, missed=1
    )
    assert profile.indicators[IndicatorCategory.SUSPICIOUS_LINK] == IndicatorStats(seen=1, missed=1)


def test_legitimate_scenarios_touch_no_indicators() -> None:
    profile = apply_attempt(LearnerProfile(), POOL["demo-web-03"], correct=False, attempted_at=T0)
    assert profile.indicators == {}
    assert profile.by_type[ScenarioType.WEB].attempts == 1


def test_recent_is_newest_first_and_capped() -> None:
    profile = LearnerProfile()
    for i in range(MAX_RECENT + 3):
        profile = apply_attempt(
            profile, POOL["demo-web-01"], correct=True, attempted_at=T0 + timedelta(minutes=i)
        )
    assert len(profile.recent) == MAX_RECENT
    assert profile.recent[0].attempted_at > profile.recent[-1].attempted_at


def test_type_difficulty_follows_recent_accuracy() -> None:
    profile = LearnerProfile()
    for _ in range(5):
        profile = apply_attempt(profile, POOL["demo-email-01"], correct=True, attempted_at=T0)
    assert profile.by_type[ScenarioType.EMAIL].difficulty == 2
    assert profile.by_type[ScenarioType.VOICE].difficulty == 1


def test_progress_orders_weakest_indicators_by_misses_then_rate() -> None:
    profile = LearnerProfile(
        indicators={
            IndicatorCategory.SUSPICIOUS_LINK: IndicatorStats(seen=10, missed=3),
            IndicatorCategory.URGENCY_OR_THREAT: IndicatorStats(seen=4, missed=3),
            IndicatorCategory.IMPERSONATION: IndicatorStats(seen=5, missed=5),
            IndicatorCategory.LOOKALIKE_DOMAIN: IndicatorStats(seen=6, missed=0),
        }
    )
    weakest = to_progress(profile).weakest_indicators
    assert [w.category for w in weakest] == [
        IndicatorCategory.IMPERSONATION,
        IndicatorCategory.URGENCY_OR_THREAT,
        IndicatorCategory.SUSPICIOUS_LINK,
    ]


def test_progress_no_longer_lists_a_retired_category_but_keeps_its_counts() -> None:
    grammar = IndicatorCategory.POOR_GRAMMAR_OR_FORMATTING
    profile = LearnerProfile(
        indicators={
            grammar: IndicatorStats(seen=9, missed=9),
            IndicatorCategory.SUSPICIOUS_LINK: IndicatorStats(seen=4, missed=1),
        }
    )
    weakest = to_progress(profile).weakest_indicators
    assert [w.category for w in weakest] == [IndicatorCategory.SUSPICIOUS_LINK]
    assert profile.indicators[grammar] == IndicatorStats(seen=9, missed=9)
    # Stored statistics carrying it still read.
    assert LearnerProfile.model_validate(profile.model_dump()).indicators[grammar].missed == 9


def test_progress_serializes_to_contract_shape() -> None:
    profile = apply_attempt(LearnerProfile(), POOL["demo-email-01"], correct=False, attempted_at=T0)
    body = to_progress(profile).model_dump(mode="json")
    assert body["totalAttempts"] == 1
    assert body["byType"]["email"] == {"attempts": 1, "correct": 0, "difficulty": 1}
    assert body["recent"][0] == {
        "scenarioId": "demo-email-01",
        "type": "email",
        "correct": False,
        "attemptedAt": "2026-11-23T12:00:00Z",
    }
    assert body["weakestIndicators"][0]["missed"] == 1


def test_naive_timestamps_are_rejected() -> None:
    with pytest.raises(ValidationError):
        apply_attempt(
            LearnerProfile(),
            POOL["demo-email-01"],
            correct=True,
            attempted_at=datetime(2026, 1, 1),  # noqa: DTZ001
        )
