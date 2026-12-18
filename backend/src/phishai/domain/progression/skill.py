"""The hidden skill estimate. It only chooses item difficulty and is never shown.

Each channel has an Elo style rating r and an uncertainty u; each tier has a fixed
difficulty rating d. With s the logistic scale (400, as in chess Elo):

    expected success      P = 1 / (1 + 10 ** ((d - r) / s))
    after an answer       r' = r + K (o - P), o = 1 if correct, else 0
    step size             K = K_min + (K_max - K_min) (u - u_min) / (u_max - u_min)
    playing               u' = max(u_min, u * shrink)
    inactivity (days t)   u  = min(u_max, sqrt(u ** 2 + c ** 2 * t)),
                          c ** 2 = (u_max ** 2 - u_min ** 2) / days_to_forget

A new learner starts at u_max, so their first answers move the rating four times as far
as a settled learner's; uncertainty settles over about four rounds in a channel, and
inactivity brings it back (Glicko's rule), fully after six months, when training gains
have faded (Reinheimer et al., SOUPS 2020: retained at four months, gone by six). A
correct answer on a phishing item and one on a legitimate item update the same rating:
the skill is telling them apart.

Difficulty: choose_tier picks the tier whose expected success is closest to the target,
0.80 by default. Wilson et al. (2019, "The Eighty Five Percent Rule for optimal learning")
find learning fastest at about 85 percent accuracy; the earlier proposal of 60 to 75
percent would have learners wrong one time in three, which reads as failure in a short
voluntary round. 0.80 sits in the middle of the 0.75 to 0.85 band, so an estimate that is
off by a few points either way still lands inside it. The mix of phishing and legitimate
items is not the selector's to decide: a round gives each place its channel and, in
advance, one item of each kind, ordered by nearness to the preferred tier across the
channel's places, then draws its kind by a coin (phishai.domain.progression.rounds). So
what a place serves depends on its own kind alone, but not always the nearest item of it:
with two items of each kind left at the preferred tier and plenty one tier away, a round
of 8 serves two at the preferred tier where taking each kind's nearest gave about four.
Assessment forms fix the number of each class and apply the chosen tier to both.

Only fresh answers move the estimate: an item the learner was served before, by scenario or
by template, had its answer revealed by the feedback, so answering it again shows memory,
not skill. A served item left unanswered when its round closed counts as a miss, so
abandoning a round, or skipping the hard items, can never raise the rating.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import Field, model_validator

from phishai.domain.models import ScenarioType
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import TIERS, AnsweredItem
from phishai.domain.progression.rounds import ClosedRound
from phishai.domain.stored import StoredModel, revised


def _default_tier_ratings() -> Mapping[int, float]:
    return MappingProxyType({1: 800.0, 2: 1000.0, 3: 1200.0})


@dataclass(frozen=True, slots=True)
class SkillRules:
    # A new learner (1,000) is expected to get 76 percent of tier 1 items right, 50 percent
    # of tier 2 and 24 percent of tier 3, so everyone starts on tier 1 and moves up as their
    # rating rises; 200 points per tier triples the odds of failure at each step.
    initial_rating: float = 1000.0
    tier_ratings: Mapping[int, float] = field(default_factory=_default_tier_ratings)
    scale: float = 400.0
    max_uncertainty: float = 350.0
    min_uncertainty: float = 60.0
    shrink_per_answer: float = 0.95  # 350 to 60 in 35 answers, about four rounds
    days_to_forget: float = 180.0
    max_k: float = 64.0
    min_k: float = 16.0
    target_success: float = 0.80

    def __post_init__(self) -> None:
        if set(self.tier_ratings) != set(TIERS):
            raise ValueError("skill rules rate every tier")
        ratings = [self.tier_ratings[tier] for tier in TIERS]
        if ratings != sorted(ratings) or len(set(ratings)) != len(ratings):
            raise ValueError("tier ratings rise with the tier")
        if not 0 < self.min_uncertainty < self.max_uncertainty:
            raise ValueError("uncertainty bounds are positive and ordered")
        if not 0 < self.shrink_per_answer < 1:
            raise ValueError("uncertainty shrinks by a factor between 0 and 1")
        if not 0 < self.min_k <= self.max_k:
            raise ValueError("step sizes are positive and ordered")
        if not 0 < self.target_success < 1:
            raise ValueError("the target success rate is a probability")
        if self.scale <= 0 or self.days_to_forget <= 0:
            raise ValueError("the scale and the forgetting time are positive")


DEFAULT_SKILL_RULES = SkillRules()


class ChannelSkill(StoredModel):
    rating: Annotated[float, Field(allow_inf_nan=False)]
    uncertainty: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    last_played_at: Instant | None = None


class SkillEstimate(StoredModel):
    channels: dict[ScenarioType, ChannelSkill]

    @model_validator(mode="after")
    def _every_channel(self) -> Self:
        if set(self.channels) != set(ScenarioType):
            raise ValueError("a skill estimate rates every channel")
        return self


def initial_skill(rules: SkillRules = DEFAULT_SKILL_RULES) -> SkillEstimate:
    start = ChannelSkill(rating=rules.initial_rating, uncertainty=rules.max_uncertainty)
    return SkillEstimate(channels=dict.fromkeys(ScenarioType, start))


def expected_success(rating: float, tier: int, rules: SkillRules = DEFAULT_SKILL_RULES) -> float:
    if tier not in rules.tier_ratings:
        raise ValueError("unknown tier")
    # 1 / (1 + 10 ** x) written with tanh, which saturates instead of overflowing when the
    # rating is far from the tier.
    exponent = (rules.tier_ratings[tier] - rating) / rules.scale * math.log(10)
    return (1 - math.tanh(exponent / 2)) / 2


def as_of(
    skill: ChannelSkill, now: datetime, rules: SkillRules = DEFAULT_SKILL_RULES
) -> ChannelSkill:
    """The channel's estimate at `now`, its uncertainty grown by the time since it was used."""
    if skill.last_played_at is None:
        return skill
    days = max(timedelta(0), utc(now) - skill.last_played_at) / timedelta(days=1)
    growth = (rules.max_uncertainty**2 - rules.min_uncertainty**2) / rules.days_to_forget
    uncertainty = min(rules.max_uncertainty, math.sqrt(skill.uncertainty**2 + growth * days))
    return skill.model_copy(update={"uncertainty": uncertainty})


def step_size(uncertainty: float, rules: SkillRules = DEFAULT_SKILL_RULES) -> float:
    """K for an answer at this uncertainty: max_k when nothing is known, min_k when settled."""
    clamped = min(max(uncertainty, rules.min_uncertainty), rules.max_uncertainty)
    share = (clamped - rules.min_uncertainty) / (rules.max_uncertainty - rules.min_uncertainty)
    return rules.min_k + (rules.max_k - rules.min_k) * share


def record_answer(
    estimate: SkillEstimate,
    answered: AnsweredItem,
    answered_at: datetime,
    rules: SkillRules = DEFAULT_SKILL_RULES,
) -> SkillEstimate:
    """The estimate after one answer; an answer that is not fresh changes nothing."""
    if not answered.fresh:
        return estimate
    channel = answered.item.channel
    skill = as_of(estimate.channels[channel], answered_at, rules)
    expected = expected_success(skill.rating, answered.item.tier, rules)
    outcome = 1.0 if answered.correct else 0.0
    updated = revised(
        skill,
        rating=skill.rating + step_size(skill.uncertainty, rules) * (outcome - expected),
        uncertainty=max(rules.min_uncertainty, skill.uncertainty * rules.shrink_per_answer),
        last_played_at=answered_at,
    )
    return revised(estimate, channels={**estimate.channels, channel: updated})


def record_round(
    estimate: SkillEstimate, closed: ClosedRound, rules: SkillRules = DEFAULT_SKILL_RULES
) -> SkillEstimate:
    """The estimate after a closed round, finished or not: every fresh item in the order
    served, unanswered ones as misses. Apply it once per closed round."""
    for answered in closed.answered:
        estimate = record_answer(estimate, answered, closed.closed_at, rules)
    return estimate


def choose_tier(
    estimate: SkillEstimate, channel: ScenarioType, rules: SkillRules = DEFAULT_SKILL_RULES
) -> int:
    """The tier whose expected success is closest to the target; the easier one on a tie."""
    rating = estimate.channels[channel].rating
    return min(
        TIERS,
        key=lambda tier: (abs(expected_success(rating, tier, rules) - rules.target_success), tier),
    )


def preferred_tiers(
    estimate: SkillEstimate, rules: SkillRules = DEFAULT_SKILL_RULES
) -> dict[ScenarioType, int]:
    """The tier to serve in each channel, for phishai.domain.progression.rounds."""
    return {channel: choose_tier(estimate, channel, rules) for channel in ScenarioType}
