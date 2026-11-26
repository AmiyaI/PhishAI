from collections import Counter
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from random import Random
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression import rounds as rounds_module
from phishai.domain.progression.items import PoolItem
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
    calibration_of_calls,
    close_round,
    compose_round,
    is_expired,
    open_round,
    start_round,
)
from phishai.domain.progression.standing import NewItems, supply_of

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
    tier: int | None = None,
    rules: RoundRules | None = None,
) -> RoundPlan:
    """The composer's choice from `pool` taken as the items new to the learner, so these
    tests can give it shapes the library cannot make (a template in both classes). Which
    items are new to a learner is standing.new_to_learner's rule, tested in test_standing."""
    return compose_round(
        NewItems(tuple(pool)),
        weak_categories=weak,
        tiers=dict.fromkeys(ScenarioType, tier) if tier else EASY,
        rng=Random(seed),
        rules=rules or RoundRules(),
    )


def counts(plan: RoundPlan) -> Counter[Verdict]:
    return Counter(i.answer for i in plan.items)


# Composition (what a learner can see says nothing about the answers: test_composition_leaks)


def test_a_round_has_eight_items_when_the_pool_offers_them() -> None:
    plan = compose(pool_of(40, 40))
    assert len(plan.items) == 8
    assert len({i.id for i in plan.items}) == 8


def test_the_kinds_are_coins_anything_from_none_to_all_genuine_half_on_average() -> None:
    legit = [counts(compose(pool_of(40, 40), seed=s))[LEGITIMATE] for s in range(4000)]
    assert set(range(1, 8)) <= set(legit) <= set(range(9))
    assert sum(legit) / len(legit) == pytest.approx(4, abs=0.1)
    # Binomial: about 1 round in 128 is all of one kind, 70 in 256 hold exactly 4.
    assert Counter(legit)[4] / len(legit) == pytest.approx(70 / 256, abs=0.03)


def test_the_same_seed_gives_the_same_round_and_seeds_differ() -> None:
    pool = pool_of(40, 40)
    assert compose(pool, seed=3) == compose(pool, seed=3)
    assert len({tuple(i.id for i in compose(pool, seed=s).items) for s in range(20)}) > 15


def test_kinds_are_interleaved_not_grouped() -> None:
    orders = {tuple(i.answer for i in compose(pool_of(40, 40), seed=s).items) for s in range(50)}
    assert len(orders) > 20


def test_a_round_holds_at_most_one_item_of_a_template() -> None:
    siblings = [item(f"p{n}", answer=PHISHING, template="one") for n in range(6)]
    pool = siblings + pool_of(0, 10) + [item(f"q{n}", answer=PHISHING) for n in range(10)]
    for seed in range(20):
        plan = compose(pool, seed=seed)
        assert sum(i.template_id == "one" for i in plan.items) <= 1


def _composed_with(
    monkeypatch: pytest.MonkeyPatch, pool: list[PoolItem], kinds: list[Verdict], **options: object
) -> list[PoolItem]:
    """The round composed with these kinds drawn, one per place in the order the places got
    their channels (the slots), shown in that order: the shuffle after is undone by
    position, so slot k of the result is place k."""
    real = rounds_module.kinds_drawn
    monkeypatch.setattr(
        rounds_module, "kinds_drawn", lambda rng, n: (real(rng, n), list(kinds[:n]))[1]
    )
    shuffle = Random.shuffle
    monkeypatch.setattr(Random, "shuffle", lambda self, x: None)  # no shuffle: slot order
    try:
        return list(compose(pool, **options).items)  # type: ignore[arg-type]
    finally:
        monkeypatch.setattr(Random, "shuffle", shuffle)


def test_the_first_half_of_each_channels_places_take_a_weak_item_whatever_their_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Slots, not kinds: a channel's first half of places (rounded up) take an item carrying
    a weak category when their kind has one, whichever kind each draws, so how many of a
    kind the round holds never changes which items its places take (test_composition_leaks:
    an answered item's red flags would tell it). Genuine items carry no categories."""
    pool = [
        item(
            f"{v.value}{n}",
            answer=v,
            categories=(C.LOOKALIKE_DOMAIN,) if n % 2 and v is PHISHING else (),
        )
        for v in Verdict
        for n in range(40)
    ]
    for bits in range(0, 256, 7):
        kinds = [PHISHING if bits >> k & 1 else LEGITIMATE for k in range(8)]
        placed = _composed_with(monkeypatch, pool, kinds, weak=(C.LOOKALIKE_DOMAIN,))
        assert [i.answer for i in placed] == kinds
        targeted = [C.LOOKALIKE_DOMAIN in i.categories for i in placed]
        assert targeted == [k < 4 and v is PHISHING for k, v in enumerate(kinds)], bits


def test_several_weak_categories_are_taken_in_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    weak = (C.URGENCY_OR_THREAT, C.SENDER_MISMATCH)
    pool = [
        item(f"{v.value}{n}", answer=v, categories=(weak[n % 2],))
        for v in Verdict
        for n in range(40)
    ]
    placed = _composed_with(monkeypatch, pool, [PHISHING] * 8, weak=weak)
    assert [i.categories[0] for i in placed[:4]] == [weak[0], weak[1], weak[0], weak[1]]


def test_an_unavailable_weak_category_is_skipped() -> None:
    pool = [item(f"p{n}", answer=PHISHING, categories=(C.SUSPICIOUS_LINK,)) for n in range(8)] + [
        item(f"l{n}", answer=LEGITIMATE) for n in range(8)
    ]
    plan = compose(pool, weak=(C.UNEXPECTED_ATTACHMENT, C.SUSPICIOUS_LINK))
    assert len(plan.items) == 8


def test_the_focus_share_is_a_parameter() -> None:
    rules = RoundRules(weak_focus_share=Fraction(1))
    pool = [
        item(f"{v.value}{n}", answer=v, categories=(C.CREDENTIAL_REQUEST,) if n % 2 else ())
        for v in Verdict
        for n in range(40)
    ]
    plan = compose(pool, weak=(C.CREDENTIAL_REQUEST,), rules=rules)
    assert all(C.CREDENTIAL_REQUEST in i.categories for i in plan.items)


@pytest.mark.parametrize("tier", [1, 2, 3])
def test_items_are_at_the_preferred_tier(tier: int) -> None:
    pool = [
        item(f"{v.value}{t}-{n}", answer=v, tier=t)
        for v in Verdict
        for t in (1, 2, 3)
        for n in range(10)
    ]
    assert {i.tier for i in compose(pool, tier=tier).items} == {tier}


def test_the_nearest_tier_is_used_when_the_chosen_one_runs_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tier 3 holds two of each kind: each kind's first two slots take them, its others a
    tier away, never two tiers while one tier away is left; a place takes its slot's item
    of the kind it draws, so which tier an answered item shows says nothing about how many
    of its kind the round holds."""
    pool = [item(f"{v.value}3-{n}", answer=v, tier=3) for v in Verdict for n in range(2)]
    pool += [item(f"{v.value}2-{n}", answer=v, tier=2) for v in Verdict for n in range(10)]
    pool += [item(f"{v.value}1-{n}", answer=v, tier=1) for v in Verdict for n in range(10)]
    for bits in range(0, 256, 5):
        kinds = [PHISHING if bits >> k & 1 else LEGITIMATE for k in range(8)]
        placed = _composed_with(monkeypatch, pool, kinds, tier=3)
        assert [i.tier for i in placed] == [3 if k < 2 else 2 for k in range(8)], bits


def test_a_channel_holding_one_kind_gets_no_place_and_a_short_supply_a_smaller_round() -> None:
    """Twenty phishing emails and two genuine ones offer two places; four of each kind in
    calls offer four more: a round of six, never more than two emails."""
    pool = [item(f"p{n}", answer=PHISHING) for n in range(20)]
    pool += [item(f"l{n}", answer=LEGITIMATE) for n in range(2)]
    pool += [
        item(f"v{v.value}{n}", answer=v, channel=ScenarioType.VOICE)
        for v in Verdict
        for n in range(4)
    ]
    pool += [item(f"w{n}", answer=PHISHING, channel=ScenarioType.WEB) for n in range(9)]
    for seed in range(40):
        plan = compose(pool, seed=seed)
        channels = Counter(i.channel for i in plan.items)
        assert len(plan.items) == 6, seed
        assert channels[ScenarioType.EMAIL] == 2
        assert channels[ScenarioType.WEB] == 0


def test_a_pool_short_of_the_smallest_round_gives_an_empty_plan() -> None:
    assert compose([]).items == ()
    five = [item(f"{v.value}{n}", answer=v) for v in Verdict for n in range(5)]
    assert compose(five).items == ()
    assert (
        len(compose([*five, item("p5", answer=PHISHING), item("l5", answer=LEGITIMATE)]).items) == 6
    )


def test_duplicate_ids_in_the_pool_are_used_once() -> None:
    pool = [item("same", answer=PHISHING)] * 6 + [
        item(f"x{v.value}{n}", answer=v) for v in Verdict for n in range(8)
    ]
    for seed in range(10):
        plan = compose(pool, seed=seed)
        assert [i.id for i in plan.items].count("same") <= 1
        assert len(plan.items) == 8


def _random_cells_pool(rng: Random) -> list[PoolItem]:
    return [
        item(f"i{n}", answer=rng.choice(list(Verdict)), tier=rng.randint(1, 2))
        for n in range(rng.randint(0, 30))
    ]


def test_adding_an_item_to_the_pool_never_shrinks_a_round() -> None:
    """An item of a new template only ever adds to a channel, so to the round."""
    rng = Random(5)
    for case in range(400):
        pool = _random_cells_pool(rng)
        extra = item("extra", answer=rng.choice(list(Verdict)), tier=rng.randint(1, 2))
        before, after = compose(pool, seed=case), compose([*pool, extra], seed=case)
        assert len(after.items) >= len(before.items), case


def test_items_of_one_template_count_once_by_the_smallest_id() -> None:
    """The pool holds at most one servable item of a template (a replacement is written
    only once every earlier item is withdrawn: pool.unavailable_templates), so this never
    decides anything in practice; when two are there the smallest id stands for the
    template, for composition and readiness alike."""
    pool = [item(f"x{v.value}{n}", answer=v) for v in Verdict for n in range(6)]
    twin = item("a-twin", answer=PHISHING, tier=3, template=pool[0].template_id)
    supply = supply_of([*pool, twin])
    assert supply.have[ScenarioType.EMAIL, PHISHING] == 6
    assert supply.capacity == 6
    for seed in range(10):
        plan = compose([*pool, twin], seed=seed)
        assert len({i.template_id for i in plan.items}) == len(plan.items) == 6
        assert pool[0] not in plan.items  # the twin, smaller id, stands for the template


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"min_size": 0}, "min_size"),
        ({"size": 5}, "min_size"),
        ({"weak_focus_share": Fraction(3, 2)}, "share"),
        ({"time_limit": timedelta(0)}, "time limit"),
    ],
)
def test_rules_are_validated(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RoundRules(**changes)  # type: ignore[arg-type]


def test_the_default_round_numbers() -> None:
    rules = DEFAULT_ROUND_RULES
    assert (rules.size, rules.min_size, rules.weak_focus_share) == (8, 6, Fraction(1, 2))
    assert rules.time_limit == timedelta(minutes=30)
    assert rules.first_round_items == 12


def test_round_invariants_over_random_pools() -> None:
    rng = Random(42)
    rules = RoundRules()
    for case in range(400):
        pool = [
            item(f"{v.value}{c.value}{t}-{n}", answer=v, channel=c, tier=t)
            for v in Verdict
            for c in ScenarioType
            for t in (1, 2, 3)
            for n in range(rng.choice([0, 0, 1, 2, 4]))
        ]
        pool += rng.sample(pool, min(len(pool), rng.randint(0, 3)))  # some duplicates
        seen = frozenset(i.id for i in pool if rng.random() < 0.3)
        fresh = [i for i in pool if i.id not in seen]
        weak = tuple(rng.sample(CATEGORIES, rng.randint(0, 3)))
        plan = compose(fresh, seed=case, weak=weak, tier=rng.randint(1, 3))
        ids = [i.id for i in plan.items]
        assert len(ids) == len(set(ids)) <= rules.size
        assert set(ids) <= {i.id for i in fresh}
        supply = supply_of(fresh)
        expected = min(rules.size, supply.capacity)
        assert len(ids) == (expected if expected >= rules.min_size else 0), case
        for channel, n in Counter(i.channel for i in plan.items).items():
            assert n <= supply.both(channel), case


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


def test_how_many_of_each_kind_a_round_held_never_decides_whether_it_counts() -> None:
    """The kinds are coins, so a round of six phishing and two genuine items, or of eight
    phishing, is a real round; one of fewer than six items never is."""
    for phishing, legitimate in ((6, 2), (8, 0), (0, 8), (3, 3), (1, 5)):
        status = closed(answers_of([True] * phishing, [True] * legitimate)).status()
        assert status is RoundStatus.COUNTS, (phishing, legitimate)
    for phishing, legitimate in ((2, 2), (3, 2), (5, 0)):
        status = closed(answers_of([True] * phishing, [True] * legitimate)).status()
        assert status is RoundStatus.TOO_SMALL, (phishing, legitimate)


def test_a_round_of_seen_items_is_not_a_real_round() -> None:
    stale = closed(answers_of([True] * 4, [True] * 4, fresh=False))
    assert stale.status() is RoundStatus.TOO_FEW_FRESH
    mixed = closed(
        answers_of([True] * 3, [True] * 2) + answers_of([], [True] * 3, prefix="s", fresh=False)
    )
    assert mixed.status() is RoundStatus.TOO_FEW_FRESH  # only 5 fresh items
    assert len(mixed.fresh) == 5
    six = closed(
        answers_of([True] * 4, [True] * 2) + answers_of([], [True] * 2, prefix="s", fresh=False)
    )
    assert six.status() is RoundStatus.COUNTS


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
        RoundRules(size=2, min_size=1),
        RoundRules(size=6, min_size=6),
        RoundRules(weak_focus_share=Fraction(0)),
        RoundRules(weak_focus_share=Fraction(1)),
    ],
)
def test_round_rules_accept_their_edge_values(rules: RoundRules) -> None:
    assert 1 <= rules.min_size <= rules.size


def test_exactly_the_focus_share_targets_weak_categories(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three weak categories: the first half of the slots (rounded up) take weak items, one
    per category in turn, whatever kinds the round draws; the rest of the channel's order
    fills the others."""
    weak = (C.LOOKALIKE_DOMAIN, C.SENDER_MISMATCH, C.IMPERSONATION)
    weak_items = [
        item(f"w{category.value}{n}", answer=PHISHING, categories=(category,))
        for category in weak
        for n in range(5)
    ]
    plain = [item(f"p{n}", answer=PHISHING) for n in range(10)]
    legit = [item(f"l{n}", answer=LEGITIMATE) for n in range(30)]
    placed = _composed_with(monkeypatch, weak_items + plain + legit, [PHISHING] * 8, weak=weak)
    assert [i.categories[:1] for i in placed] == [
        (weak[0],),
        (weak[1],),
        (weak[2],),
        (weak[0],),
    ] + [()] * 4
    rules = RoundRules(weak_focus_share=Fraction(1))
    placed = _composed_with(
        monkeypatch, weak_items + plain + legit, [PHISHING] * 8, weak=weak, rules=rules
    )
    assert all(i.categories for i in placed)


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


def test_a_round_summary_names_a_lean_only_on_three_answers_of_each_kind() -> None:
    """A round's kinds are coins, so it can hold one genuine item: one slip on it is not a
    lean. Recent answers (getProgression) keep naming one from a single answer of each."""
    one_slip = answers_of((True,) * 7, (False,))
    assert calibration(one_slip).bias is None
    assert calibration(answers_of((True,) * 5, (False, True, True))).bias is Bias.BALANCED
    assert (
        calibration_of_calls([(PHISHING, PHISHING), (LEGITIMATE, PHISHING)]).bias is Bias.CAUTIOUS
    )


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
