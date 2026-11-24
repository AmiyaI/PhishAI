"""The shared pool: descriptors of generated scenarios and what a fill generates."""

from datetime import timedelta
from random import Random

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem, tier_for_difficulty
from phishai.domain.progression.pool import (
    TIER_DIFFICULTIES,
    FillInProgressError,
    FillTarget,
    OutOfPracticeError,
    PoolAlreadySufficientError,
    Reservation,
    fill_target,
    items_needed,
    live_reservations,
    plan_fill,
    plan_template,
    pool_item,
    practice_left,
    stock_target,
    template_catalog,
    template_id,
    unavailable_templates,
)
from phishai.domain.progression.pool import (
    TIERS as POOL_TIERS,
)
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


def test_items_needed_counts_what_a_round_needs_to_start() -> None:
    """3 fresh templates per class let a round start; itemsNeeded counts toward that, so
    a client knows when to start."""
    assert items_needed([], set(), set()) == 6
    assert items_needed(_pool(3, 3), set(), set()) == 0
    assert items_needed(_pool(9, 1), set(), set()) == 2
    # Seen items and templates, assessment items and repeats of a template do not help.
    pool = [
        *_pool(3, 3),
        item("p0b", answer=PHISHING, template="t-p0"),
        item("a1", answer=PHISHING, use=ItemUse.ASSESSMENT),
    ]
    assert items_needed(pool, {"p1"}, {"t-l0"}) == 2


def test_a_ready_pool_serves_every_split_in_full() -> None:
    """Once the fill is refused as sufficient, the composer serves 8 items whatever split
    it draws."""
    pool = _pool(5, 5)
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(pool, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1))
    for seed in range(40):
        plan = compose_round(
            pool, weak_categories=(), tiers=TIERS, seen_ids=(), seen_templates=(), rng=Random(seed)
        )
        assert len(plan.items) == 8
        assert not plan.shortfalls


def test_fill_target_serves_a_class_short_of_starting_before_one_short_of_full() -> None:
    # Phishing is 1 short of starting; legitimate can start but is short of a full share.
    pool = _pool(2, 4, channel=EMAIL)
    for seed in range(20):
        target = fill_target(
            pool, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(seed)
        )
        assert target.verdict is PHISHING
        # Of its channels, one holding fewest fresh templates at the learner's tier.
        assert target.channel is not EMAIL


def _catalog_items(verdict: Verdict, channel: ScenarioType, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=verdict, channel=channel, template=t)
        for n, t in enumerate(template_catalog(verdict, channel))
    ]


def test_a_channel_used_up_never_blocks_the_others() -> None:
    """The reviewed repro: every legitimate web template is in the pool and the learner has
    met them all, one fresh legitimate email and voice item remain, phishing is plentiful.
    Every fill picks a channel that can still be generated, and none is refused."""
    web = _catalog_items(LEGITIMATE, ScenarioType.WEB, "lw")
    pool = [
        *web,
        item("le", answer=LEGITIMATE, channel=EMAIL),
        item("lv", answer=LEGITIMATE, channel=ScenarioType.VOICE),
        *_pool(9, 0),
    ]
    seen_ids = {i.id for i in web}
    seen_templates = {i.template_id for i in web}
    rng = Random(5)
    for step in range(200):
        target = fill_target(
            pool, seen_ids=seen_ids, seen_templates=seen_templates, tiers=TIERS, rng=rng
        )
        assert target.channel is not ScenarioType.WEB or target.verdict is PHISHING
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=unavailable_templates(pool, ()),
            seen_templates=seen_templates,
            rng=rng,
            today=None,
        )
        pool.append(
            item(
                f"n{step}",
                answer=target.verdict,
                channel=target.channel,
                template=plan_template(plan),
            )
        )
        seen_ids.add(f"n{step}")  # the learner keeps playing what is filled
        seen_templates.add(plan_template(plan))


def test_out_of_practice_is_its_own_state() -> None:
    """A learner who has met every legitimate template that exists cannot get a round that
    counts, and no fill can change that."""
    seen = {t for channel in ScenarioType for t in template_catalog(LEGITIMATE, channel)}
    pool = _pool(9, 0)
    assert not practice_left(pool, (), set(), seen)
    with pytest.raises(OutOfPracticeError):
        fill_target(pool, seen_ids=set(), seen_templates=seen, tiers=TIERS, rng=Random(1))
    assert practice_left(pool, (), set(), seen - {next(iter(seen))}) is False  # 1 left of 3
    left = set(list(seen)[:3])
    assert practice_left(pool, (), set(), seen - left)


def test_plan_fill_picks_from_what_is_left_and_never_gives_up_early() -> None:
    """With one template left in a channel, every draw finds it: exhaustion is computed,
    never decided by random draws."""
    catalog = list(template_catalog(LEGITIMATE, ScenarioType.WEB))
    taken = set(catalog[1:])
    target = FillTarget(verdict=LEGITIMATE, channel=ScenarioType.WEB, tier=1)
    for seed in range(50):
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=taken,
            seen_templates=set(),
            rng=Random(seed),
            today=None,
        )
        assert plan_template(plan) == catalog[0]
    with pytest.raises(OutOfPracticeError):
        plan_fill(
            target,
            weak_categories=(),
            unavailable=set(catalog),
            seen_templates=set(),
            rng=Random(1),
            today=None,
        )


def test_difficulty_keeps_adapting_to_the_learners_tier() -> None:
    """A pool full of tier 1 items is not enough for a learner the estimate puts at tier
    3: the fill targets their tier, and once the pool holds their tier it is refused."""
    advanced = dict.fromkeys(ScenarioType, 3)
    easy = _pool(5, 5)
    target = fill_target(easy, seen_ids=set(), seen_templates=set(), tiers=advanced, rng=Random(2))
    assert target.tier == 3
    hard = [i.model_copy(update={"tier": 3}) for i in easy]
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(hard, seen_ids=set(), seen_templates=set(), tiers=advanced, rng=Random(2))
    # A new learner (tier 1) is ready on the easy pool.
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(easy, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(2))


def _reserved(verdict: Verdict, template: str, *, tier: int = 1) -> Reservation:
    return Reservation(
        template_id=template,
        verdict=verdict,
        channel=EMAIL,
        tier=tier,
        token=f"tok-{template}",
        expires_at=T0 + timedelta(minutes=2),
    )


def test_fills_in_progress_count_so_a_stampede_does_not_overfill() -> None:
    pool = _pool(5, 4)
    one = [_reserved(LEGITIMATE, "t-pending")]
    # The one item missing is being generated: a second fill waits instead of paying.
    with pytest.raises(FillInProgressError):
        fill_target(
            pool, reserved=one, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1)
        )
    # Short of starting, and the reservation does not cover it all: fill the rest.
    short = _pool(1, 1)
    target = fill_target(
        short, reserved=one, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1)
    )
    assert target.verdict is PHISHING
    # A reserved template is unavailable to every other plan.
    assert "t-pending" in unavailable_templates(pool, one)


def test_lapsed_reservations_stop_counting() -> None:
    live = _reserved(PHISHING, "t-live")
    lapsed = live.model_copy(update={"template_id": "t-old", "expires_at": T0})
    assert live_reservations([live, lapsed], T0) == [live]


def test_the_stock_filler_fills_every_cell_to_its_target_then_stops() -> None:
    pool: list[PoolItem] = []
    reserved: list[Reservation] = []
    rng = Random(9)
    cells = len(Verdict) * len(ScenarioType) * len(POOL_TIERS)
    for step in range(cells * 2):
        target = stock_target(pool, reserved, per_cell=2, rng=rng)
        assert target is not None
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=unavailable_templates(pool, reserved),
            seen_templates=(),
            rng=rng,
            today=None,
        )
        assert tier_for_difficulty(plan.difficulty) == target.tier
        pool.append(
            item(
                f"s{step}",
                answer=target.verdict,
                channel=target.channel,
                tier=target.tier,
                template=plan_template(plan),
            )
        )
    assert stock_target(pool, reserved, per_cell=2, rng=rng) is None
    counts = {(i.answer, i.channel, i.tier) for i in pool}
    assert len(counts) == cells
    assert len({i.template_id for i in pool}) == len(pool)


def test_the_stock_filler_counts_fills_in_progress_and_skips_used_up_channels() -> None:
    reserved = [_reserved(PHISHING, f"t-p{t}", tier=t) for t in POOL_TIERS]
    used = _catalog_items(LEGITIMATE, ScenarioType.WEB, "lw")
    rng = Random(4)
    for _ in range(100):
        target = stock_target(used, reserved, per_cell=1, rng=rng)
        assert target is not None
        assert (target.verdict, target.channel) not in {
            (PHISHING, EMAIL),
            (LEGITIMATE, ScenarioType.WEB),
        }


def test_the_catalog_is_the_one_source_of_templates() -> None:
    every: list[str] = []
    for verdict in Verdict:
        for channel in ScenarioType:
            catalog = template_catalog(verdict, channel)
            assert catalog, (verdict, channel)
            every += list(catalog)
            for template, source in catalog.items():
                assert template == template_id(
                    source.organization.id, channel, source.pretext.story
                )
                assert source.pretext.verdict is verdict
    assert len(every) == len(set(every))  # a template never spans classes or channels


@pytest.mark.parametrize("verdict", list(Verdict))
@pytest.mark.parametrize("tier", [1, 2, 3])
def test_plan_fill_matches_the_target(verdict: Verdict, tier: int) -> None:
    target = FillTarget(verdict=verdict, channel=ScenarioType.WEB, tier=tier)
    weak = (IndicatorCategory.UNEXPECTED_ATTACHMENT, IndicatorCategory.SENDER_MISMATCH)
    plan = plan_fill(
        target,
        weak_categories=weak,
        unavailable=set(),
        seen_templates=set(),
        rng=Random(3),
        today=None,
    )
    assert plan.verdict is verdict
    assert plan.scenario_type is ScenarioType.WEB
    assert plan.difficulty in TIER_DIFFICULTIES[tier]
    assert tier_for_difficulty(plan.difficulty) == tier
    assert plan.today is None  # a pool item names no calendar date
    assert plan_template(plan) in template_catalog(verdict, ScenarioType.WEB)
    # Phishing targets the weakest categories the channel can carry (web has no sender
    # mismatch); legitimate plans target none.
    expected = (IndicatorCategory.UNEXPECTED_ATTACHMENT,) if verdict is PHISHING else ()
    assert plan.targets == expected


def test_plan_fill_never_repeats_a_template_the_learner_or_pool_has() -> None:
    target = FillTarget(verdict=PHISHING, channel=EMAIL, tier=1)
    used: set[str] = set()
    seen = set(list(template_catalog(PHISHING, EMAIL))[:5])
    for seed in range(30):
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=used,
            seen_templates=seen,
            rng=Random(seed),
            today=None,
        )
        assert plan_template(plan) not in used | seen
        used.add(plan_template(plan))
