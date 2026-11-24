import math

import pytest
from pydantic import ValidationError

from phishai.domain.progression.items import (
    TIERS,
    AnsweredItem,
    AnswerTimeRules,
    ItemUse,
    PoolItem,
    required_answer_seconds,
    tier_for_difficulty,
)

from .factories import LEGITIMATE, PHISHING, answered, item


@pytest.mark.parametrize(("difficulty", "tier"), [(1, 1), (2, 1), (3, 2), (4, 3), (5, 3)])
def test_scenario_difficulty_folds_into_three_tiers(difficulty: int, tier: int) -> None:
    assert tier_for_difficulty(difficulty) == tier


@pytest.mark.parametrize("difficulty", [0, 6])
def test_difficulty_outside_one_to_five_is_rejected(difficulty: int) -> None:
    with pytest.raises(ValueError, match="between 1 and 5"):
        tier_for_difficulty(difficulty)


def test_tiers_are_one_to_three_and_items_outside_are_rejected() -> None:
    assert TIERS == (1, 2, 3)
    for tier in (0, 4):
        with pytest.raises(ValidationError):
            PoolItem.model_validate(
                {
                    "id": "x",
                    "templateId": "t",
                    "channel": "email",
                    "answer": "phishing",
                    "tier": tier,
                }
            )


def test_pool_items_use_the_contract_field_names_and_default_to_practice() -> None:
    pool_item = PoolItem.model_validate(
        {"id": "x", "templateId": "t", "channel": "voice", "answer": "legitimate", "tier": 2}
    )
    dumped = pool_item.model_dump(mode="json")
    assert dumped["templateId"] == "t"
    assert dumped["use"] == "practice"
    assert pool_item.use is ItemUse.PRACTICE
    with pytest.raises(ValidationError):
        PoolItem.model_validate({"id": "x", "channel": "voice", "answer": "phishing", "tier": 1})


@pytest.mark.parametrize(
    ("chars", "seconds"),
    [(0, 2.0), (150, 2.0), (200, 2.0), (201, 2.01), (450, 4.5), (800, 8.0), (2800, 8.0)],
)
def test_required_answer_time_follows_length_between_floor_and_ceiling(
    chars: int, seconds: float
) -> None:
    assert required_answer_seconds(chars) == pytest.approx(seconds)


def test_the_reading_rules_are_parameters_and_validated() -> None:
    assert required_answer_seconds(100, AnswerTimeRules(chars_per_second=25)) == 4.0
    with pytest.raises(ValueError, match="content length"):
        required_answer_seconds(-1)
    for changes in ({"floor_seconds": 0.0}, {"floor_seconds": 9.0}):
        with pytest.raises(ValueError, match="floor"):
            AnswerTimeRules(**changes)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="reading speed"):
        AnswerTimeRules(chars_per_second=0)


def _timed(seconds: float, chars: int = 450) -> AnsweredItem:
    return AnsweredItem(
        item=item(), fresh=True, content_chars=chars, verdict=PHISHING, seconds_taken=seconds
    )


def test_the_required_time_itself_is_plausible() -> None:
    assert not _timed(4.5).too_fast
    assert _timed(4.49).too_fast
    assert _timed(4.49).correct
    assert not _timed(4.49).credited
    assert _timed(2.0, chars=200).credited  # 2 seconds exactly is the floor
    assert _timed(1.99, chars=200).too_fast


@pytest.mark.parametrize("seconds", [-1.0, -0.001, math.nan, math.inf, -math.inf])
def test_negative_and_non_finite_times_are_refused_at_the_boundary(seconds: float) -> None:
    with pytest.raises(ValidationError):
        _timed(seconds)


def test_a_time_comes_exactly_with_a_verdict() -> None:
    with pytest.raises(ValidationError, match="exactly when"):
        AnsweredItem(item=item(), fresh=True, content_chars=10, verdict=PHISHING)
    with pytest.raises(ValidationError, match="exactly when"):
        AnsweredItem(item=item(), fresh=True, content_chars=10, seconds_taken=3.0)
    with pytest.raises(ValidationError):
        AnsweredItem(item=item(), content_chars=10)  # type: ignore[call-arg]


def test_answer_properties() -> None:
    assert answered(PHISHING).credited
    assert not answered(PHISHING, too_fast=True).credited
    assert answered(PHISHING, too_fast=True).correct
    assert answered(LEGITIMATE, correct=False).false_alarm
    assert not answered(PHISHING, correct=False).false_alarm
    assert not answered(LEGITIMATE).false_alarm
    unanswered = answered(LEGITIMATE, unanswered=True)
    assert (unanswered.answered, unanswered.correct, unanswered.credited) == (False, False, False)
    assert (unanswered.too_fast, unanswered.false_alarm) == (False, False)


@pytest.mark.parametrize(
    "rules",
    [
        AnswerTimeRules(chars_per_second=1),
        AnswerTimeRules(floor_seconds=0.5, ceiling_seconds=0.5),
    ],
)
def test_the_reading_rules_accept_their_edge_values(rules: AnswerTimeRules) -> None:
    assert required_answer_seconds(0, rules) == rules.floor_seconds


def test_an_instant_answer_is_a_valid_time_that_is_too_fast() -> None:
    instant = _timed(0.0)
    assert instant.seconds_taken == 0.0
    assert instant.too_fast
    assert _timed(0.5).seconds_taken == 0.5
