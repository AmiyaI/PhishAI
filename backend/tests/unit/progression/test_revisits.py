"""Spaced revisits: which premises may come back (standing.revisits_for_learner), and how a
round takes them (rounds.compose_revisits).

Each invariant of docs/progression.md, Spaced revisits, has a test here: never the same item
or company of a premise, at least the wait after any meeting, at most the cap of meetings
(however the premise was first met, by any of its items), nothing on the learner's lists,
the shared servable rule, and a round of revisits composed as every round is (channel, then a
coin for the kind, then the item), whose kinds no metadata (when, where, which channel, how
many due) predicts better than a coin; a learner who recognises a story and remembers its
verdict still knows the answer, by design (docs/progression.md, Can a revisit give the
answer away?). How their answers count is in test_revisit_records.py.
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from random import Random

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.rounds import compose_revisits
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    PremiseSeen,
    RevisitCandidate,
    RevisitItems,
    RevisitRules,
    counted,
    new_to_learner,
    premises_seen,
    revisit_due_at,
    revisit_moments,
    revisits_for_learner,
    supply_of,
    template_companies,
    template_id,
)
from tests.pool_templates import library_templates

from .factories import LEGITIMATE, PHISHING, item, other

EMAIL = ScenarioType.EMAIL
WEB, VOICE = ScenarioType.WEB, ScenarioType.VOICE
EASY = dict.fromkeys(ScenarioType, 1)
SEEN_ON = date(2026, 11, 2)
DUE = datetime(2026, 11, 3, tzinfo=UTC) + DEFAULT_REVISIT_RULES.after
ALL = frozenset(ScenarioType)


def _companies(answer: Verdict, template: str) -> list[str]:
    return sorted(template_companies(answer, EMAIL)[template])


def _templates(answer: Verdict, count: int, companies: int = 3) -> list[str]:
    """Catalog templates of the class whose entry admits at least `companies` companies."""
    fitting = [
        t for t in library_templates(answer, EMAIL) if len(_companies(answer, t)) >= companies
    ]
    assert len(fitting) >= count
    return fitting[:count]


def _variants(answer: Verdict, template: str, prefix: str, count: int = 3) -> list[PoolItem]:
    """`count` pool items of one template, each about another company."""
    return [
        item(f"{prefix}{n}", answer=answer, template=template, organization=org)
        for n, org in enumerate(_companies(answer, template)[:count])
    ]


def _history(
    pool: list[PoolItem], seen: list[PoolItem], on: date = SEEN_ON
) -> dict[str, PremiseSeen]:
    return dict(
        premises_seen(
            pool,
            {i.id for i in seen},
            {i.template_id for i in seen},
            {(i.template_id, on) for i in seen},
        )
    )


def _offered(
    pool: list[PoolItem],
    seen: list[PoolItem],
    *,
    now: datetime = DUE,
    on: date = SEEN_ON,
    modules: frozenset[ScenarioType] = ALL,
    in_view: frozenset[str] = frozenset(),
    rules: RevisitRules = DEFAULT_REVISIT_RULES,
) -> RevisitItems:
    return revisits_for_learner(
        pool,
        {i.id for i in seen},
        _history(pool, seen, on),
        now=now,
        modules=modules,
        in_view=in_view,
        rules=rules,
    )


# Which premises may come back


def test_a_premise_comes_back_as_another_item_about_another_company_after_the_wait() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, third = _variants(PHISHING, tpl, "v")
    offered = _offered([first, second, third], [first])
    assert {c.item.id for c in offered} == {second.id, third.id}
    assert all(c.item.organization != first.organization for c in offered)
    # Calendar days from the date it was last met to the date served (the site says "about
    # three weeks ago", never this count as elapsed time), so at
    # least 22 (the wait of 21 days runs from the end of that date).
    assert offered[0].revisit == Revisit(last_seen_on=SEEN_ON, days_since_seen=22)
    assert (DUE.date() - SEEN_ON).days == 22


def test_the_wait_runs_from_the_end_of_the_utc_date_it_was_last_met() -> None:
    """templateDays keeps the UTC date, so the wait runs from the end of that date: at
    least 21 days after the serve whenever on the date it was, and no zone moves it."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "w")
    pool = [first, second]
    assert revisit_due_at(SEEN_ON) == DUE
    assert _offered(pool, [first], now=DUE - timedelta(seconds=1)) == ()
    assert [c.item.id for c in _offered(pool, [first], now=DUE)] == [second.id]
    later = _offered(pool, [first], now=DUE + timedelta(days=9, hours=23))
    assert later[0].revisit.days_since_seen == 31  # served on 2026-12-03


def test_the_wait_counts_from_the_last_meeting_with_any_item_of_the_premise() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, third = _variants(PHISHING, tpl, "x")
    pool = [first, second, third]
    seen = {first.id, second.id}
    met = premises_seen(pool, seen, {tpl}, {(tpl, SEEN_ON), (tpl, SEEN_ON + timedelta(days=10))})
    assert revisits_for_learner(pool, seen, met, now=DUE, modules=ALL, in_view=()) == ()
    on_time = DUE + timedelta(days=10)
    offered = revisits_for_learner(pool, seen, met, now=on_time, modules=ALL, in_view=())
    assert [c.item.id for c in offered] == [third.id]


def test_never_the_same_company_or_item_of_the_premise() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "y")
    same_company = item("y-same", answer=PHISHING, template=tpl, organization=first.organization)
    assert [c.item.id for c in _offered([first, same_company, second], [first])] == [second.id]
    assert _offered([first], [first]) == ()  # the item itself never comes back


def test_a_premise_first_met_by_a_variant_rules_out_that_variants_company() -> None:
    """The first meeting is whichever item of the premise the learner was served (a variant
    stocked later, or the first published withdrawn): every company they met for the premise
    is ruled out, however they first met it, and the item first published comes back as
    another item if its company is free."""
    (tpl,) = _templates(PHISHING, 1)
    original, variant, other_variant = _variants(PHISHING, tpl, "f")
    pool = [original, variant, other_variant]
    offered = _offered(pool, [variant])
    assert {c.item.id for c in offered} == {original.id, other_variant.id}
    assert {c.item.organization for c in offered}.isdisjoint({variant.organization})
    # Met twice (first the variant, then another): the third meeting is the last.
    both = _offered(pool, [variant, other_variant])
    assert [c.item.id for c in both] == [original.id]


def test_a_premise_is_met_at_most_three_times() -> None:
    """Two revisits at most (RevisitRules.per_premise): a premise met three times, by any
    of its items, never comes back."""
    (tpl,) = _templates(PHISHING, 1, companies=4)
    items = _variants(PHISHING, tpl, "z", count=4)
    assert DEFAULT_REVISIT_RULES.per_premise == 2
    assert len(_offered(items, items[:2])) == 2
    assert _offered(items, items[:3]) == ()
    assert _offered(items, items[:1], rules=RevisitRules(per_premise=0)) == ()


def test_a_module_comes_back_only_once_its_history_holds_two_records_of_new_answers() -> None:
    """Revisits refresh a record new items earned, never stand in for it: a module whose
    history holds fewer than 16 new answers of either kind has no revisits, so a record
    is never built from remembered answers alone (remembered revisits can still lift one
    that new answers started: docs/progression.md, The residual risk)."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "h")
    assert _offered([first, second], [first], modules=frozenset()) == ()
    assert DEFAULT_REVISIT_RULES.history_min == 16
    record = md.ModuleRecord()
    for n in range(16):
        for answer in (PHISHING, LEGITIMATE):
            target = item(f"n{n}{answer.value}", answer=answer)
            record = md.record_answer(record, target, correct=True, at=DUE)
    short = record.model_copy(update={"genuine_history": md.History(answered=15, correct=15)})
    assert ln.revisit_modules(ln.LearnerState(modules={EMAIL: record})) == {EMAIL}
    assert ln.revisit_modules(ln.LearnerState(modules={EMAIL: short})) == frozenset()
    # Revisits never add to the history, so they can never open a module to more of them.
    again = md.record_answer(
        short, item("r", answer=LEGITIMATE), correct=True, at=DUE, revisit=True
    )
    assert ln.revisit_modules(ln.LearnerState(modules={EMAIL: again})) == frozenset()


def test_a_premise_on_the_learners_lists_is_not_revisited() -> None:
    """An open fix-it shows its item with the answer, and a pending review can be answered
    again to see it, so a premise still on either list never comes back."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "r")
    assert _offered([first, second], [first], in_view=frozenset({tpl})) == ()
    state = ln.LearnerState(
        reviews=(ln.ReviewEntry(item_id=first.id, missed_at=DUE - timedelta(days=30)),)
    )
    assert ln.templates_in_view(state, {first.id: first}) == {tpl}


def test_revisits_meet_the_servable_rule_new_items_meet() -> None:
    """Withdrawn and unverified items never come back as revisits, as they are never new;
    an assessment item never either."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, third = _variants(PHISHING, tpl, "s")
    withdrawn = second.model_copy(update={"rejected": "x"})
    unverified = third.model_copy(update={"checked": None})
    assert _offered([first, withdrawn, unverified], [first]) == ()
    assessed = third.model_copy(update={"use": "assessment"})
    assert _offered([first, assessed], [first]) == ()


def test_an_unknown_company_rules_nothing_out_so_nothing_comes_back() -> None:
    """When an item of the premise the learner met names no company (a descriptor before
    companies were recorded), no company can be ruled out: fail closed."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "u")
    nameless = first.model_copy(update={"organization": None})
    assert _offered([nameless, second], [nameless]) == ()


def test_a_premise_with_no_served_day_recorded_never_comes_back() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "d")
    met = premises_seen([first, second], {first.id}, {tpl}, ())
    assert met[tpl].last_seen_on is None
    offered = revisits_for_learner(
        [first, second],
        {first.id},
        met,
        now=DUE + timedelta(days=400),
        modules=ALL,
        in_view=(),
    )
    assert offered == ()


def test_an_alias_met_stands_for_its_entry() -> None:
    """A learner who met an alias met its entry: the entry's items are revisits of that
    meeting (another company, after the wait), never new."""
    alias = next(p for p in PRETEXTS if p.alias_of is not None)
    target = next(p for p in PRETEXTS if p.id == alias.alias_of)
    channel = target.scenario_type
    assert channel is not None
    companies = sorted(template_companies(target.verdict, channel)[template_id(target)])
    met = item(
        "alias-met",
        answer=target.verdict,
        channel=channel,
        template=template_id(alias),
        organization=companies[0],
    )
    entry_item = item(
        "entry",
        answer=target.verdict,
        channel=channel,
        template=template_id(target),
        organization=companies[-1],
    )
    seen = {met.id}
    templates = {met.template_id}
    assert new_to_learner([entry_item], seen, templates) == ()
    history = premises_seen([met, entry_item], seen, templates, {(met.template_id, SEEN_ON)})
    offered = revisits_for_learner(
        [met, entry_item], seen, history, now=DUE, modules=ALL, in_view=()
    )
    if len(companies) > 1:
        assert [c.item.id for c in offered] == [entry_item.id]
    else:
        assert offered == ()


def test_the_moments_more_revisits_come_due_are_each_premises_due_time() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "n")
    pool = [first, second]
    history = _history(pool, [first])
    moments = revisit_moments(
        pool,
        {first.id},
        history,
        after=DUE - timedelta(days=5),
        modules=ALL,
        in_view=(),
    )
    assert moments == [DUE]
    assert revisit_moments(pool, {first.id}, history, after=DUE, modules=ALL, in_view=()) == [], (
        "nothing comes due after the last one"
    )


# What an open round of revisits leaves counted


def test_an_open_round_counts_its_unanswered_revisits_as_still_to_come_back() -> None:
    """While a round of revisits is open, the counts a learner reads must not tell a kind
    not yet told (standing.Counted): its unanswered revisit items count as still due, their
    premises still met, and the day they were served on not yet recorded."""
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "o")
    today = DUE.date()
    ids = {first.id, second.id}
    days = {(tpl, SEEN_ON), (tpl, today)}
    read = counted(
        ids,
        {tpl},
        [second],
        served_days=days,
        revisiting={second.id},
        served_on=today,
    )
    assert read.ids == {first.id}
    assert read.templates == {tpl}  # met before: a revisit's premise stays met
    assert read.days == {(tpl, SEEN_ON)}
    met = premises_seen([first, second], read.ids, read.templates, read.days)
    assert met[tpl].last_seen_on == SEEN_ON
    # An unanswered new item is counted as new instead: its premise was not met before.
    fresh = counted({first.id}, {tpl}, [first], served_days={(tpl, today)}, served_on=today)
    assert fresh.ids == frozenset()
    assert fresh.templates == frozenset()
    assert fresh.days == frozenset()


# How a round takes them


def _candidates(spec: dict[tuple[ScenarioType, Verdict], int], prefix: str) -> RevisitItems:
    """Revisit candidates for the composer: `count` premises per (module, kind), each with
    two items, at mixed tiers."""
    out = []
    for (module, kind), count in spec.items():
        for n in range(count):
            for v in range(2):
                target = item(
                    f"{prefix}-{module.value}-{kind.value}-{n}-{v}",
                    answer=kind,
                    channel=module,
                    tier=1 + (n + v) % 3,
                    template=f"t-{prefix}-{module.value}-{kind.value}-{n}",
                )
                out.append(
                    RevisitCandidate(
                        item=target, revisit=Revisit(last_seen_on=SEEN_ON, days_since_seen=22)
                    )
                )
    return RevisitItems(tuple(out))


def _layout(plan_items: tuple[PoolItem, ...]) -> list[tuple[ScenarioType, Verdict]]:
    return sorted((i.channel, i.answer) for i in plan_items)


def _capacity(back: RevisitItems) -> int:
    return supply_of([c.item for c in back]).capacity


def test_a_round_of_revisits_is_revisits_only_and_each_kind_is_a_coin() -> None:
    """Every item of the round is a revisit, so familiarity separates no item from another,
    and the kinds are coins as for any round (docs/progression.md, Rounds): the number of
    genuine items is anything from 0 to the places."""
    back = _candidates(
        {
            (EMAIL, PHISHING): 6,
            (EMAIL, LEGITIMATE): 6,
            (WEB, PHISHING): 3,
            (WEB, LEGITIMATE): 3,
            (VOICE, PHISHING): 4,
        },
        "a",
    )
    genuine = set()
    for seed in range(120):
        plan = compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(seed))
        assert len(plan.items) == 8
        assert set(plan.revisits) == {i.id for i in plan.items}
        assert len({i.template_id for i in plan.items}) == 8
        assert all(i.channel is not VOICE for i in plan.items)  # one kind due: no place
        genuine.add(sum(i.answer is LEGITIMATE for i in plan.items))
    assert genuine >= {2, 3, 4, 5, 6}


def test_a_module_that_offers_one_kind_gives_a_round_none_of_its_items() -> None:
    """At the revisit boundary only a module's first cohort is due, and if that cohort is
    all phishing a returning sign-in page would be phishing without reading it. A module
    offering one kind holds no place in a round of revisits, and with too few places of both
    kinds no round is made at all."""
    back = _candidates({(EMAIL, PHISHING): 4, (EMAIL, LEGITIMATE): 4, (WEB, PHISHING): 6}, "b")
    assert _capacity(back) == 4
    assert compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(1)).items == ()
    more = _candidates({(EMAIL, PHISHING): 8, (EMAIL, LEGITIMATE): 8, (WEB, PHISHING): 4}, "c")
    for seed in range(40):
        plan = compose_revisits(more, weak_categories=(), tiers=EASY, rng=Random(seed))
        assert len(plan.items) == 8
        assert all(i.channel is EMAIL for i in plan.items)


def _mirror(
    spec: dict[tuple[ScenarioType, Verdict], int],
) -> dict[tuple[ScenarioType, Verdict], int]:
    return {(m, other(v)): n for (m, v), n in spec.items()}


def test_where_a_revisit_comes_from_and_how_many_are_due_never_shift_its_kind() -> None:
    """The channels of a round of revisits are the same for what is due and for its mirror,
    every premise's kind swapped, seed for seed: so they are a function of what both kinds
    offer together, never of which kind is due more of, in any module."""
    rng = Random(17)
    compared = 0
    for case in range(150):
        spec = {(m, v): rng.randint(0, 9) for m in ScenarioType for v in Verdict}
        back = _candidates(spec, f"m{case}")
        mirror = _candidates(_mirror(spec), f"r{case}")
        seed = rng.randrange(10_000)
        plan = compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(seed))
        flipped = compose_revisits(mirror, weak_categories=(), tiers=EASY, rng=Random(seed))
        assert len(plan.items) == len(flipped.items)
        assert Counter(i.channel for i in plan.items) == Counter(i.channel for i in flipped.items)
        compared += bool(plan.items)
    assert compared > 60


def test_property_an_adversary_reading_metadata_and_what_is_due_is_no_better_than_a_coin() -> None:
    """The invariant (docs/progression.md, Can a revisit give the answer away?): given all the
    metadata a learner can know before answering (that every item is a returning story, each item's
    module, and even exactly which premises of each kind are due in each module), the chance
    a returning item is phishing is a coin's, whatever is due. The strongest such guesses,
    the kind due more of in the item's module, the kind due fewer of, or always phishing, are
    right half the time (within four standard deviations), and phishing is half of every
    module's revisits."""
    rng = Random(23)
    guesses: Counter[str] = Counter()
    by_module: Counter[tuple[ScenarioType, Verdict]] = Counter()
    total = 0
    for case in range(900):
        # Lopsided on purpose: one kind of a module often due far more than the other.
        spec = {(m, v): rng.choice([0, 1, 2, 3, 6, 12]) for m in ScenarioType for v in Verdict}
        back = _candidates(spec, f"x{case}")
        plan = compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(case))
        for i in plan.items:
            due = {v: spec[i.channel, v] for v in Verdict}
            more = max(Verdict, key=lambda v: (due[v], v is PHISHING))
            guesses["more due"] += i.answer is more
            guesses["fewer due"] += i.answer is other(more)
            guesses["phishing"] += i.answer is PHISHING
            by_module[i.channel, i.answer] += 1
            total += 1
    assert total > 1500
    bound = 4 * (0.25 / total) ** 0.5
    for name, right in guesses.items():
        assert abs(right / total - 0.5) <= bound, (name, right, total)
    for module in ScenarioType:
        n = by_module[module, PHISHING] + by_module[module, LEGITIMATE]
        assert abs(by_module[module, PHISHING] / n - 0.5) <= 4 * (0.25 / n) ** 0.5
