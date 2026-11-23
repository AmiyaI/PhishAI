from collections import Counter
from fractions import Fraction
from random import Random

import pytest

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.rounds import RoundPlan, RoundRules, compose_round
from phishai.domain.progression.skill import ChannelSkill, SkillEstimate, initial_skill

from .factories import LEGITIMATE, PHISHING, item

C = IndicatorCategory
CATEGORIES = list(IndicatorCategory)


def pool_of(phishing: int, legitimate: int, *, seed: int = 0) -> list[PoolItem]:
    """A pool spread over channels, tiers and categories."""
    rng = Random(seed)
    channels = list(ScenarioType)
    items = []
    for verdict, count in ((PHISHING, phishing), (LEGITIMATE, legitimate)):
        for n in range(count):
            items.append(
                item(
                    f"{verdict.value[0]}{n}",
                    answer=verdict,
                    channel=channels[n % 3],
                    tier=n % 3 + 1,
                    categories=tuple(rng.sample(CATEGORIES, rng.randint(1, 2))),
                )
            )
    return items


def compose(
    pool: list[PoolItem],
    *,
    seed: int = 1,
    weak: tuple[IndicatorCategory, ...] = (),
    recent: frozenset[str] = frozenset(),
    skill: SkillEstimate | None = None,
    rules: RoundRules | None = None,
) -> RoundPlan:
    return compose_round(
        pool,
        weak_categories=weak,
        skill=skill or initial_skill(),
        recent_ids=recent,
        rng=Random(seed),
        rules=rules or RoundRules(),
    )


def counts(plan: RoundPlan) -> Counter[Verdict]:
    return Counter(i.answer for i in plan.items)


def rated(rating: float) -> SkillEstimate:
    skill = ChannelSkill(rating=rating, uncertainty=60)
    return SkillEstimate(channels=dict.fromkeys(ScenarioType, skill))


def test_a_round_has_eight_items_with_three_to_five_of_each_class() -> None:
    plan = compose(pool_of(40, 40))
    assert len(plan.items) == 8
    assert plan.shortfalls == ()
    assert 3 <= counts(plan)[LEGITIMATE] <= 5
    assert len({i.id for i in plan.items}) == 8


def test_the_legitimate_count_varies_and_averages_half() -> None:
    legit = [counts(compose(pool_of(40, 40), seed=s))[LEGITIMATE] for s in range(600)]
    assert set(legit) == {3, 4, 5}
    assert sum(legit) / len(legit) == pytest.approx(4, abs=0.15)


def test_the_same_seed_gives_the_same_round_and_seeds_differ() -> None:
    pool = pool_of(40, 40)
    assert compose(pool, seed=3) == compose(pool, seed=3)
    assert len({tuple(i.id for i in compose(pool, seed=s).items) for s in range(20)}) > 15


def test_classes_are_interleaved_not_grouped() -> None:
    orders = {tuple(i.answer for i in compose(pool_of(40, 40), seed=s).items) for s in range(50)}
    assert len(orders) > 20


def test_recent_items_are_never_used() -> None:
    pool = pool_of(10, 10)
    recent = frozenset(i.id for i in pool[:6] + pool[10:16])
    plan = compose(pool, recent=recent)
    assert not {i.id for i in plan.items} & recent


def test_weak_categories_get_about_half_of_each_class() -> None:
    plan = compose(pool_of(60, 60), weak=(C.LOOKALIKE_DOMAIN,))
    for verdict in Verdict:
        of_class = [i for i in plan.items if i.answer is verdict]
        targeted = [i for i in of_class if C.LOOKALIKE_DOMAIN in i.categories]
        assert len(targeted) >= -(-len(of_class) // 2)


def test_several_weak_categories_are_taken_in_turn() -> None:
    weak = (C.URGENCY_OR_THREAT, C.SENDER_MISMATCH)
    plan = compose(pool_of(60, 60), weak=weak)
    phishing = [i for i in plan.items if i.answer is PHISHING]
    for category in weak:
        assert any(category in i.categories for i in phishing)


def test_an_unavailable_weak_category_is_skipped() -> None:
    pool = [item(f"p{n}", answer=PHISHING, categories=(C.SUSPICIOUS_LINK,)) for n in range(5)] + [
        item(f"l{n}", answer=LEGITIMATE) for n in range(5)
    ]
    plan = compose(pool, weak=(C.UNEXPECTED_ATTACHMENT, C.SUSPICIOUS_LINK))
    assert len(plan.items) == 8


def test_the_focus_share_is_a_parameter() -> None:
    rules = RoundRules(weak_focus_share=Fraction(1))
    plan = compose(pool_of(60, 60), weak=(C.CREDENTIAL_REQUEST,), rules=rules)
    assert all(C.CREDENTIAL_REQUEST in i.categories for i in plan.items)


@pytest.mark.parametrize(("rating", "tier"), [(1000, 1), (1250, 2), (1500, 3)])
def test_items_are_at_the_chosen_tier(rating: float, tier: int) -> None:
    plan = compose(pool_of(60, 60), skill=rated(rating))
    assert {i.tier for i in plan.items} == {tier}


def test_the_nearest_tier_is_used_when_the_chosen_one_runs_out() -> None:
    pool = [item(f"p{n}", answer=PHISHING, tier=3 if n < 2 else 1 + n % 2) for n in range(10)]
    pool += [item(f"l{n}", answer=LEGITIMATE, tier=2) for n in range(10)]
    plan = compose(pool, skill=rated(1500))  # tier 3 preferred
    phishing_tiers = sorted(i.tier for i in plan.items if i.answer is PHISHING)
    assert phishing_tiers[-2:] == [3, 3]
    assert set(phishing_tiers[:-2]) == {2}


def test_a_short_class_is_reported_and_the_other_takes_up_the_slack() -> None:
    pool = pool_of(20, 2)
    plan = compose(pool)
    assert counts(plan) == Counter({PHISHING: 5, LEGITIMATE: 2})
    (shortfall,) = plan.shortfalls
    assert (shortfall.verdict, shortfall.available) == (LEGITIMATE, 2)
    assert shortfall.wanted >= 3


def test_an_empty_pool_gives_an_empty_round_and_says_why() -> None:
    plan = compose([])
    assert plan.items == ()
    assert {s.verdict for s in plan.shortfalls} == set(Verdict)
    assert all(s.available == 0 for s in plan.shortfalls)


def test_duplicate_ids_in_the_pool_are_used_once() -> None:
    pool = [item("same", answer=PHISHING)] * 6 + [
        item(f"l{n}", answer=LEGITIMATE) for n in range(6)
    ]
    plan = compose(pool)
    assert [i.id for i in plan.items].count("same") == 1
    (shortfall,) = plan.shortfalls
    assert (shortfall.verdict, shortfall.available) == (PHISHING, 1)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"size": 5}, "min_per_class"),
        ({"min_per_class": 0}, "min_per_class"),
        ({"weak_focus_share": Fraction(3, 2)}, "share"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RoundRules(**changes)  # type: ignore[arg-type]


def test_round_invariants_over_random_pools() -> None:
    rng = Random(42)
    rules = RoundRules()
    for case in range(400):
        pool = pool_of(rng.randint(0, 12), rng.randint(0, 12), seed=case)
        pool += rng.sample(pool, min(len(pool), rng.randint(0, 3)))  # some duplicates
        recent = frozenset(i.id for i in pool if rng.random() < 0.3)
        weak = tuple(rng.sample(CATEGORIES, rng.randint(0, 3)))
        plan = compose(
            pool, seed=case, weak=weak, recent=recent, skill=rated(rng.uniform(700, 1700))
        )
        ids = [i.id for i in plan.items]
        assert len(ids) == len(set(ids)) <= rules.size
        assert not set(ids) & recent
        assert set(ids) <= {i.id for i in pool}
        eligible = Counter(i.answer for i in {i.id: i for i in pool if i.id not in recent}.values())
        made = counts(plan)
        for verdict in Verdict:
            assert made[verdict] <= rules.size - rules.min_per_class
            short = [s for s in plan.shortfalls if s.verdict is verdict]
            if short:
                assert made[verdict] == eligible[verdict] == short[0].available
                assert short[0].available < short[0].wanted
            else:
                assert made[verdict] >= rules.min_per_class
        if all(eligible[v] >= rules.size - rules.min_per_class for v in Verdict):
            assert len(ids) == rules.size
            assert min(made.values()) >= rules.min_per_class
