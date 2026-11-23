import pytest
from pydantic import ValidationError

from phishai.domain.progression.items import TIERS, PoolItem, tier_for_difficulty

from .factories import LEGITIMATE, PHISHING, answered


@pytest.mark.parametrize(("difficulty", "tier"), [(1, 1), (2, 1), (3, 2), (4, 3), (5, 3)])
def test_scenario_difficulty_folds_into_three_tiers(difficulty: int, tier: int) -> None:
    assert tier_for_difficulty(difficulty) == tier


@pytest.mark.parametrize("difficulty", [0, 6])
def test_difficulty_outside_one_to_five_is_rejected(difficulty: int) -> None:
    with pytest.raises(ValueError, match="between 1 and 5"):
        tier_for_difficulty(difficulty)


def test_tiers_are_one_to_three_and_items_outside_are_rejected() -> None:
    assert TIERS == (1, 2, 3)
    with pytest.raises(ValidationError):
        PoolItem(id="x", channel="email", answer="phishing", tier=4)  # type: ignore[arg-type]


def test_pool_items_use_the_contract_field_names() -> None:
    pool_item = PoolItem.model_validate(
        {"id": "x", "channel": "voice", "answer": "legitimate", "tier": 2, "categories": []}
    )
    assert pool_item.model_dump(mode="json")["answer"] == "legitimate"


def test_answer_properties() -> None:
    assert answered(PHISHING).credited
    assert not answered(PHISHING, too_fast=True).credited
    assert answered(PHISHING, too_fast=True).correct
    assert answered(LEGITIMATE, correct=False).false_alarm
    assert not answered(PHISHING, correct=False).false_alarm
    assert not answered(LEGITIMATE).false_alarm
