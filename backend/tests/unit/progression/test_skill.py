from datetime import UTC, datetime, timedelta
from random import Random

import pytest
from pydantic import ValidationError

from phishai.domain.models import ScenarioType
from phishai.domain.progression.items import AnsweredItem
from phishai.domain.progression.skill import (
    DEFAULT_SKILL_RULES,
    ChannelSkill,
    SkillEstimate,
    SkillRules,
    as_of,
    choose_tier,
    expected_success,
    initial_skill,
    preferred_tiers,
    record_answer,
    record_round,
    step_size,
)

from .factories import LEGITIMATE, PHISHING, answered, answers_of, closed

R = DEFAULT_SKILL_RULES
T0 = datetime(2026, 11, 23, 12, tzinfo=UTC)
EMAIL = ScenarioType.EMAIL


def rated(rating: float, uncertainty: float = 60.0) -> SkillEstimate:
    skill = ChannelSkill(rating=rating, uncertainty=uncertainty, last_played_at=T0)
    return SkillEstimate(channels=dict.fromkeys(ScenarioType, skill))


def test_a_new_learner_starts_uncertain_on_the_easiest_tier() -> None:
    estimate = initial_skill()
    for channel in ScenarioType:
        skill = estimate.channels[channel]
        assert (skill.rating, skill.uncertainty, skill.last_played_at) == (1000.0, 350.0, None)
        assert choose_tier(estimate, channel) == 1


@pytest.mark.parametrize(("tier", "p"), [(1, 0.760), (2, 0.5), (3, 0.240)])
def test_expected_success_of_a_new_learner(tier: int, p: float) -> None:
    assert expected_success(1000, tier) == pytest.approx(p, abs=0.001)


@pytest.mark.parametrize(
    ("rating", "tier"), [(600, 1), (1158, 1), (1159, 2), (1358, 2), (1359, 3), (2000, 3)]
)
def test_the_tier_closest_to_eighty_percent_is_chosen(rating: float, tier: int) -> None:
    assert choose_tier(rated(rating), EMAIL) == tier


def test_the_target_is_a_parameter() -> None:
    hard = SkillRules(target_success=0.5)
    assert choose_tier(rated(1000), EMAIL, hard) == 2


@pytest.mark.parametrize("rating", [-1e6, 1e6])
def test_a_tie_goes_to_the_easier_tier(rating: float) -> None:
    """Far from every tier, all three expected successes are 0 (or 1), so all three tiers
    are equally far from the target: the easiest is chosen."""
    distances = {abs(expected_success(rating, tier) - 0.8) for tier in (1, 2, 3)}
    assert len(distances) == 1
    assert choose_tier(rated(rating), EMAIL) == 1


def test_preferred_tiers_are_per_channel() -> None:
    estimate = rated(1000).model_copy(
        update={
            "channels": {
                **rated(1000).channels,
                ScenarioType.WEB: ChannelSkill(rating=1500, uncertainty=60),
            }
        }
    )
    assert preferred_tiers(estimate) == {
        ScenarioType.EMAIL: 1,
        ScenarioType.VOICE: 1,
        ScenarioType.WEB: 3,
    }


def test_a_correct_answer_raises_the_rating_and_a_miss_lowers_it() -> None:
    start = initial_skill()
    up = record_answer(start, answered(PHISHING), T0).channels[EMAIL]
    down = record_answer(start, answered(LEGITIMATE, correct=False), T0).channels[EMAIL]
    # K is 64 for a new learner; expected success on tier 1 is 0.76.
    assert up.rating == pytest.approx(1000 + 64 * (1 - 0.7597), abs=0.01)
    assert down.rating == pytest.approx(1000 - 64 * 0.7597, abs=0.01)
    assert up.uncertainty == down.uncertainty == pytest.approx(350 * 0.95)
    assert up.last_played_at == T0


def test_a_too_fast_answer_counts_as_not_credited() -> None:
    update = record_answer(initial_skill(), answered(PHISHING, too_fast=True), T0)
    assert update.channels[EMAIL].rating < 1000


def test_an_item_seen_before_moves_nothing() -> None:
    """Review: the same tier 1 item answered correctly 40 times used to lift the rating
    from 1,000 to 1,190 and the tier to 2. Only its first, fresh, answer counts now."""
    once = record_answer(initial_skill(), answered(PHISHING), T0)
    estimate = once
    for n in range(40):
        estimate = record_answer(
            estimate, answered(PHISHING, fresh=False), T0 + timedelta(minutes=n)
        )
    assert estimate == once
    assert round(estimate.channels[EMAIL].rating, 2) == 1015.38
    assert choose_tier(estimate, EMAIL) == 1


def test_unanswered_items_of_a_closed_round_count_as_misses() -> None:
    """Abandoning a round, or skipping its hard items, can only lower the rating."""
    hard_skipped = [
        *answers_of([True] * 4, [True] * 2),
        answered(LEGITIMATE, tier=3, unanswered=True, item_id="hard1"),
        answered(PHISHING, tier=3, unanswered=True, item_id="hard2"),
    ]
    skipped = record_round(initial_skill(), closed(hard_skipped)).channels[EMAIL]
    easy_only = record_round(initial_skill(), closed(answers_of([True] * 4, [True] * 2))).channels[
        EMAIL
    ]
    assert skipped.rating < easy_only.rating
    assert round(easy_only.rating - skipped.rating, 1) == 29.9  # two misses at tier 3
    assert skipped.last_played_at == T0


def test_only_the_answered_channel_moves() -> None:
    update = record_answer(initial_skill(), answered(PHISHING, channel=ScenarioType.VOICE), T0)
    assert update.channels[EMAIL] == initial_skill().channels[EMAIL]
    assert update.channels[ScenarioType.VOICE].rating > 1000


def test_new_learners_take_larger_steps() -> None:
    assert step_size(350) == 64
    assert step_size(60) == 16
    assert step_size(205) == pytest.approx(40)
    assert step_size(10) == 16
    assert step_size(900) == 64


def test_uncertainty_settles_within_about_four_rounds() -> None:
    estimate = initial_skill()
    for n in range(35):
        estimate = record_answer(estimate, answered(PHISHING), T0 + timedelta(minutes=n))
    assert estimate.channels[EMAIL].uncertainty == 60


def test_inactivity_grows_uncertainty_back_to_the_maximum_in_six_months() -> None:
    settled = ChannelSkill(rating=1200, uncertainty=60, last_played_at=T0)
    month = as_of(settled, T0 + timedelta(days=30)).uncertainty
    assert 60 < month < 350
    assert as_of(settled, T0 + timedelta(days=180)).uncertainty == pytest.approx(350)
    assert as_of(settled, T0 + timedelta(days=400)).uncertainty == 350
    assert as_of(settled, T0 - timedelta(days=1)).uncertainty == 60  # clock skew: no change
    assert as_of(settled, T0 + timedelta(days=30)).rating == 1200
    unplayed = ChannelSkill(rating=1000, uncertainty=350)
    assert as_of(unplayed, T0) == unplayed


def test_a_returning_learner_moves_faster_again() -> None:
    settled = rated(1200)
    soon = record_answer(settled, answered(PHISHING, tier=2), T0 + timedelta(hours=1))
    later = record_answer(settled, answered(PHISHING, tier=2), T0 + timedelta(days=120))
    assert later.channels[EMAIL].rating - 1200 > soon.channels[EMAIL].rating - 1200


def test_the_estimate_finds_a_learners_true_skill() -> None:
    """A simulated learner of fixed true skill is drawn to the tier near 80 percent."""
    for true_rating, tier in [(900, 1), (1250, 2), (1500, 3)]:
        rng = Random(true_rating)
        estimate = initial_skill()
        for n in range(400):
            chosen = choose_tier(estimate, EMAIL)
            correct = rng.random() < expected_success(true_rating, chosen)
            verdict = PHISHING if n % 2 else LEGITIMATE
            estimate = record_answer(
                estimate,
                answered(verdict, correct=correct, tier=chosen),
                T0 + timedelta(minutes=n),
            )
        assert abs(estimate.channels[EMAIL].rating - true_rating) < 150
        assert choose_tier(estimate, EMAIL) == tier


def test_update_invariants_over_random_answers() -> None:
    rng = Random(9)
    estimate = initial_skill()
    instant = T0
    for _ in range(2000):
        item_answer = answered(
            rng.choice([PHISHING, LEGITIMATE]),
            correct=rng.random() < 0.7,
            tier=rng.randint(1, 3),
            channel=rng.choice(list(ScenarioType)),
        )
        instant += timedelta(hours=rng.randint(0, 24 * 20))
        before = as_of(estimate.channels[item_answer.item.channel], instant)
        estimate = record_answer(estimate, item_answer, instant)
        after = estimate.channels[item_answer.item.channel]
        delta = after.rating - before.rating
        assert (delta > 0) == item_answer.credited
        assert abs(delta) <= step_size(before.uncertainty)
        assert R.min_uncertainty <= after.uncertainty <= before.uncertainty
        assert 1 <= choose_tier(estimate, item_answer.item.channel) <= 3


def _record(estimate: SkillEstimate, item_answer: AnsweredItem) -> SkillEstimate:
    return record_answer(estimate, item_answer, T0)


def test_the_same_inputs_give_the_same_estimate() -> None:
    first = _record(initial_skill(), answered(PHISHING, tier=2))
    assert first == _record(initial_skill(), answered(PHISHING, tier=2))
    assert SkillEstimate.model_validate(first.model_dump(mode="json")) == first


def test_inputs_and_rules_are_validated() -> None:
    with pytest.raises(ValueError, match="unknown tier"):
        expected_success(1000, 4)
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            ChannelSkill(rating=bad, uncertainty=60)
        with pytest.raises(ValidationError):
            ChannelSkill(rating=1000, uncertainty=bad)
    with pytest.raises(ValidationError, match="every channel"):
        SkillEstimate(channels={EMAIL: ChannelSkill(rating=1000, uncertainty=350)})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tier_ratings": {1: 800.0, 2: 1000.0}}, "every tier"),
        ({"tier_ratings": {1: 800.0, 2: 800.0, 3: 1200.0}}, "rise"),
        ({"min_uncertainty": 400.0}, "uncertainty bounds"),
        ({"shrink_per_answer": 1.0}, "shrinks"),
        ({"min_k": 80.0}, "step sizes"),
        ({"target_success": 1.0}, "probability"),
        ({"scale": 0.0}, "positive"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        SkillRules(**changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"min_uncertainty": 0.0}, "uncertainty bounds"),
        ({"min_uncertainty": 350.0}, "uncertainty bounds"),
        ({"shrink_per_answer": 0.0}, "shrinks"),
        ({"min_k": 0.0}, "step sizes"),
        ({"target_success": 0.0}, "probability"),
        ({"days_to_forget": 0.0}, "positive"),
    ],
)
def test_rules_reject_their_edge_values(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        SkillRules(**changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "changes",
    [
        {"min_uncertainty": 0.5},
        {"min_k": 0.5},
        {"min_k": 64.0},  # equal step sizes: no extra weight for new learners
        {"scale": 0.5},
        {"days_to_forget": 0.5},
    ],
)
def test_rules_accept_their_edge_values(changes: dict[str, object]) -> None:
    assert SkillRules(**changes).max_k == 64.0  # type: ignore[arg-type]


def test_any_positive_uncertainty_is_valid() -> None:
    assert ChannelSkill(rating=1000, uncertainty=0.5).uncertainty == 0.5
