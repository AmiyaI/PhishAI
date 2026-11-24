"""Which red flag categories a new response may carry, pinned literally.

A category joins EMITTED_CATEGORIES in a later release than the one that adds it to the
contract (docs/architecture.md, Deploys and versions). Widening the set is a release
decision, so these tests compare against a written list, never against the set itself,
and check every place that hands categories to the model.
"""

from typing import Any

from phishai.domain.analysis import analysis_schema
from phishai.domain.generation import TYPE_INDICATORS, generation_schema
from phishai.domain.models import EMITTED_CATEGORIES, IndicatorCategory, ScenarioType

# Written out on purpose: change it only in the release that starts emitting a category.
RELEASED = [
    "lookalike_domain",
    "suspicious_link",
    "urgency_or_threat",
    "credential_request",
    "payment_or_gift_card_request",
    "sender_mismatch",
    "impersonation",
    "unexpected_attachment",
    "too_good_to_be_true",
    "poor_grammar_or_formatting",
]
# Added to the contract in 1.5.0 and not emitted before the release after it.
NOT_YET_EMITTED = {
    "code_request",
    "money_transfer_request",
    "remote_access_request",
    "personal_information_request",
    "callback_request",
    "secrecy_request",
}


def _category_enum(item_schema: dict[str, Any]) -> list[str]:
    enum: list[str] = item_schema["properties"]["category"]["enum"]
    return enum


def test_the_emitted_set_is_the_released_list() -> None:
    assert [c.value for c in EMITTED_CATEGORIES] == RELEASED
    assert not NOT_YET_EMITTED & {c.value for c in EMITTED_CATEGORIES}
    # The contract already names them, so a stored or newer response can carry them.
    assert {c.value for c in IndicatorCategory} >= NOT_YET_EMITTED


def test_generation_offers_only_released_categories() -> None:
    for scenario_type in ScenarioType:
        items = generation_schema(scenario_type)["properties"]["redFlags"]["items"]
        assert _category_enum(items) == RELEASED, scenario_type


def test_the_analyzer_offers_only_released_categories() -> None:
    items = analysis_schema()["properties"]["indicators"]["items"]
    assert _category_enum(items) == RELEASED


def test_targets_are_only_released_categories() -> None:
    for scenario_type, categories in TYPE_INDICATORS.items():
        assert categories, scenario_type
        assert {c.value for c in categories} <= set(RELEASED), scenario_type
