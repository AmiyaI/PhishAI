"""Spaced revisits: which premises may come back (standing.revisits_for_learner), how a round
takes them (rounds.compose_round), and how their answers count (learner, modules).

Each invariant of docs/progression.md, Spaced revisits, has a test here: never the same item
or company of a premise, at least the wait after any meeting, at most the cap of meetings,
nothing on the learner's lists, the shared servable rule, a round of revisits only, whose
kinds nothing seen before answering predicts better than the round's split, the record
but never the history or the new answers 100 needs, a missed revisit like any miss, and a
returning pair for a fix-it check only when no new pair is left.
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.records import AnswerPhase
from phishai.domain.progression.rounds import (
    ServedItem,
    can_compose_revisits,
    compose_revisits,
)
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NO_REVISITS,
    PremiseSeen,
    RevisitCandidate,
    RevisitItems,
    RevisitRules,
    balanced_capacity,
    new_to_learner,
    next_revisit_at,
    premises_seen,
    revisit_due_at,
    revisits_for_learner,
    template_companies,
    template_id,
)
from tests.pool_templates import library_templates

from .factories import LEGITIMATE, PHISHING, item, other

EMAIL = ScenarioType.EMAIL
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
    pool = [first, second, third]
    offered = _offered(pool, [first])
    assert {c.item.id for c in offered} == {second.id, third.id}
    assert all(c.item.organization != first.organization for c in offered)
    # "N days ago": calendar days from the date it was last met to the date served, so at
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
    early = revisits_for_learner(pool, seen, met, now=DUE, modules=ALL, in_view=())
    assert early == ()
    on_time = DUE + timedelta(days=10)
    offered = revisits_for_learner(pool, seen, met, now=on_time, modules=ALL, in_view=())
    assert [c.item.id for c in offered] == [third.id]


def test_never_the_same_company_or_item_of_the_premise() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "y")
    same_company = item("y-same", answer=PHISHING, template=tpl, organization=first.organization)
    pool = [first, same_company, second]
    assert [c.item.id for c in _offered(pool, [first])] == [second.id]
    assert _offered([first], [first]) == ()  # the item itself never comes back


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
    history holds fewer than 16 new answers of either kind (a guesser whose misses held
    the library back) has no revisits, so remembered answers cannot fill a record that a
    small, lucky history let past the bar."""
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


def test_the_next_revisit_is_the_first_due_time_that_offers_enough() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "n")
    pool = [first, second]
    history = _history(pool, [first])
    soon = next_revisit_at(
        pool,
        {first.id},
        history,
        after=DUE - timedelta(days=5),
        modules=ALL,
        in_view=(),
        enough=bool,
    )
    assert soon == DUE
    never = next_revisit_at(
        pool,
        {first.id},
        history,
        after=DUE - timedelta(days=5),
        modules=ALL,
        in_view=(),
        enough=lambda offered: len(offered) > 1,
    )
    assert never is None


# How a round takes them


def _candidates(spec: dict[tuple[ScenarioType, Verdict], int], prefix: str) -> RevisitItems:
    """Revisit candidates for the composer: `count` premises per (module, kind), each with
    two items, at mixed tiers (the composer reads only module, kind, template, tier and
    categories)."""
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


WEB, VOICE = ScenarioType.WEB, ScenarioType.VOICE


def test_a_round_of_revisits_is_revisits_only_and_keeps_the_drawn_split() -> None:
    """Every item of the round is a revisit, so recognising one story says nothing about
    it the others do not share, and the split of 3 to 5 genuine items is drawn as for any
    round, never left to what is due."""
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
    splits = set()
    for seed in range(60):
        plan = compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(seed))
        assert len(plan.items) == 8
        assert set(plan.revisits) == {i.id for i in plan.items}
        assert len({i.template_id for i in plan.items}) == 8
        splits.add(sum(i.answer is LEGITIMATE for i in plan.items))
    assert splits == {3, 4, 5}


def test_a_module_that_offers_one_kind_gives_a_round_none_of_its_items() -> None:
    """Codex's reproduction: at the revisit boundary only a module's first cohort is due,
    and if that cohort is all phishing a returning sign-in page would be phishing without
    reading it. A module offering one kind holds no place in a round of revisits, and
    with too few places of both kinds no round is made at all."""
    back = _candidates({(EMAIL, PHISHING): 4, (EMAIL, LEGITIMATE): 4, (WEB, PHISHING): 6}, "b")
    assert balanced_capacity(c.item for c in back) == {EMAIL: 4, WEB: 0, VOICE: 0}
    assert not can_compose_revisits(back)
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
    """The layout of a round of revisits (how many items of each module and kind) is the
    same for what is due and for its mirror, every premise's kind swapped, seed for seed:
    so it is a function of what both kinds offer together, never of which kind is due
    more of, in any module. A learner who knows exactly what is due learns nothing from
    an item's module about its kind."""
    rng = Random(17)
    compared = 0
    for case in range(150):
        spec = {(m, v): rng.randint(0, 9) for m in ScenarioType for v in Verdict}
        back = _candidates(spec, f"m{case}")
        mirror = _candidates(_mirror(spec), f"r{case}")
        if not can_compose_revisits(back):
            assert not can_compose_revisits(mirror)
            continue
        seed = rng.randrange(10_000)
        plan = compose_revisits(back, weak_categories=(), tiers=EASY, rng=Random(seed))
        flipped = compose_revisits(mirror, weak_categories=(), tiers=EASY, rng=Random(seed))
        assert _layout(plan.items) == _layout(flipped.items)
        compared += 1
    assert compared > 60


def test_property_an_adversary_who_knows_what_is_due_does_no_better_than_the_split() -> None:
    """The invariant (docs/progression.md, Can a revisit give the answer away?): given all a
    learner can know before answering (that every item is a returning story, each item's
    module, and even exactly which premises of each kind are due in each module), the
    chance a returning item is phishing is the round's split, whatever is due. The
    strongest such guesses, the kind due more of in the item's module, or the kind due
    fewer of, or always phishing, are right half the time (within four standard
    deviations), and phishing is half of every module's revisits."""
    rng = Random(23)
    guesses: Counter[str] = Counter()
    by_module: Counter[tuple[ScenarioType, Verdict]] = Counter()
    total = 0
    for case in range(900):
        # Lopsided on purpose: one kind of a module often due far more than the other.
        spec = {(m, v): rng.choice([0, 1, 2, 3, 6, 12]) for m in ScenarioType for v in Verdict}
        back = _candidates(spec, f"x{case}")
        if not can_compose_revisits(back):
            continue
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


# How their answers count


def _new(answer: Verdict, count: int, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=answer, template=t)
        for n, t in enumerate(library_templates(answer, EMAIL)[-count:])
    ]


def _counts(history: md.History) -> tuple[int, int, int]:
    return (history.answered, history.correct, history.harder_correct)


def _served_round(
    revisit_items: list[PoolItem], new_items: list[PoolItem], seen: list[PoolItem]
) -> tuple[ServedItem, ...]:
    marks = {i.id: Revisit(last_seen_on=SEEN_ON, days_since_seen=21) for i in revisit_items}
    return ln.serve(
        [*revisit_items, *new_items],
        {i.id for i in seen},
        {i.template_id for i in seen},
        marks,
    )


def _round_state(*, seen_kind: Verdict = PHISHING) -> tuple[ln.LearnerState, list[PoolItem]]:
    templates = _templates(seen_kind, 4)
    seen = [_variants(seen_kind, t, f"m{n}-")[0] for n, t in enumerate(templates)]
    back = [_variants(seen_kind, t, f"m{n}-")[1] for n, t in enumerate(templates)]
    fresh = _new(other(seen_kind), 4, "f")
    state, _ = ln.start(ln.LearnerState(), _served_round(back, fresh, seen), round_id="r1", now=DUE)
    return state, back + fresh


def test_serving_marks_revisits_and_refuses_one_that_is_not() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, _ = _variants(PHISHING, tpl, "q")
    (served,) = _served_round([second], [], [first])
    assert (served.fresh, served.revisit is not None, served.counts_as_new) == (False, True, True)
    with pytest.raises(ValueError, match="revisit"):
        _served_round([second], [], [])  # never met: new, not a revisit
    with pytest.raises(ValueError, match="revisit"):
        _served_round([first], [], [first])  # the item itself
    with pytest.raises(ValueError, match="never fresh"):
        ServedItem(
            item=second, fresh=True, revisit=Revisit(last_seen_on=SEEN_ON, days_since_seen=1)
        )


def test_a_revisits_first_answer_counts_in_the_record_but_never_the_history() -> None:
    """It pays as a new item's, enters the module's record and is logged as a revisit, but
    the history (the bar that 80 needs, and the harder answers 100 needs) is earned on new
    items only, so remembering premises can lift neither."""
    state, items = _round_state()
    revisit = items[0]
    state, outcome = ln.answer(state, round_id="r1", item_id=revisit.id, verdict=PHISHING, now=DUE)
    record = state.module(EMAIL)
    assert outcome.recorded.xp > 0
    assert outcome.recorded.module is not None
    assert outcome.recorded.module.counted
    assert [(a.item_id, a.revisit) for a in record.phishing] == [(revisit.id, True)]
    assert _counts(record.phishing_history) == (0, 0, 0)
    # From the first revisit on, the run of right new answers is counted apart: none yet.
    assert record.phishing_history.new_run == 0
    (entry,) = state.outbox.answers
    assert (entry.phase, entry.new, entry.counted) == (AnswerPhase.FIRST, False, True)
    assert entry.revisit == Revisit(last_seen_on=SEEN_ON, days_since_seen=21)
    assert entry.rules_version == md.RULES_VERSION == 2


def test_a_missed_revisit_opens_a_fix_it_like_any_miss_and_settles_as_wrong() -> None:
    state, items = _round_state()
    state, _ = ln.answer(state, round_id="r1", item_id=items[0].id, verdict=LEGITIMATE, now=DUE)
    assert [f.id for f in state.fix_its] == [items[0].id]
    settled, closed = ln.settle(state, DUE + timedelta(hours=1))
    assert closed is not None
    unanswered = [e for e in settled.outbox.answers if e.phase is AnswerPhase.UNANSWERED]
    assert all(e.counted for e in unanswered)
    assert {e.item_id for e in unanswered if e.revisit} == {i.id for i in items[1:4]}
    assert {f.id for f in settled.fix_its} == {i.id for i in items}
    assert _counts(settled.module(EMAIL).phishing_history) == (0, 0, 0)


def test_a_round_with_revisits_counts_and_pays_its_bonus() -> None:
    state, items = _round_state()
    for n, target in enumerate(items):
        state, _ = ln.answer(
            state,
            round_id="r1",
            item_id=target.id,
            verdict=target.answer,
            now=DUE + timedelta(seconds=n + 1),
        )
    state, record = ln.close_open_round(state, DUE + timedelta(minutes=1))
    assert record is not None
    assert record.summary.status.value == "counts"
    assert record.summary.xp.completion_bonus > 0


def _missed_fix_it() -> tuple[ln.LearnerState, list[PoolItem], fx.FixIt]:
    state, items = _round_state()
    state, _ = ln.answer(state, round_id="r1", item_id=items[0].id, verdict=LEGITIMATE, now=DUE)
    state, _ = ln.close_open_round(state, DUE + timedelta(minutes=1))
    fix_it = next(f for f in state.fix_its if f.id == items[0].id)
    state, _ = ln.acknowledge_fix_it(state, fix_it.id, DUE)
    return state, items, fix_it


def _returning(answer: Verdict, prefix: str, avoid: set[str]) -> tuple[PoolItem, PoolItem]:
    """A premise met on SEEN_ON (first) and another item of it about another company."""
    tpl = next(t for t in _templates(answer, 12) if t not in avoid)
    first, second, _ = _variants(answer, tpl, prefix)
    return first, second


def test_a_check_serves_two_new_items_or_a_returning_pair_never_one_of_each() -> None:
    """A check of one new item and one revisit would say which is which (the familiar one
    is of the kind the learner has used up), and a check of the fix-it's own premise would
    be answered from the fix-it list: start refuses both. Two revisits of other premises
    (a returning pair, fixits.holds) are a check."""
    state, items, fix_it = _missed_fix_it()
    later = DUE + timedelta(days=2)
    used = {i.template_id for i in items}
    met_p, back_p = _returning(PHISHING, "c", used)
    met_g, back_g = _returning(LEGITIMATE, "k", used)
    seen = {met_p.id, met_g.id}
    seen_templates = {met_p.template_id, met_g.template_id}
    marks = {i.id: Revisit(last_seen_on=SEEN_ON, days_since_seen=30) for i in (back_p, back_g)}
    contrast = _new(LEGITIMATE, 6, "n")[0]
    mixed = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=back_p.id, contrast_id=contrast.id)
    served = ln.serve([back_p, contrast], seen, seen_templates, {back_p.id: marks[back_p.id]})
    with pytest.raises(ValueError, match="returning pair"):
        ln.start(state, served, round_id="check", now=later, check=mixed)
    own = items[0].model_copy(update={"id": "own-again", "organization": "x"})
    of_own = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=own.id, contrast_id=back_g.id)
    served = ln.serve(
        [own, back_g],
        seen | {items[0].id},
        seen_templates | {items[0].template_id},
        {own.id: marks[back_p.id], back_g.id: marks[back_g.id]},
    )
    with pytest.raises(ValueError, match="returning pair"):
        ln.start(state, served, round_id="check", now=later, check=of_own)
    returning = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=back_p.id, contrast_id=back_g.id)
    served = ln.serve([back_g, back_p], seen, seen_templates, marks)
    state, _ = ln.start(state, served, round_id="check", now=later, check=returning)
    before = state.module(EMAIL)
    for n, target in enumerate((back_g, back_p)):
        state, outcome = ln.answer(
            state,
            round_id="check",
            item_id=target.id,
            verdict=target.answer,
            now=later + timedelta(seconds=n + 1),
        )
        assert outcome.recorded.xp == 0
    assert outcome.recorded.module is not None
    assert outcome.recorded.module.fix_it_cleared
    assert all(f.id != fix_it.id for f in state.fix_its)
    # Revisits never enter the history, in a check as anywhere.
    after = state.module(EMAIL)
    assert _counts(after.phishing_history) == _counts(before.phishing_history)
    assert _counts(after.genuine_history) == _counts(before.genuine_history)


def test_a_fix_it_with_no_new_pair_left_is_held_a_returning_pair() -> None:
    """Codex's second reproduction: a mistake after the library is used up left a fix-it no
    check could ever clear. With no new pair left it is held two revisits of its module, one
    similar and one of the other kind, never its own premise; a new pair, while one is left,
    always comes first."""
    state, items, fix_it = _missed_fix_it()
    used = {i.template_id for i in items}
    met_p, back_p = _returning(PHISHING, "h", used)
    met_g, back_g = _returning(LEGITIMATE, "j", used)
    own = items[0].model_copy(update={"id": "own-variant", "organization": "zz"})
    pool = [met_p, back_p, met_g, back_g, items[0], own]
    seen = [met_p, met_g, items[0]]
    returning = _offered(pool, seen)
    assert {c.item.id for c in returning} >= {back_p.id, back_g.id}
    tiers = EASY
    held = fx.holds(state.fix_its, new_to_learner([], (), ()), tiers, returning)
    pair = held[fix_it.id]
    assert {pair.similar.id, pair.contrast.id} == {back_p.id, back_g.id}
    assert pair.similar.answer is fix_it.kind
    assert pair.returning
    assert set(pair.revisits) == {back_p.id, back_g.id}
    assert own.template_id == fix_it.template_id  # its own premise is never one of them
    new_p, new_g = _new(PHISHING, 1, "np")[0], _new(LEGITIMATE, 1, "ng")[0]
    with_new = fx.holds(state.fix_its, new_to_learner([new_p, new_g], (), ()), tiers, returning)
    assert not with_new[fix_it.id].returning
    assert fx.holds(state.fix_its, new_to_learner([], (), ()), tiers, NO_REVISITS) == {}


_STATUS_ORDER = list(md.ModuleStatus)


def _random_record(rng: Random, stamp: datetime) -> md.ModuleRecord:
    """New answers, revisits and fix-it check answers in random order, as a learner who
    has used up the library and kept playing leaves them."""
    record = md.ModuleRecord()
    for n in range(rng.randint(0, 40)):
        target = item(f"h{n}", answer=rng.choice([PHISHING, LEGITIMATE]), tier=rng.randint(1, 3))
        correct = rng.random() < 0.85
        kind = rng.choice(["new", "new", "revisit", "check"])
        if kind == "check":
            record = md.record_check_answer(record, target, correct=correct)
        else:
            record = md.record_answer(
                record, target, correct=correct, at=stamp, revisit=kind == "revisit"
            )
        stamp += timedelta(minutes=1)
    return record


@pytest.mark.parametrize("kind", ["new", "revisit", "check"])
def test_property_a_right_answer_never_lowers_a_score_and_a_wrong_one_never_raises_it(
    kind: str,
) -> None:
    """The direction property of modules through revisits, check answers in the history and
    the run of right new answers 100 needs (History.new_run): random records of all three,
    then one more answer of `kind`, right or wrong; a wrong new answer or revisit opens a
    fix-it. Score and status, once a score is shown (showing one is not raising it,
    test_modules.py)."""
    rng = Random(f"direction-{kind}")
    compared = 0
    for _ in range(1500):
        record = _random_record(rng, DUE)
        fix_its = rng.randint(0, 1)
        target = item("last", answer=rng.choice([PHISHING, LEGITIMATE]), tier=rng.randint(1, 3))
        if kind == "check":
            right = md.record_check_answer(record, target, correct=True)
            wrong = md.record_check_answer(record, target, correct=False)
            opened = 0
        else:
            revisit = kind == "revisit"
            right = md.record_answer(record, target, correct=True, at=DUE, revisit=revisit)
            wrong = md.record_answer(record, target, correct=False, at=DUE, revisit=revisit)
            opened = 1
        if kind == "revisit":
            assert _counts(right.phishing_history) == _counts(record.phishing_history)
            assert _counts(right.genuine_history) == _counts(record.genuine_history)
        before = md.assess(record, fix_its)
        if before.score is None:
            continue
        compared += 1
        up, down = md.assess(right, fix_its), md.assess(wrong, fix_its + opened)
        assert (up.score or 0) >= before.score
        assert (down.score or 0) <= before.score
        rank = _STATUS_ORDER.index
        assert rank(up.status_now) >= rank(before.status_now)
        assert rank(down.status_now) <= rank(before.status_now)
    assert compared > 600


def _clean_module(stamp: datetime) -> md.ModuleRecord:
    """A module past the history bar and the harder answers: 24 right new answers of each
    kind, at tier 2."""
    record = md.ModuleRecord()
    for n in range(24):
        for answer in (PHISHING, LEGITIMATE):
            target = item(f"c{n}{answer.value}", answer=answer, tier=2)
            record = md.record_answer(record, target, correct=True, at=stamp)
    return record


def test_100_needs_the_last_8_new_answers_of_each_kind_right_which_revisits_never_count() -> None:
    """Review B2: a learner who keeps notes answers every revisit right, so revisits alone
    could push a new mistake out of the record and give the permanent Mastered on
    remembered premises. 100 also needs the last 8 new first answers of each kind right,
    counted where revisits never reach (History.new_run): a clean record of revisits after
    a new mistake shows 87, and 8 right new answers of that kind then give 100."""
    record = _clean_module(DUE)
    slip = item("slip", answer=LEGITIMATE, tier=2)
    record = md.record_answer(record, slip, correct=False, at=DUE)
    for n in range(8):  # remembered: every revisit right, the slip pushed out
        target = item(f"r{n}", answer=LEGITIMATE, tier=2)
        record = md.record_answer(record, target, correct=True, at=DUE, revisit=True)
    assessed = md.assess(record, 0)
    assert assessed.raw_score == 100
    assert assessed.score == md.DEFAULT_MODULE_RULES.capped_score
    assert md.CapReason.NEW_ANSWERS_NEEDED in assessed.cap_reasons
    assert (assessed.missing.new_genuine, assessed.missing.new_phishing) == (8, 0)
    for n in range(7):
        target = item(f"g{n}", answer=LEGITIMATE, tier=2)
        record = md.record_answer(record, target, correct=True, at=DUE)
    assert md.assess(record, 0).missing.new_genuine == 1
    record = md.record_answer(record, item("g7", answer=LEGITIMATE, tier=2), correct=True, at=DUE)
    assessed = md.assess(record, 0)
    assert (assessed.score, assessed.cap_reasons) == (100, ())


def test_without_revisits_the_new_answers_rule_is_the_record_itself() -> None:
    """Until a revisit enters a kind's record, the run is read from the record (which then
    holds new answers only) and nothing is stored: a learner never served a revisit is
    stored as before 1.9.0, and 100 means exactly what it meant."""
    record = _clean_module(DUE)
    assert record.phishing_history.new_run is None
    assert record.genuine_history.new_run is None
    assert md.new_answers_right(record, PHISHING) == 8
    assessed = md.assess(record, 0)
    assert (assessed.score, assessed.cap_reasons) == (100, ())
    assert "newRun" not in record.model_dump_json()


def test_property_revisits_never_carry_a_guesser_past_the_history_bar() -> None:
    """A guesser who answers every revisit right (it remembers the answer it was shown) fills
    the record with right answers, but the history holds its guesses only: over many
    guessers, the bar is met with the revisits exactly when it was met without them, so a
    guesser whose guesses did not pass it shows at most 79 whatever it remembers. (The
    named review nit: this was one seeded case.)"""
    rng = Random(5)
    capped = 0
    for _ in range(300):
        record = md.ModuleRecord()
        stamp = DUE
        for n in range(rng.randint(16, 60)):  # guesses on new items, then the library is used up
            answer = PHISHING if n % 2 else LEGITIMATE
            target = item(f"g{n}", answer=answer, tier=2)
            record = md.record_answer(record, target, correct=rng.random() < 0.5, at=stamp)
        guessed = md.history_bar_met(record)
        for n in range(16):  # every revisit right
            answer = PHISHING if n % 2 else LEGITIMATE
            target = item(f"r{n}", answer=answer, tier=2)
            record = md.record_answer(record, target, correct=True, at=stamp, revisit=True)
        assessed = md.assess(record, 0)
        assert assessed.raw_score == 100
        assert md.history_bar_met(record) is guessed
        if not guessed:
            assert assessed.score == md.DEFAULT_MODULE_RULES.below_pass
            capped += 1
    assert capped > 250
