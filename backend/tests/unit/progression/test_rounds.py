from collections import Counter
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    Answer,
    Bias,
    ClosedRound,
    Round,
    RoundPlan,
    RoundRules,
    RoundStatus,
    ServedItem,
    calibration,
    close_round,
    compose_round,
    is_expired,
    open_round,
    start_round,
)

from .factories import LEGITIMATE, PHISHING, SLOW, T0, answered, answers_of, closed, item

C = IndicatorCategory
CATEGORIES = list(IndicatorCategory)
EASY = dict.fromkeys(ScenarioType, 1)


def pool_of(phishing: int, legitimate: int, *, seed: int = 0) -> list[PoolItem]:
    """A pool spread over channels, tiers and categories, one template per item."""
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
    seen: Collection[str] = (),
    seen_templates: Collection[str] = (),
    tier: int | None = None,
    rules: RoundRules | None = None,
) -> RoundPlan:
    return compose_round(
        pool,
        weak_categories=weak,
        tiers=dict.fromkeys(ScenarioType, tier) if tier else EASY,
        seen_ids=seen,
        seen_templates=seen_templates,
        rng=Random(seed),
        rules=rules or RoundRules(),
    )


def counts(plan: RoundPlan) -> Counter[Verdict]:
    return Counter(i.answer for i in plan.items)


# Composition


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


def test_seen_scenarios_and_templates_are_never_used() -> None:
    pool = pool_of(10, 10)
    seen = frozenset(i.id for i in pool[:6])
    templates = frozenset(i.template_id for i in pool[10:16])
    plan = compose(pool, seen=seen, seen_templates=templates)
    assert not {i.id for i in plan.items} & seen
    assert not {i.template_id for i in plan.items} & templates
    assert len(plan.items) == 8


def test_a_round_holds_at_most_one_item_of_a_template() -> None:
    siblings = [item(f"p{n}", answer=PHISHING, template="one") for n in range(6)]
    pool = siblings + pool_of(0, 10)
    plan = compose(pool)
    assert sum(i.template_id == "one" for i in plan.items) == 1


def test_assessment_items_are_never_served_in_practice() -> None:
    reserved = [item(f"a{n}", answer=PHISHING, use=ItemUse.ASSESSMENT) for n in range(10)]
    plan = compose(reserved + pool_of(0, 10))
    assert all(i.use is ItemUse.PRACTICE for i in plan.items)
    assert counts(plan)[PHISHING] == 0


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


@pytest.mark.parametrize("tier", [1, 2, 3])
def test_items_are_at_the_preferred_tier(tier: int) -> None:
    assert {i.tier for i in compose(pool_of(60, 60), tier=tier).items} == {tier}


def test_the_nearest_tier_is_used_when_the_chosen_one_runs_out() -> None:
    pool = [item(f"p{n}", answer=PHISHING, tier=3 if n < 2 else 1 + n % 2) for n in range(10)]
    pool += [item(f"l{n}", answer=LEGITIMATE, tier=2) for n in range(10)]
    plan = compose(pool, tier=3)
    phishing_tiers = sorted(i.tier for i in plan.items if i.answer is PHISHING)
    assert phishing_tiers[-2:] == [3, 3]
    assert set(phishing_tiers[:-2]) == {2}


def test_a_short_class_is_reported_and_the_other_takes_up_the_slack() -> None:
    plan = compose(pool_of(20, 2))
    assert counts(plan) == Counter({PHISHING: 5, LEGITIMATE: 2})
    (shortfall,) = plan.shortfalls
    assert (shortfall.verdict, shortfall.available) == (LEGITIMATE, 2)
    assert shortfall.wanted >= 3


def test_an_empty_pool_gives_an_empty_plan_and_says_why() -> None:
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


def test_a_sibling_in_the_other_class_never_takes_the_place_of_a_needed_item() -> None:
    """The composer's form of review Codex 5: with exactly 3 legitimate items, a phishing
    item sharing a template with one of them used to drop that legitimate item whenever
    it was shuffled first, leaving a round that does not count."""
    legitimate = [item(f"l{n}", answer=LEGITIMATE) for n in range(3)]
    phishing = [item(f"p{n}", answer=PHISHING) for n in range(10)]
    sibling = item("twin", answer=PHISHING, template=legitimate[0].template_id)
    for seed in range(30):
        plan = compose([*phishing, *legitimate, sibling], seed=seed)
        assert counts(plan) == Counter({PHISHING: 5, LEGITIMATE: 3}), seed
        assert len({i.template_id for i in plan.items}) == 8


def _sibling_pool(rng: Random) -> list[PoolItem]:
    """Items over few templates, so siblings share templates within and across classes."""
    return [
        item(
            f"i{n}",
            answer=rng.choice(list(Verdict)),
            tier=rng.randint(1, 3),
            template=f"t{rng.randint(0, 9)}",
        )
        for n in range(rng.randint(0, 14))
    ]


def _best_split(pool: list[PoolItem], made: Counter[Verdict], *, seed: int) -> bool:
    """Independently: whether `made` is a best split. By Hall's theorem, p phishing and q
    legitimate items, one per template, exist exactly when p and q are each at most the
    templates of their class and p + q at most all the templates; among those with at
    most 5 of a class and 8 in all, a best split has the most items, then is the nearest
    the wanted split (ties are equally good)."""
    legitimate = Random(seed).randint(3, 5)  # the composer's first draw
    wanted = {PHISHING: 8 - legitimate, LEGITIMATE: legitimate}
    of = {v: {i.template_id for i in pool if i.answer is v} for v in Verdict}
    every = len(of[PHISHING] | of[LEGITIMATE])

    def score(p: int, q: int) -> tuple[int, int]:
        return p + q, -abs(p - wanted[PHISHING]) - abs(q - wanted[LEGITIMATE])

    best = max(
        score(p, q)
        for p in range(min(5, len(of[PHISHING])) + 1)
        for q in range(min(5, len(of[LEGITIMATE])) + 1)
        if p + q <= min(8, every)
    )
    return score(made[PHISHING], made[LEGITIMATE]) == best


def test_adding_an_item_to_the_pool_never_shrinks_a_round() -> None:
    rng = Random(5)
    for case in range(400):
        pool = _sibling_pool(rng)
        extra = item("extra", answer=rng.choice(list(Verdict)), template=f"t{rng.randint(0, 10)}")
        before, after = compose(pool, seed=case), compose([*pool, extra], seed=case)
        assert len(after.items) >= len(before.items), case
        assert _best_split([*pool, extra], counts(after), seed=case), case
        assert len({i.template_id for i in after.items}) == len(after.items)
        for verdict in Verdict:  # a class that was filled still is
            if not any(s.verdict is verdict for s in before.shortfalls):
                assert not any(s.verdict is verdict for s in after.shortfalls), case


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"size": 5}, "min_per_class"),
        ({"min_per_class": 0}, "min_per_class"),
        ({"weak_focus_share": Fraction(3, 2)}, "share"),
        ({"time_limit": timedelta(0)}, "time limit"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RoundRules(**changes)  # type: ignore[arg-type]


def test_the_default_round_numbers() -> None:
    rules = DEFAULT_ROUND_RULES
    assert (rules.size, rules.min_per_class, rules.weak_focus_share) == (8, 3, Fraction(1, 2))
    assert rules.time_limit == timedelta(minutes=30)


def test_round_invariants_over_random_pools() -> None:
    rng = Random(42)
    rules = RoundRules()
    for case in range(400):
        pool = pool_of(rng.randint(0, 12), rng.randint(0, 12), seed=case)
        pool += rng.sample(pool, min(len(pool), rng.randint(0, 3)))  # some duplicates
        seen = frozenset(i.id for i in pool if rng.random() < 0.3)
        weak = tuple(rng.sample(CATEGORIES, rng.randint(0, 3)))
        plan = compose(pool, seed=case, weak=weak, seen=seen, tier=rng.randint(1, 3))
        ids = [i.id for i in plan.items]
        assert len(ids) == len(set(ids)) <= rules.size
        assert not set(ids) & seen
        assert set(ids) <= {i.id for i in pool}
        eligible = Counter(i.answer for i in {i.id: i for i in pool if i.id not in seen}.values())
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


# Playing a round


def served(plan_items: tuple[PoolItem, ...], *, fresh: bool = True) -> list[ServedItem]:
    return [ServedItem(item=i, fresh=fresh) for i in plan_items]


PLAN = compose(pool_of(40, 40))
SERVED = served(PLAN.items)
RIGHT = {s.item.id: Answer(verdict=s.item.answer, seconds_taken=SLOW) for s in SERVED}


def test_a_round_opens_with_an_elapsed_time_limit() -> None:
    new_york = ZoneInfo("America/New_York")
    opened = datetime(2026, 11, 1, 1, 50, tzinfo=new_york)  # clocks go back at 02:00
    round_ = open_round(SERVED, round_id="r1", opened_at=opened)
    assert round_.expires_at - round_.opened_at == timedelta(minutes=30)
    assert round_.opened_at.tzinfo is UTC
    assert round_.expires_at == datetime(2026, 11, 1, 6, 20, tzinfo=UTC)
    assert not is_expired(round_, round_.expires_at)
    assert is_expired(round_, round_.expires_at + timedelta(microseconds=1))


def test_a_round_answered_in_full_before_it_expires_counts() -> None:
    round_ = open_round(SERVED, round_id="r1", opened_at=T0)
    done = close_round(round_, RIGHT, T0 + timedelta(minutes=30))
    assert done.finished
    assert done.status() is RoundStatus.COUNTS
    assert [a.item for a in done.answered] == [s.item for s in SERVED]
    assert all(a.answered and a.correct for a in done.answered)


def test_unanswered_or_late_rounds_are_abandoned() -> None:
    round_ = open_round(SERVED, round_id="r1", opened_at=T0)
    partial = dict(list(RIGHT.items())[:7])
    left = close_round(round_, partial, T0 + timedelta(minutes=5))
    assert left.status() is RoundStatus.ABANDONED
    assert sum(not a.answered for a in left.answered) == 1
    late = close_round(round_, RIGHT, T0 + timedelta(minutes=30, seconds=1))
    assert late.status() is RoundStatus.ABANDONED


def test_a_round_with_too_few_of_a_class_does_not_count() -> None:
    for phishing, legitimate in ((6, 2), (2, 2), (8, 0)):
        status = closed(answers_of([True] * phishing, [True] * legitimate)).status()
        assert status is RoundStatus.TOO_SMALL
    assert closed(answers_of([True] * 3, [True] * 3)).status() is RoundStatus.COUNTS


def test_a_round_of_seen_items_is_not_a_real_round() -> None:
    stale = closed(answers_of([True] * 4, [True] * 4, fresh=False))
    assert stale.status() is RoundStatus.TOO_FEW_FRESH
    mixed = closed(
        answers_of([True] * 4, [True] * 2) + answers_of([], [True] * 2, prefix="s", fresh=False)
    )
    assert mixed.status() is RoundStatus.TOO_FEW_FRESH  # only 2 fresh legitimate items
    assert len(mixed.fresh) == 6


def test_starting_a_round_closes_the_open_one_with_its_unanswered_items() -> None:
    first = open_round(SERVED, round_id="r1", opened_at=T0)
    easy = {key: value for key, value in RIGHT.items() if key in list(RIGHT)[:2]}
    later = T0 + timedelta(minutes=2)
    start = start_round(
        first, easy, served(compose(pool_of(40, 40), seed=9).items), round_id="r2", now=later
    )
    assert start.closed is not None
    assert start.closed.status() is RoundStatus.ABANDONED
    assert start.closed.closed_at == later
    assert sum(a.answered for a in start.closed.answered) == 2
    assert (start.round.id, start.round.opened_at) == ("r2", later)
    assert start_round(None, {}, SERVED, round_id="r3", now=later).closed is None


def test_rounds_validate_their_items_and_answers() -> None:
    with pytest.raises(ValidationError, match="each item once"):
        open_round([*SERVED[:2], SERVED[0]], round_id="r", opened_at=T0)
    twins = [
        ServedItem(item=item("a", template="same"), fresh=True),
        ServedItem(item=item("b", template="same"), fresh=True),
    ]
    with pytest.raises(ValidationError, match="one item of a template"):
        open_round(twins, round_id="r", opened_at=T0)
    with pytest.raises(ValidationError):
        open_round([], round_id="r", opened_at=T0)
    with pytest.raises(ValidationError, match="expires after"):
        Round(id="r", items=tuple(SERVED), opened_at=T0, expires_at=T0)
    round_ = open_round(SERVED, round_id="r", opened_at=T0)
    with pytest.raises(ValueError, match="not in the round"):
        close_round(round_, {"elsewhere": Answer(verdict=PHISHING, seconds_taken=SLOW)}, T0)
    with pytest.raises(ValidationError, match="closes after it opens"):
        close_round(round_, {}, T0 - timedelta(seconds=1))
    with pytest.raises(ValidationError, match="each item once"):
        closed([answered(PHISHING), answered(PHISHING)])
    with pytest.raises(ValidationError):
        Answer(verdict=PHISHING, seconds_taken=float("nan"))


@pytest.mark.parametrize(
    "rules",
    [
        RoundRules(size=2, min_per_class=1),
        RoundRules(size=6, min_per_class=3),
        RoundRules(weak_focus_share=Fraction(0)),
        RoundRules(weak_focus_share=Fraction(1)),
    ],
)
def test_round_rules_accept_their_edge_values(rules: RoundRules) -> None:
    assert rules.size >= 2 * rules.min_per_class


def test_exactly_the_focus_share_targets_weak_categories() -> None:
    """Three weak categories and four phishing slots: two slots (half, rounded up) take
    weak items, one per category in turn, and the rest are filled at the preferred tier."""
    weak_items = [
        item(f"w{category.value}{n}", answer=PHISHING, tier=2, categories=(category,))
        for category in (C.LOOKALIKE_DOMAIN, C.SENDER_MISMATCH, C.IMPERSONATION)
        for n in range(5)
    ]
    plain = [item(f"p{n}", answer=PHISHING) for n in range(10)]
    legit = [item(f"l{n}", answer=LEGITIMATE) for n in range(10)]
    weak = (C.LOOKALIKE_DOMAIN, C.SENDER_MISMATCH, C.IMPERSONATION)
    for seed in range(20):
        plan = compose(weak_items + plain + legit, seed=seed, weak=weak)
        phishing = [i for i in plan.items if i.answer is PHISHING]
        targeted = [i for i in phishing if i.categories]
        assert len(targeted) == -(-len(phishing) // 2)
        assert {i.categories[0] for i in targeted} == set(weak[: len(targeted)])  # in turn


def test_a_one_item_round_opens_but_never_counts() -> None:
    round_ = open_round(SERVED[:1], round_id="r", opened_at=T0)
    done = close_round(round_, dict(list(RIGHT.items())[:1]), T0)
    assert done.status() is RoundStatus.TOO_SMALL


def test_a_closed_round_may_close_the_instant_it_opens_but_must_expire_after() -> None:
    answers = tuple(answers_of([True] * 3, [True] * 3))
    assert closed(answers, minutes=0).closed_at == closed(answers, minutes=0).opened_at
    with pytest.raises(ValidationError, match="expires after it opens"):
        ClosedRound(id="r", answered=answers, opened_at=T0, expires_at=T0, closed_at=T0)


# Feedback


@pytest.mark.parametrize(
    ("phishing", "legitimate", "bias"),
    [
        ((True,) * 4, (False,) * 4, Bias.CAUTIOUS),  # always "phishing"
        ((False,) * 4, (True,) * 4, Bias.TRUSTING),  # always "legitimate"
        ((True,) * 4, (True,) * 4, Bias.BALANCED),
        ((False,) * 4, (False,) * 4, Bias.BALANCED),  # wrong both ways: no lean
        ((True,) * 4, (True, True, True, False), Bias.BALANCED),  # one slip is not a habit
        ((True,) * 3, (True, False, False), Bias.CAUTIOUS),  # 2 of 3 flagged
        ((True,) * 4, (True, True, False, False), Bias.CAUTIOUS),  # a lean of a half
        ((True,) * 3, (True, True, True, True, False), Bias.BALANCED),  # a fifth
        ((True, True, False), (True,) * 5, Bias.BALANCED),  # exactly a third
        ((True,) * 3, (True, True, False), Bias.BALANCED),  # exactly a third, other way
        ((True, False, False), (True,) * 5, Bias.TRUSTING),
    ],
)
def test_the_round_summary_names_the_lean(
    phishing: tuple[bool, ...], legitimate: tuple[bool, ...], bias: Bias
) -> None:
    summary = calibration(answers_of(phishing, legitimate))
    assert summary.bias is bias
    assert (summary.hits, summary.misses) == (sum(phishing), len(phishing) - sum(phishing))
    assert (summary.correct_rejections, summary.false_alarms) == (
        sum(legitimate),
        len(legitimate) - sum(legitimate),
    )
    assert summary.hit_rate == sum(phishing) / len(phishing)
    assert summary.false_alarm_rate == (len(legitimate) - sum(legitimate)) / len(legitimate)


def test_the_summary_counts_answered_items_and_needs_both_classes_for_a_lean() -> None:
    skipped = answered(LEGITIMATE, unanswered=True, item_id="u")
    summary = calibration([*answers_of((True, False), ()), skipped])
    assert (summary.hits, summary.misses, summary.false_alarms) == (1, 1, 0)
    assert (summary.hit_rate, summary.false_alarm_rate, summary.bias) == (0.5, None, None)
    assert calibration([]).bias is None
    assert set(summary.model_dump(mode="json")) == {
        "hits",
        "misses",
        "falseAlarms",
        "correctRejections",
        "hitRate",
        "falseAlarmRate",
        "bias",
    }
