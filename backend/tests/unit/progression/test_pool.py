"""The shared pool: descriptors of generated scenarios and what a fill generates."""

from random import Random

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    MAX_PLAN_DRAWS,
    TIER_DIFFICULTIES,
    FillTarget,
    NoFreshTemplateError,
    PoolAlreadySufficientError,
    fill_target,
    fresh_templates,
    items_needed,
    plan_fill,
    plan_template,
    pool_item,
    template_id,
)
from phishai.domain.progression.items import tier_for_difficulty
from phishai.domain.progression.rounds import compose_round
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item

EMAIL = ScenarioType.EMAIL
TIERS = dict.fromkeys(ScenarioType, 1)


def _pool(phishing: int, legitimate: int, *, channel: ScenarioType = EMAIL) -> list[PoolItem]:
    return [item(f"p{n}", answer=PHISHING, channel=channel) for n in range(phishing)] + [
        item(f"l{n}", answer=LEGITIMATE, channel=channel) for n in range(legitimate)
    ]


def test_template_ids_are_stable_and_distinguish_every_part() -> None:
    base = template_id("paypal", EMAIL, "a story")
    assert base == template_id("paypal", EMAIL, "a story")
    assert base.startswith("tpl-")
    assert len({base, template_id("chase", EMAIL, "a story")}) == 2
    assert len({base, template_id("paypal", ScenarioType.WEB, "a story")}) == 2
    assert len({base, template_id("paypal", EMAIL, "another story")}) == 2


def test_pool_item_takes_tier_and_red_flag_categories_from_the_scenario() -> None:
    for scenario in load_demo_pool():
        descriptor = pool_item(scenario, "tpl-x", ItemUse.PRACTICE)
        assert descriptor.id == scenario.id
        assert descriptor.tier == tier_for_difficulty(scenario.difficulty)
        assert descriptor.answer is scenario.answer
        assert descriptor.channel is scenario.type
        flagged = {f.category for f in scenario.red_flags}
        assert set(descriptor.categories) == flagged
        # In taxonomy order, each once.
        assert list(descriptor.categories) == [c for c in IndicatorCategory if c in flagged]
        if scenario.answer is Verdict.LEGITIMATE:
            assert descriptor.categories == ()


def test_items_needed_counts_fresh_templates_up_to_a_full_rounds_largest_share() -> None:
    assert items_needed([], set(), set()) == 10
    assert items_needed(_pool(5, 5), set(), set()) == 0
    assert items_needed(_pool(9, 1), set(), set()) == 4
    # Seen items and templates, assessment items and repeats of a template do not help.
    pool = [
        *_pool(5, 5),
        item("p0b", answer=PHISHING, template="t-p0"),
        item("a1", answer=PHISHING, use=ItemUse.ASSESSMENT),
    ]
    assert items_needed(pool, {"p1"}, {"t-l0"}) == 2


def test_a_ready_pool_serves_every_split_in_full() -> None:
    """Once items_needed is 0, the composer serves 8 items whatever split it draws."""
    pool = _pool(5, 5)
    assert items_needed(pool, set(), set()) == 0
    for seed in range(40):
        plan = compose_round(
            pool, weak_categories=(), tiers=TIERS, seen_ids=(), seen_templates=(), rng=Random(seed)
        )
        assert len(plan.items) == 8
        assert not plan.shortfalls


def test_fill_target_refuses_when_the_pool_is_ready() -> None:
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(_pool(5, 5), seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1))


def test_fill_target_picks_the_class_furthest_short_and_its_emptiest_channel() -> None:
    pool = [
        *_pool(5, 1, channel=EMAIL),
        item("lw", answer=LEGITIMATE, channel=ScenarioType.WEB),
    ]
    tiers = {EMAIL: 1, ScenarioType.VOICE: 3, ScenarioType.WEB: 2}
    for seed in range(20):
        target = fill_target(pool, seen_ids=set(), seen_templates=set(), tiers=tiers, rng=Random(seed))
        assert target == FillTarget(verdict=LEGITIMATE, channel=ScenarioType.VOICE, tier=3)


def test_filling_until_ready_always_terminates_and_balances_classes() -> None:
    """Property: repeatedly generating the target reaches a ready pool in exactly
    items_needed steps, from any starting pool."""
    for seed in range(60):
        rng = Random(seed)
        pool = [
            item(f"i{n}", answer=rng.choice(list(Verdict)), channel=rng.choice(list(ScenarioType)))
            for n in range(rng.randint(0, 12))
        ]
        needed = items_needed(pool, set(), set())
        for step in range(needed):
            target = fill_target(pool, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=rng)
            pool.append(item(f"new{step}", answer=target.verdict, channel=target.channel))
            assert items_needed(pool, set(), set()) == needed - step - 1
        assert all(len(t) >= 5 for t in fresh_templates(pool, set(), set()).values())


@pytest.mark.parametrize("verdict", list(Verdict))
@pytest.mark.parametrize("tier", [1, 2, 3])
def test_plan_fill_matches_the_target(verdict: Verdict, tier: int) -> None:
    target = FillTarget(verdict=verdict, channel=ScenarioType.WEB, tier=tier)
    weak = (IndicatorCategory.UNEXPECTED_ATTACHMENT, IndicatorCategory.SENDER_MISMATCH)
    plan = plan_fill(
        target,
        weak_categories=weak,
        pool_templates=set(),
        seen_templates=set(),
        rng=Random(3),
        today=T0.date(),
    )
    assert plan.verdict is verdict
    assert plan.scenario_type is ScenarioType.WEB
    assert plan.difficulty in TIER_DIFFICULTIES[tier]
    assert tier_for_difficulty(plan.difficulty) == tier
    # Phishing targets the weakest categories the channel can carry (web has no sender
    # mismatch); legitimate plans target none.
    expected = (IndicatorCategory.UNEXPECTED_ATTACHMENT,) if verdict is PHISHING else ()
    assert plan.targets == expected


def test_plan_fill_never_repeats_a_template_the_learner_or_pool_has() -> None:
    target = FillTarget(verdict=PHISHING, channel=EMAIL, tier=1)
    used: set[str] = set()
    for seed in range(30):
        plan = plan_fill(
            target,
            weak_categories=(),
            pool_templates=used,
            seen_templates={"tpl-unrelated"},
            rng=Random(seed),
            today=T0.date(),
        )
        assert plan_template(plan) not in used
        used.add(plan_template(plan))


def test_plan_fill_refuses_when_every_template_drawn_is_used() -> None:
    target = FillTarget(verdict=PHISHING, channel=EMAIL, tier=1)

    class Everything(set[str]):
        def __contains__(self, _: object) -> bool:
            return True

    with pytest.raises(NoFreshTemplateError):
        plan_fill(
            target,
            weak_categories=(),
            pool_templates=Everything(),
            seen_templates=set(),
            rng=Random(1),
            today=T0.date(),
        )
    assert MAX_PLAN_DRAWS >= 32
