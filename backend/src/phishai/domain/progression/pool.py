"""The shared scenario pool: what a pool item is made of, and what to generate next.

Scenarios are generated once and served to many learners (approved by the owner on
2026-11-23), so a round of 8 items costs no model call when the pool already holds 8 the
learner has never been served. The pool grows only when a learner's next round needs it:
one model call per request (`addPracticePoolItem`), counted against the same daily `model`
quotas as generation and analysis, and refused before anything is counted when the pool
already holds a full round for that learner.

What is generated is decided here, in code, from the pool and the learner, never by the
client:
- the class (phishing or legitimate) whose fresh templates fall furthest short of a full
  round's largest share of that class (size - min_per_class, 5 of 8), so that once the
  pool is ready every 3 to 5 split the composer draws can be served and the round says
  nothing about what the learner asked to generate;
- the channel of that class with the fewest fresh templates for the learner;
- the tier the skill estimate prefers in that channel, as a scenario difficulty;
- for phishing, the learner's weakest red flag categories that the channel can carry.
The plan is then drawn again until its template (company, channel and story) is one the
learner has never been served and the pool does not already hold, so every generated item
adds a fresh template. When no such template is left the request is refused with a
reason, never served a repeat.

The response to a fill and the pool_exhausted problem carry only how many items are still
needed in total, never per class, so a learner cannot learn the split of their next round.

Templates. A template is a company, a channel and a story (phishai.domain.pretexts):
two scenarios of one template are the same message with different names and numbers,
so knowing the answer to one gives away the other. Stories belong to one answer, so a
template never spans both classes. Legitimate items carry no categories yet: the
generation plan does not describe which warning signs a genuine message resembles, and
inventing them would make the composer's weak category focus claim more than it does.
"""

import hashlib
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from random import Random

from phishai.domain.errors import PhishAIError
from phishai.domain.generation import TARGET_COUNT, TYPE_INDICATORS, GenerationPlan, make_plan
from phishai.domain.models import DomainModel, IndicatorCategory, Scenario, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem, tier_for_difficulty
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundRules

# Difficulties (1 to 5) that fold into each tier (phishai.domain.progression.items).
TIER_DIFFICULTIES: Mapping[int, tuple[int, ...]] = {1: (1, 2), 2: (3,), 3: (4, 5)}
# How many plans to draw looking for a template that is new to the learner and the pool.
# Plans are pure and cheap; the company and story are drawn uniformly, so with dozens of
# companies and stories per channel this finds one unless nearly all are used.
MAX_PLAN_DRAWS = 64


class NoFreshTemplateError(PhishAIError):
    """Every story the generator could write for this learner's next item is one they have
    been served or the pool already holds. Nothing was counted."""


class PoolExhaustedError(PhishAIError):
    """The pool cannot give this learner a round that counts. `items_needed` new items
    would make it hold a full round for them."""

    def __init__(self, items_needed: int) -> None:
        super().__init__("the pool holds too few fresh items for a round")
        self.items_needed = items_needed


class PoolAlreadySufficientError(PhishAIError):
    """The pool already holds a full round for this learner; generating would waste quota."""


def template_id(organization_id: str, channel: ScenarioType, story: str) -> str:
    """A stable id for a company, channel and story: the same inputs always give the same id."""
    digest = hashlib.sha256(f"{organization_id}\x1f{channel.value}\x1f{story}".encode())
    return f"tpl-{digest.hexdigest()[:24]}"


def plan_template(plan: GenerationPlan) -> str:
    return template_id(plan.organization.id, plan.scenario_type, plan.pretext)


def pool_item(scenario: Scenario, template: str, use: ItemUse) -> PoolItem:
    """The descriptor of a generated scenario, as rounds and forms choose by it."""
    categories = (
        tuple(c for c in IndicatorCategory if c in {f.category for f in scenario.red_flags})
        if scenario.answer is Verdict.PHISHING
        else ()
    )
    return PoolItem(
        id=scenario.id,
        template_id=template,
        channel=scenario.type,
        answer=scenario.answer,
        tier=tier_for_difficulty(scenario.difficulty),
        categories=categories,
        use=use,
    )


def _fresh(
    pool: Sequence[PoolItem], seen_ids: Collection[str], seen_templates: Collection[str]
) -> list[PoolItem]:
    return [
        item
        for item in pool
        if item.use is ItemUse.PRACTICE
        and item.id not in seen_ids
        and item.template_id not in seen_templates
    ]


def fresh_templates(
    pool: Sequence[PoolItem], seen_ids: Collection[str], seen_templates: Collection[str]
) -> dict[Verdict, set[str]]:
    """Per class, the templates of practice items the learner has never been served."""
    fresh = _fresh(pool, seen_ids, seen_templates)
    return {v: {i.template_id for i in fresh if i.answer is v} for v in Verdict}


def _deficits(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules,
) -> dict[Verdict, int]:
    full_share = rules.size - rules.min_per_class
    templates = fresh_templates(pool, seen_ids, seen_templates)
    return {v: max(0, full_share - len(templates[v])) for v in Verdict}


def items_needed(
    pool: Sequence[PoolItem],
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> int:
    """New items needed before the pool holds a full round for this learner: enough fresh
    templates in each class for the largest share of it a round can draw."""
    return sum(_deficits(pool, seen_ids, seen_templates, rules).values())


class FillTarget(DomainModel):
    verdict: Verdict
    channel: ScenarioType
    tier: int


def fill_target(
    pool: Sequence[PoolItem],
    *,
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> FillTarget:
    """What to generate next for this learner. Raises PoolAlreadySufficientError when the
    pool already holds a full round for them."""
    deficits = _deficits(pool, seen_ids, seen_templates, rules)
    largest = max(deficits.values())
    if largest == 0:
        raise PoolAlreadySufficientError
    verdict = rng.choice([v for v in Verdict if deficits[v] == largest])
    fresh = _fresh(pool, seen_ids, seen_templates)
    per_channel = {
        channel: len({i.template_id for i in fresh if i.answer is verdict and i.channel is channel})
        for channel in ScenarioType
    }
    fewest = min(per_channel.values())
    channel = rng.choice([c for c in ScenarioType if per_channel[c] == fewest])
    return FillTarget(verdict=verdict, channel=channel, tier=tiers[channel])


def plan_fill(
    target: FillTarget,
    *,
    weak_categories: Sequence[IndicatorCategory],
    pool_templates: Collection[str],
    seen_templates: Collection[str],
    rng: Random,
    today: date,
) -> GenerationPlan:
    """A generation plan for the target whose template is new to the learner and the pool.
    `weak_categories` is weakest first. Raises NoFreshTemplateError when none is found."""
    targets: tuple[IndicatorCategory, ...] = ()
    if target.verdict is Verdict.PHISHING:
        carried = TYPE_INDICATORS[target.channel]
        targets = tuple(c for c in weak_categories if c in carried)[:TARGET_COUNT]
    for _ in range(MAX_PLAN_DRAWS):
        plan = make_plan(
            target.channel,
            rng.choice(TIER_DIFFICULTIES[target.tier]),
            target.verdict,
            targets,
            rng,
            today=today,
        )
        template = plan_template(plan)
        if template not in pool_templates and template not in seen_templates:
            return plan
    raise NoFreshTemplateError
