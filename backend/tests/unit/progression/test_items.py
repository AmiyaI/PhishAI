import math

import pytest
from pydantic import ValidationError

from phishai.domain.progression.items import (
    TIERS,
    AnsweredItem,
    ItemUse,
    PoolItem,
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


def _timed(seconds: float) -> AnsweredItem:
    return AnsweredItem(item=item(), fresh=True, verdict=PHISHING, seconds_taken=seconds)


def test_speed_is_never_judged() -> None:
    """A quick expert is not penalised: an instant right answer is simply right."""
    instant = _timed(0.0)
    assert (instant.seconds_taken, instant.correct) == (0.0, True)


@pytest.mark.parametrize("seconds", [-1.0, -0.001, math.nan, math.inf, -math.inf])
def test_negative_and_non_finite_times_are_refused_at_the_boundary(seconds: float) -> None:
    with pytest.raises(ValidationError):
        _timed(seconds)


def test_a_time_comes_exactly_with_a_verdict() -> None:
    with pytest.raises(ValidationError, match="exactly when"):
        AnsweredItem(item=item(), fresh=True, verdict=PHISHING)
    with pytest.raises(ValidationError, match="exactly when"):
        AnsweredItem(item=item(), fresh=True, seconds_taken=3.0)
    with pytest.raises(ValidationError):
        AnsweredItem(item=item())  # type: ignore[call-arg]


def test_answer_properties() -> None:
    assert answered(PHISHING).correct
    assert answered(LEGITIMATE, correct=False).false_alarm
    assert not answered(PHISHING, correct=False).false_alarm
    assert not answered(LEGITIMATE).false_alarm
    unanswered = answered(LEGITIMATE, unanswered=True)
    assert (unanswered.answered, unanswered.correct, unanswered.false_alarm) == (
        False,
        False,
        False,
    )
