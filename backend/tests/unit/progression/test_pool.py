"""The shared pool: descriptors of generated scenarios and what a fill generates."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from random import Random

import pytest

from phishai.domain.call_statements import statement_for
from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.demo import load_demo_pool
from phishai.domain.generation import GenerationPlan, plannable
from phishai.domain.models import EMITTED_CATEGORIES, IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS
from phishai.domain.pretexts import (
    PRETEXTS,
    Pretext,
    carries,
    channel_organizations,
    never_calls_organizations,
    pretext_weights,
)
from phishai.domain.progression import pool as pool_module
from phishai.domain.progression.achievements import DEFAULT_ACHIEVEMENT_RULES, MASTERY
from phishai.domain.progression.items import ItemUse, PoolItem, Revisit, tier_for_difficulty
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    TIER_DIFFICULTIES,
    FillInProgressError,
    FillTarget,
    NextRound,
    OutOfPracticeError,
    PoolAlreadySufficientError,
    Reservation,
    cell_templates,
    claim_generation,
    fill_target,
    fresh_rounds_left,
    generatable,
    items_needed,
    live_reservations,
    next_round,
    plan_fill,
    plan_template,
    plan_variant,
    pool_item,
    practice_left,
    stock_target,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.pool import (
    TIERS as POOL_TIERS,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_round
from phishai.domain.progression.seeded import SEEDED_PREMISES, UNKNOWN_PREMISE
from phishai.domain.progression.standing import (
    ItemState,
    RevisitCandidate,
    RevisitItems,
    canonical_seen,
    current_premise,
    item_state,
    new_to_learner,
    revalidated,
    servable,
    template_companies,
    template_id,
    withdrawn,
)
from tests.pool_templates import library_templates
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item
from tests.unit.test_pretext_library import MAX_COHORT_BALANCED_ACCURACY

EMAIL = ScenarioType.EMAIL
TIERS = dict.fromkeys(ScenarioType, 1)


def _pool(phishing: int, legitimate: int, *, channel: ScenarioType = EMAIL) -> list[PoolItem]:
    """Items p0.. and l0.., each of its own catalog template (a template that names no
    library entry is withdrawn)."""
    return [
        item(f"{prefix}{n}", answer=verdict, channel=channel, template=template)
        for prefix, verdict, count in (("p", PHISHING, phishing), ("l", LEGITIMATE, legitimate))
        for n, template in enumerate(library_templates(verdict, channel)[:count])
    ]


def test_a_template_is_a_library_entry_whatever_the_company() -> None:
    """The entry fixes the answer, so two items of one entry at different companies are
    the same story: they share a template. Different entries never do."""
    ids = [template_id(p) for p in PRETEXTS]
    assert len(set(ids)) == len(PRETEXTS)
    assert all(t.startswith("tpl-") for t in ids)
    assert template_id(PRETEXTS[0]) == template_id(PRETEXTS[0])
    pretext = template_catalog(PHISHING, EMAIL)
    entry = next(iter(pretext.values()))
    fits = [o for o in ORGANIZATIONS if o.sector in entry.sectors]
    plans = {
        plan_template(replace(_any_plan(PHISHING, EMAIL), organization=o, pretext=entry))
        for o in fits[:2]
    }
    assert plans == {template_id(entry)}


def _any_plan(verdict: Verdict, channel: ScenarioType) -> GenerationPlan:
    return plan_fill(
        FillTarget(verdict=verdict, channel=channel, tier=2),
        weak_categories=(),
        unavailable=set(),
        seen_templates=set(),
        rng=Random(0),
        today=None,
    )


def test_an_item_whose_template_names_no_library_entry_is_withdrawn_whatever_it_records() -> None:
    """Codex's fifth review: a template absent from today's library skipped every check
    and was live. Nothing stands behind it, so it is withdrawn whether it is unjudged,
    stamped with current rules, a company and a premise, or judged again (revalidated):
    never served, holding nothing, and never in a catalog a replacement could come from."""
    scenario = load_demo_pool()[0]
    absent = "tpl-absent-from-library"
    stamped = pool_item(scenario, absent, ItemUse.PRACTICE).model_copy(
        update={"premise": UNKNOWN_PREMISE}
    )
    assert stamped.checked == CONTENT_RULES
    assert stamped.organization is not None
    assert stamped.rejected is None
    unjudged = stamped.model_copy(update={"organization": None, "checked": None, "premise": None})
    for item_ in (stamped, unjudged, revalidated(unjudged, scenario)):
        assert item_state(item_) is ItemState.WITHDRAWN
        assert withdrawn(item_)
        assert servable([item_]) == []
        assert unavailable_templates([item_], ()) == set()
    assert all(absent not in generatable(v, c, set()) for v in Verdict for c in ScenarioType)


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
    """A round starts with 6 places, each in a cell holding an item of each kind; itemsNeeded
    counts the fewest fills toward that, so a client knows when to start. A cell holding
    one kind offers nothing until its other kind arrives, and then each arrival is a place."""
    assert items_needed([], set(), set()) == 12
    assert items_needed(_pool(6, 6), set(), set()) == 0
    assert items_needed(_pool(9, 1), set(), set()) == 5  # five more genuine emails
    assert items_needed(_pool(20, 0), set(), set()) == 6
    # Seen items and templates, assessment items and repeats of a template do not help.
    pool = [
        *_pool(6, 6),
        item("p0b", answer=PHISHING, template=library_templates(PHISHING, EMAIL)[0]),
        item("a1", answer=PHISHING, use=ItemUse.ASSESSMENT),
    ]
    # Five of each kind left: five places, and a sixth needs one of each.
    assert items_needed(pool, {"p1"}, {library_templates(LEGITIMATE, EMAIL)[0]}) == 2


def test_a_ready_pool_serves_every_draw_in_full() -> None:
    """Once the fill is refused as sufficient, the composer serves 8 items whatever kinds
    its places draw."""
    pool = _pool(8, 8)
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(pool, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1))
    for seed in range(40):
        plan = compose_round(
            new_to_learner(pool, (), ()), weak_categories=(), tiers=TIERS, rng=Random(seed)
        )
        assert len(plan.items) == 8


def test_fill_target_gives_a_cell_its_scarcer_kind_first() -> None:
    """Two phishing and four genuine emails offer two places: a phishing email at the
    learner's tier makes a third at once, so it comes first, for every draw. A cell of one
    kind (six phishing emails) gets its other kind."""
    for seed in range(20):
        target = fill_target(
            _pool(2, 4), seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(seed)
        )
        assert (target.verdict, target.channel, target.tier) == (PHISHING, EMAIL, 1)
        one_sided = fill_target(
            _pool(6, 0), seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(seed)
        )
        assert (one_sided.verdict, one_sided.channel, one_sided.tier) == (LEGITIMATE, EMAIL, 1)


def _catalog_items(verdict: Verdict, channel: ScenarioType, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=verdict, channel=channel, template=t)
        for n, t in enumerate(template_catalog(verdict, channel))
    ]


def test_a_channel_used_up_never_blocks_the_others() -> None:
    """The reviewed repro: every legitimate web template is in the pool and the learner has
    met them all, one fresh legitimate email and voice item remain, phishing emails are
    plentiful. No fill asks for a genuine sign-in page (none can be written), fills go on
    while a round can still be made, and only once every legitimate email and voice template
    is used is the learner out of practice."""
    web = _catalog_items(LEGITIMATE, ScenarioType.WEB, "lw")
    pool = [
        *web,
        item(
            "le", answer=LEGITIMATE, channel=EMAIL, template=library_templates(LEGITIMATE, EMAIL)[0]
        ),
        item(
            "lv",
            answer=LEGITIMATE,
            channel=ScenarioType.VOICE,
            template=library_templates(LEGITIMATE, ScenarioType.VOICE)[0],
        ),
        *_pool(9, 0),
    ]
    seen_ids = {i.id for i in web}
    seen_templates = {i.template_id for i in web}
    rng = Random(5)
    for step in range(1000):
        try:
            target = fill_target(
                pool, seen_ids=seen_ids, seen_templates=seen_templates, tiers=TIERS, rng=rng
            )
        except OutOfPracticeError:
            break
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
                tier=target.tier,
                template=plan_template(plan),
            )
        )
        seen_ids.add(f"n{step}")  # the learner keeps playing what is filled
        seen_templates.add(plan_template(plan))
    else:
        raise AssertionError("never out of practice")
    # Out of practice only once what is left (new to the learner, in the pool or still to
    # be written) could not give six places, a phishing and a genuine one of a channel each.

    def left(verdict: Verdict, channel: ScenarioType) -> int:
        return len(set(template_catalog(verdict, channel)) - seen_templates)

    pairs = sum(min(left(PHISHING, c), left(LEGITIMATE, c)) for c in ScenarioType)
    assert pairs < DEFAULT_ROUND_RULES.min_size


def test_out_of_practice_is_its_own_state() -> None:
    """A learner who has met every legitimate template that exists cannot get a round that
    counts, and no fill can change that; with six left, fills can pair them."""
    seen = {t for channel in ScenarioType for t in template_catalog(LEGITIMATE, channel)}
    pool = _pool(9, 0)
    assert not practice_left(pool, (), set(), seen)
    with pytest.raises(OutOfPracticeError):
        fill_target(pool, seen_ids=set(), seen_templates=seen, tiers=TIERS, rng=Random(1))
    assert practice_left(pool, (), set(), seen - set(sorted(seen)[:5])) is False  # 5 of 6
    assert practice_left(pool, (), set(), seen - set(sorted(seen)[:6]))


def test_plan_fill_picks_from_what_is_left_and_never_gives_up_early() -> None:
    """With one template left in a channel, every draw finds it: exhaustion is computed,
    never decided by random draws."""
    catalog = sorted(cell_templates(LEGITIMATE, ScenarioType.WEB, 1))
    taken = set(template_catalog(LEGITIMATE, ScenarioType.WEB)) - {catalog[0]}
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
    easy = _pool(8, 8)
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
    pool = _pool(8, 7)
    one = [_reserved(LEGITIMATE, "t-pending")]
    # The one item missing is being generated: a second fill waits instead of paying.
    with pytest.raises(FillInProgressError):
        fill_target(
            pool, reserved=one, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1)
        )
    # Short of starting, and the reservation does not cover it all: fill the rest, the
    # kind that pairs with what is there and on its way.
    short = _pool(1, 1)
    target = fill_target(
        short, reserved=one, seen_ids=set(), seen_templates=set(), tiers=TIERS, rng=Random(1)
    )
    assert (target.verdict, target.channel, target.tier) == (PHISHING, EMAIL, 1)
    # A reserved template is unavailable to every other plan.
    assert "t-pending" in unavailable_templates(pool, one)


def test_a_fill_whose_item_the_pool_holds_is_not_counted_twice() -> None:
    """A parked item keeps its reservation until the index adopts it: the pool counts the
    item, so the reservation is no further supply (the count must not move when it lapses),
    and no fill is in progress for a template that is held."""
    template = library_templates(PHISHING, EMAIL)[0]
    pool = [item("held", answer=PHISHING, template=template)]
    held = _reserved(PHISHING, template)
    assert items_needed(pool, set(), set(), reserved=[held]) == items_needed(pool, set(), set())
    # A template whose every item is withdrawn is still to come: its replacement counts.
    gone = [item("old", answer=PHISHING, template="t-old")]
    assert withdrawn(gone[0])
    coming = _reserved(PHISHING, "t-old")
    assert pool_module._to_come(gone, [coming]) == [coming]
    assert pool_module._to_come(pool, [held]) == []


def test_lapsed_reservations_stop_counting() -> None:
    live = _reserved(PHISHING, "t-live")
    lapsed = live.model_copy(update={"template_id": "t-old", "expires_at": T0})
    assert live_reservations([live, lapsed], T0) == [live]


def _stock(pool: list[PoolItem], rng: Random, steps: int) -> list[FillTarget]:
    """`steps` runs of the filler, each publishing what it planned about the plan's
    company; returns the targets."""
    targets = []
    for step in range(steps):
        target = stock_target(pool, [], rng=rng)
        assert target is not None, step
        if target.template_id is None:
            plan = plan_fill(
                target,
                weak_categories=(),
                unavailable=unavailable_templates(pool, []),
                seen_templates=(),
                rng=rng,
                today=None,
            )
        else:
            plan = plan_variant(target, pool, rng=rng)
            assert plan_template(plan) == target.template_id
        assert tier_for_difficulty(plan.difficulty) == target.tier
        template = plan_template(plan)
        pool.append(
            item(
                f"s{step}",
                answer=target.verdict,
                channel=target.channel,
                tier=target.tier,
                template=template,
                organization=plan.organization.id,
            ).model_copy(update={"generation": claim_generation(pool, template)})
        )
        targets.append(target)
    return targets


def test_the_stock_filler_publishes_every_template_then_its_revisit_variants_then_idles() -> None:
    """The target is the catalog first: every template that can be generated gets one
    item, the emptiest cell first. A template added to the library is picked up
    automatically, because it has no item yet. Then the revisit variants: each template
    up to ITEMS_PER_TEMPLATE items, each about another company its entry admits (as many
    as it admits), and then nothing more is generated."""
    pool: list[PoolItem] = []
    rng = Random(9)
    catalog = {t for v in Verdict for c in ScenarioType for t in template_catalog(v, c)}
    first = _stock(pool, rng, len(catalog))
    assert all(t.template_id is None for t in first)
    assert {i.template_id for i in pool} == catalog
    assert len(pool) == len(catalog)
    # A new entry (here: one of them unpublished again) is filled before any variant.
    again = stock_target(pool[1:], [], rng=rng)
    assert again is not None
    assert again.template_id is None
    wanted = {
        t: min(ITEMS_PER_TEMPLATE, len(template_companies(v, c)[t]))
        for v in Verdict
        for c in ScenarioType
        for t in template_catalog(v, c)
    }
    variants = _stock(pool, rng, sum(wanted.values()) - len(catalog))
    assert all(t.template_id is not None for t in variants)
    assert stock_target(pool, [], rng=rng) is None
    by_template: dict[str, list[PoolItem]] = {}
    for i in pool:
        by_template.setdefault(i.template_id, []).append(i)
    assert {t: len(items) for t, items in by_template.items()} == wanted
    for items in by_template.values():
        assert len({i.organization for i in items}) == len(items)  # each another company
        assert sorted(i.generation for i in items) == list(range(len(items)))


def test_a_variant_in_progress_is_not_planned_twice_and_a_template_without_room_takes_none() -> (
    None
):
    template = library_templates(PHISHING, EMAIL)[0]
    companies = sorted(template_companies(PHISHING, EMAIL)[template])
    pool = [item("v0", answer=PHISHING, template=template, organization=companies[0])]
    full = [
        item(f"o{n}", answer=v, channel=c, template=t, organization=org)
        for v in Verdict
        for c in ScenarioType
        for t in template_catalog(v, c)
        if t != template
        for n, org in enumerate(sorted(template_companies(v, c)[t])[:ITEMS_PER_TEMPLATE])
    ]
    target = stock_target([*pool, *full], [], rng=Random(1))
    assert target is not None
    assert target.template_id == template
    busy = [_reserved(PHISHING, template)]
    assert stock_target([*pool, *full], busy, rng=Random(1)) is None
    with pytest.raises(OutOfPracticeError):
        plan_variant(
            FillTarget(verdict=PHISHING, channel=EMAIL, tier=1, template_id="tpl-not-an-entry"),
            pool,
            rng=Random(1),
        )


def test_the_next_round_is_one_answer_for_composition_readiness_and_fills() -> None:
    """New items while a round can be made, then a fill's worth, then revisits, then
    nothing: the one answer next_round gives, which a fill is admitted or refused by."""
    pool = _pool(6, 6)
    assert next_round(pool, [], set(), set()) is NextRound.NEW
    short = _pool(1, 1)
    assert next_round(short, [], set(), set()) is NextRound.FILL
    # Nothing new can ever be made once the learner has met the whole catalog.
    every = [
        item(f"e-{t}", answer=v, channel=c, template=t)
        for v in Verdict
        for c in ScenarioType
        for t in template_catalog(v, c)
    ]
    met = {i.id for i in every}
    templates = {i.template_id for i in every}
    assert next_round(every, [], seen_ids=met, seen_templates=templates) is NextRound.NONE
    back = RevisitItems(
        tuple(
            RevisitCandidate(item=i, revisit=Revisit(last_seen_on=T0.date(), days_since_seen=22))
            for i in every
        )
    )
    assert (
        next_round(every, [], seen_ids=met, seen_templates=templates, revisits=back)
        is NextRound.REVISITS
    )
    with pytest.raises(OutOfPracticeError):
        fill_target(every, seen_ids=met, seen_templates=templates, tiers=TIERS, rng=Random(1))
    # A round of revisits can start: nothing a fill adds would let anything start that
    # does not start now, so the fill is refused as sufficient, not as out of practice.
    with pytest.raises(PoolAlreadySufficientError):
        fill_target(
            every,
            seen_ids=met,
            seen_templates=templates,
            tiers=TIERS,
            rng=Random(1),
            revisits_ready=True,
        )


def test_the_stock_filler_counts_fills_in_progress_and_skips_used_up_channels() -> None:
    reserved = [_reserved(PHISHING, f"t-p{t}", tier=t) for t in POOL_TIERS]
    used = _catalog_items(LEGITIMATE, ScenarioType.WEB, "lw")
    rng = Random(4)
    for _ in range(100):
        target = stock_target(used, reserved, rng=rng)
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
            for template, pretext in catalog.items():
                assert template == template_id(pretext)
                assert pretext.verdict is verdict
                assert pretext.scenario_type is channel
            # Exactly the entries some cell reaches.
            assert set(catalog) == set().union(
                *(cell_templates(verdict, channel, t) for t in POOL_TIERS)
            )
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
    """Fills of one cell use up exactly its templates the learner has not met, each once,
    and then refuse."""
    target = FillTarget(verdict=PHISHING, channel=EMAIL, tier=1)
    used: set[str] = set()
    cell = cell_templates(PHISHING, EMAIL, 1)
    seen = set(sorted(cell)[:5])
    for seed in range(len(cell - seen)):
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=used,
            seen_templates=seen,
            rng=Random(seed),
            today=None,
        )
        assert plan_template(plan) not in used | seen
        assert plan_template(plan) in cell
        used.add(plan_template(plan))
    assert used == cell - seen
    with pytest.raises(OutOfPracticeError):
        plan_fill(
            target,
            weak_categories=(),
            unavailable=used,
            seen_templates=seen,
            rng=Random(0),
            today=None,
        )


# The pool against the pretext library: cells, windows and the plan's own weighting


CELLS = [(v, c, t) for v in Verdict for c in ScenarioType for t in POOL_TIERS]


@pytest.mark.parametrize(("verdict", "channel", "tier"), CELLS)
def test_every_template_of_a_cell_is_found_when_it_is_the_last_one_left(
    verdict: Verdict, channel: ScenarioType, tier: int
) -> None:
    """Exhaustion is computed per cell: whichever template of a cell is the only one left,
    the fill writes it, at a difficulty of the tier its entry's window reaches for the
    company drawn, as make_plan itself could plan it."""
    cell = cell_templates(verdict, channel, tier)
    assert cell, (verdict, channel, tier)
    catalog = template_catalog(verdict, channel)
    target = FillTarget(verdict=verdict, channel=channel, tier=tier)
    for n, template in enumerate(sorted(cell)):
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=set(catalog) - {template},
            seen_templates=set(),
            rng=Random(n),
            today=None,
        )
        assert plan_template(plan) == template
        assert plan.difficulty in TIER_DIFFICULTIES[tier]
        window = pretext_weights(plan.organization, channel, verdict, plan.difficulty)
        assert plan.pretext in window
        assert plan.pretext.fits(plan.organization)
        assert plan.organization.id in plannable(channel, verdict, plan.difficulty)[plan.pretext]


def test_a_fill_writes_at_the_learners_tier_or_the_nearest_left() -> None:
    """A round's places stand in channels, and a fill's tier only decides how hard the item
    is: a learner the estimate puts at tier 3, with five phishing emails and one genuine
    email at tier 1, gets the genuine email that makes a place at once, written at tier 3.
    With no genuine email template left that tier 3 reaches, the nearest tier with one."""
    advanced = dict.fromkeys(ScenarioType, 3)
    pool = _pool(5, 1)
    for seed in range(10):
        target = fill_target(
            pool, seen_ids=set(), seen_templates=set(), tiers=advanced, rng=Random(seed)
        )
        assert (target.verdict, target.channel, target.tier) == (LEGITIMATE, EMAIL, 3)
    plan = plan_fill(
        target,
        weak_categories=(),
        unavailable=unavailable_templates(pool, ()),
        seen_templates=set(),
        rng=Random(1),
        today=None,
    )
    assert tier_for_difficulty(plan.difficulty) == 3
    met = set(cell_templates(LEGITIMATE, EMAIL, 3)) - {i.template_id for i in pool}
    nearest = next(
        t
        for t in (2, 1)
        if set(cell_templates(LEGITIMATE, EMAIL, t)) - met - {i.template_id for i in pool}
    )
    target = fill_target(pool, seen_ids=set(), seen_templates=met, tiers=advanced, rng=Random(1))
    assert (target.verdict, target.channel, target.tier) == (LEGITIMATE, EMAIL, nearest)
    # Once a round can start (six places at tier 1), fills aim at the learner's tier.
    ready = _pool(6, 6)
    target = fill_target(ready, seen_ids=set(), seen_templates=set(), tiers=advanced, rng=Random(1))
    assert target.tier == 3


def test_a_fill_aims_at_weak_categories_through_the_librarys_own_weighting() -> None:
    """A weak category the channel teaches is a plan target, so the entries that show it
    weigh TARGET_WEIGHT more, as in any plan, without shutting the others out."""
    target = FillTarget(verdict=PHISHING, channel=ScenarioType.VOICE, tier=2)
    weak = (IndicatorCategory.CODE_REQUEST,)

    def share(weak_categories: tuple[IndicatorCategory, ...]) -> float:
        plans = [
            plan_fill(
                target,
                weak_categories=weak_categories,
                unavailable=set(),
                seen_templates=set(),
                rng=Random(seed),
                today=None,
            )
            for seed in range(400)
        ]
        aimed = [p for p in plans if any(carries(p.pretext, c) for c in weak)]
        return len(aimed) / len(plans)

    plain, aimed = share(()), share(weak)
    assert aimed >= plain + 0.2
    assert aimed < 1.0


def test_the_filler_never_opens_a_cell_with_nothing_left_in_it() -> None:
    """Every template tier 1 of legitimate voice can write is published (at tier 3), while
    the channel still has templates only higher tiers reach: that cell stays closed though
    it holds no item, and the cells that can still be filled are."""
    cell = cell_templates(LEGITIMATE, ScenarioType.VOICE, 1)
    assert set(template_catalog(LEGITIMATE, ScenarioType.VOICE)) - cell  # a strict subset
    pool = [
        item(f"u{n}", answer=LEGITIMATE, channel=ScenarioType.VOICE, tier=3, template=t)
        for n, t in enumerate(sorted(cell))
    ]
    rng = Random(2)
    seen = set()
    for _ in range(300):
        target = stock_target(pool, (), rng=rng)
        assert target is not None
        seen.add((target.verdict, target.channel, target.tier))
    assert (LEGITIMATE, ScenarioType.VOICE, 1) not in seen
    assert (LEGITIMATE, ScenarioType.VOICE, 2) in seen


def test_every_mastery_achievement_can_be_earned_from_the_pool() -> None:
    """A mastery achievement (Credential guard and the others) counts phishing items that
    flag its category, so the category must still be taught and enough phishing templates
    must be able to show it for a learner to fill the mastery window."""
    rules = DEFAULT_ACHIEVEMENT_RULES
    phishing = [p for c in ScenarioType for p in template_catalog(PHISHING, c).values()]
    for achievement, category in MASTERY.items():
        assert category in EMITTED_CATEGORIES, achievement
        showing = [p for p in phishing if carries(p, category)]
        assert len(showing) >= 2 * rules.mastery_window, (achievement, len(showing))


def test_fresh_rounds_left_counts_the_items_cells_holding_both_kinds_can_serve() -> None:
    """A new learner can have about 28 rounds of new scenarios from the library: each
    channel's scarcer kind (49 emails, 30 calls, 33 sign-in pages) can pair with as many
    of the other kind in common cells, 224 items, 28 rounds of 8. None once every genuine
    template was met."""
    pairs = sum(min(len(template_catalog(v, c)) for v in Verdict) for c in ScenarioType)
    assert pairs == 112
    assert fresh_rounds_left([], [], set(), set()) == 2 * pairs // 8 == 28
    genuine = {t for c in ScenarioType for t in template_catalog(LEGITIMATE, c)}
    assert fresh_rounds_left([], [], set(), genuine) == 0
    # Templates in the pool count once, whether published or still to be generated.
    phishing = sorted(template_catalog(PHISHING, EMAIL))[0]
    pool = [item("p0", answer=PHISHING, template=phishing)]
    assert fresh_rounds_left(pool, [], set(), set()) == 28


# The catalog and cells come from the generator's own selection (generation.plannable), and
# the pool withdraws what the library no longer stands behind.

_ALIAS = "tpl-voice-streaming-support-returned-call"  # alias of voice-support-case-callback
_ALIAS_TARGET = "tpl-voice-support-case-callback"
_RETIRED = "tpl-voice-travel-booking-reminder"
_VOICE = ScenarioType.VOICE


def test_the_catalog_is_what_make_plan_can_plan_and_never_a_retired_or_alias_entry() -> None:
    for verdict in Verdict:
        for channel in ScenarioType:
            catalog = template_catalog(verdict, channel)
            planned = {template_id(p) for d in range(1, 6) for p in plannable(channel, verdict, d)}
            assert set(catalog) == planned
            assert all(p.live for p in catalog.values())
            for tier in POOL_TIERS:
                cell = cell_templates(verdict, channel, tier)
                assert cell == {
                    template_id(p)
                    for d in TIER_DIFFICULTIES[tier]
                    for p in plannable(channel, verdict, d)
                }
            for t, p in catalog.items():
                companies = template_companies(verdict, channel)[t]
                assert companies
                assert all(p.fits(o) for o in ORGANIZATIONS if o.id in companies)
    assert _ALIAS not in template_catalog(LEGITIMATE, _VOICE)
    assert _RETIRED not in template_catalog(LEGITIMATE, _VOICE)


_SIGNIN = "tpl-email-new-signin-alert"  # genuine; Google sends YouTube's, so not YouTube
_UNVERIFIED = "tpl-email-password-reset-requested"


def _withdrawn_pool() -> list[PoolItem]:
    """A pool seeded before entries were retired or made aliases: an alias's item, a
    retired entry's, an item whose company its entry no longer admits (a genuine new
    sign-in alert about YouTube) and one published before descriptors recorded their
    company (not yet backfilled)."""
    return [
        item("alias", answer=LEGITIMATE, channel=_VOICE, template=_ALIAS, organization="netflix"),
        item("retired", answer=LEGITIMATE, channel=_VOICE, template=_RETIRED, organization="uber"),
        item("youtube", answer=LEGITIMATE, tier=2, template=_SIGNIN, organization="youtube"),
        item("unknown", answer=LEGITIMATE, template=_UNVERIFIED).model_copy(
            update={"organization": None, "checked": None}
        ),
    ]


def test_items_the_library_no_longer_stands_behind_are_never_served_and_count_nowhere() -> None:
    old = _withdrawn_pool()
    assert [item_state(i) for i in old] == [
        ItemState.WITHDRAWN,
        ItemState.WITHDRAWN,
        ItemState.WITHDRAWN,
        ItemState.UNVERIFIED,
    ]
    assert all(withdrawn(i) for i in old)
    fitting = item("fit", answer=LEGITIMATE, template=_SIGNIN)
    assert fitting.organization is not None
    assert item_state(fitting) is ItemState.LIVE
    assert servable([*old, fitting]) == [fitting]
    # Readiness and the filler's counts ignore them, as if they were not there.
    assert items_needed(old, set(), set()) == items_needed([], set(), set())
    for seed in range(20):
        assert stock_target(old, [], rng=Random(seed)) is not None
    # A round composed from what may be served never holds one.
    plan = compose_round(
        new_to_learner([*old, *_pool(5, 5)], set(), set()),
        weak_categories=(),
        tiers=TIERS,
        rng=Random(1),
    )
    assert not {i.id for i in plan.items} & {i.id for i in old}


def test_a_template_whose_items_are_all_withdrawn_is_filled_again_for_a_fitting_company() -> None:
    """The YouTube sign-in alert is withdrawn, so its template is fillable again: the
    replacement is planned for a company the facts admit and claims generation 1. An
    unverified item keeps its template (nothing shows it is wrong), and a retired or
    alias entry is never in the catalog, so never replaced. Once the replacement is
    published the template is present again, and a learner who met the withdrawn item
    has still met its template."""
    old = _withdrawn_pool()
    unavailable = unavailable_templates(old, [])
    assert _SIGNIN not in unavailable
    assert _UNVERIFIED in unavailable
    offered = generatable(LEGITIMATE, EMAIL, unavailable)
    assert _SIGNIN in offered
    assert _UNVERIFIED not in offered
    voice = generatable(LEGITIMATE, _VOICE, unavailable)
    assert _ALIAS not in voice
    assert _RETIRED not in voice
    assert claim_generation(old, _SIGNIN) == 1
    catalog = template_catalog(LEGITIMATE, EMAIL)
    for seed in range(10):
        tier = next(t for t in POOL_TIERS if _SIGNIN in cell_templates(LEGITIMATE, EMAIL, t))
        plan = plan_fill(
            FillTarget(verdict=LEGITIMATE, channel=EMAIL, tier=tier),
            weak_categories=(),
            unavailable=set(catalog) - {_SIGNIN},
            seen_templates=set(),
            rng=Random(seed),
            today=None,
        )
        assert plan_template(plan) == _SIGNIN
        assert plan.organization.id != "youtube"
        assert plan.organization.id in template_companies(LEGITIMATE, EMAIL)[_SIGNIN]
    replaced = [
        *old,
        item("youtube-2", answer=LEGITIMATE, tier=2, template=_SIGNIN).model_copy(
            update={"generation": 1}
        ),
    ]
    assert item_state(replaced[-1]) is ItemState.LIVE
    assert _SIGNIN in unavailable_templates(replaced, [])
    assert claim_generation(replaced, _SIGNIN) == 2
    fresh_new = fresh_rounds_left(replaced, [], set(), set())
    assert fresh_new == fresh_rounds_left(old, [], set(), set())  # present, counted once
    met = {"youtube"}, {_SIGNIN}
    assert items_needed(replaced, *met) == items_needed(old, *met)
    assert _SIGNIN not in generatable(LEGITIMATE, EMAIL, set(), met[1])


def test_an_item_keeps_its_published_tier_when_its_entry_reaches_other_tiers() -> None:
    """The tier is the difficulty the scenario was written at, which stays true when new
    entries narrow the windows; cells only say where new fills write. An item at a tier
    its template's cell no longer holds is served and counted at that tier."""
    template, tier = next(
        (t, tier)
        for t in sorted(template_catalog(LEGITIMATE, EMAIL))
        for tier in POOL_TIERS
        if t not in cell_templates(LEGITIMATE, EMAIL, tier)
    )
    outside = item("outside", answer=LEGITIMATE, tier=tier, template=template)
    assert item_state(outside) is ItemState.LIVE
    assert servable([outside]) == [outside]
    alone = items_needed([], set(), set())
    assert items_needed([outside], set(), set()) == alone - 1


def test_an_alias_a_learner_met_counts_as_its_entry() -> None:
    met = canonical_seen({_ALIAS, "tpl-x"})
    assert met == {_ALIAS, _ALIAS_TARGET, "tpl-x"}
    assert canonical_seen({_RETIRED}) == {_RETIRED}  # a retired entry names no live twin
    target = item("target", answer=LEGITIMATE, channel=_VOICE, template=_ALIAS_TARGET)
    assert not withdrawn(target)
    assert items_needed([target], set(), met) == items_needed([], set(), met)
    assert _ALIAS_TARGET not in generatable(LEGITIMATE, _VOICE, set(), met)


def test_a_fill_is_about_a_company_its_entry_admits_and_a_lane_call_teaches_its_quote() -> None:
    """Every fill of the voice phishing cells: the company satisfies the entry, plays the
    channel or is in the never-calls lane with a statement covering the call, and the plan
    carries that statement, which validation makes the explanation quote, so the pooled
    scenario the learner is served teaches it."""
    lane = {o.id for o in never_calls_organizations(_VOICE)}
    catalog = template_catalog(PHISHING, _VOICE)
    lane_plans = []
    for tier in POOL_TIERS:
        target = FillTarget(verdict=PHISHING, channel=_VOICE, tier=tier)
        for n, template in enumerate(sorted(cell_templates(PHISHING, _VOICE, tier))):
            for seed in range(4):
                plan = plan_fill(
                    target,
                    weak_categories=(),
                    unavailable=set(catalog) - {template},
                    seen_templates=set(),
                    rng=Random(100 * n + seed),
                    today=None,
                )
                assert plan.pretext.fits(plan.organization)
                statement = statement_for(plan.organization.id, plan.pretext)
                assert plan.teaching_point == statement
                if plan.organization.id in lane:
                    assert statement is not None
                    lane_plans.append(plan)
                else:
                    assert plan.organization in channel_organizations(_VOICE)
    assert {p.organization.id for p in lane_plans} == lane


# What a pooled round shows: items of one channel near the learner's tier, each template at
# most once, about half of each class (3 to 5 of 8). Over each cell's templates at 50/50,
# with the kind of story and whether there is a link observed, the best guess is right
# 67.0, 62.4 and 60.5 percent of the time for email tiers 1 to 3, 67.1, 58.7 and 60.3 for
# calls and 58.1, 55.8 and 56.2 for pages: within the bound on what generation plans show
# a learner (test_pretext_library, MAX_COHORT_BALANCED_ACCURACY). Over every item a learner
# is served in rounds until out of new practice, it is the channel-wide measure (60.5,
# 57.5 and 55.7 in a simulation of the filler and 400 learners, 50.4 percent phishing).


def _balanced_guess(cell: Mapping[Verdict, Sequence[Pretext]]) -> float:
    counts = {v: Counter((p.family, p.has_link) for p in cell[v]) for v in Verdict}
    keys = set(counts[PHISHING]) | set(counts[LEGITIMATE])
    return sum(max(counts[v][k] / len(cell[v]) for v in Verdict) / 2 for k in keys)


def test_in_a_pooled_round_the_kind_of_story_and_link_tell_little_per_tier() -> None:
    for channel in ScenarioType:
        for tier in POOL_TIERS:
            cell = {
                v: [
                    template_catalog(v, channel)[t]
                    for t in sorted(cell_templates(v, channel, tier))
                ]
                for v in Verdict
            }
            assert _balanced_guess(cell) <= MAX_COHORT_BALANCED_ACCURACY, (channel, tier)


STORED_TEMPLATES = Path(__file__).with_name("stored_templates.txt")


def test_every_stored_template_id_still_names_a_library_entry() -> None:
    """Template ids already stored (the dev pool's claims, learners' served sets) keep
    naming their entry, served or withdrawn: an id is never deleted or reused."""
    stored = [
        line
        for line in STORED_TEMPLATES.read_text().splitlines()
        if line and not line.startswith("#")
    ]
    assert len(stored) == 158
    library = {template_id(p): p for p in PRETEXTS}
    assert set(stored) <= set(library)
    withdrawn_ids = sorted(t for t in stored if not library[t].live)
    assert len(withdrawn_ids) == 12  # 11 retired, 1 alias, by this change


def test_a_dev_shaped_pool_leaves_new_entries_and_replacements_to_fill() -> None:
    """The 158 templates dev was seeded with, every third live one about a company the
    facts reject, each stamped with its entry's premise at the seed (as the backfill does):
    what a fill may write is exactly the new entries plus those withdrawn for their company
    or a premise changed since, never the 13 out of the catalog, and an unverified
    descriptor (not yet backfilled) holds its template."""
    library = {template_id(p): p for p in PRETEXTS}
    stored = [line for line in STORED_TEMPLATES.read_text().split() if line.startswith("tpl-")]
    pool, replaced, gone = [], set(), set()
    for n, t in enumerate(stored):
        entry = library[t]
        assert entry.scenario_type is not None
        admitted = template_companies(entry.verdict, entry.scenario_type).get(t)
        rejected = sorted({o.id for o in ORGANIZATIONS} - (admitted or set()))
        if admitted is None:
            gone.add(t)
            company = rejected[0]
        elif n % 3 == 0 and rejected:
            replaced.add(t)
            company = rejected[0]
        else:
            company = min(admitted)
        if admitted is not None and current_premise(t) != SEEDED_PREMISES[t]:
            replaced.add(t)
        pool.append(
            item(
                f"dev{n}",
                answer=entry.verdict,
                channel=entry.scenario_type,
                template=t,
                organization=company,
            ).model_copy(update={"premise": SEEDED_PREMISES[t]})
        )
    assert len(gone) == 13
    unavailable = unavailable_templates(pool, [])
    left = {t for v in Verdict for c in ScenarioType for t in generatable(v, c, unavailable)}
    catalog = {t for v in Verdict for c in ScenarioType for t in template_catalog(v, c)}
    assert left == (catalog - set(stored)) | replaced
    assert len(catalog - set(stored)) == 90
    assert all(claim_generation(pool, t) == 1 for t in replaced)
    unknown = pool[stored.index(sorted(replaced)[0])].model_copy(
        update={"organization": None, "checked": None, "premise": None}
    )
    assert unknown.template_id in unavailable_templates([unknown], [])
