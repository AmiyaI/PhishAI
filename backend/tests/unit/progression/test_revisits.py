"""Spaced revisits: which premises may come back (standing.revisits_for_learner), how a round
takes them (rounds.compose_round), and how their answers count (learner, modules).

Each invariant of docs/progression.md, Spaced revisits, has a test here: never the same item
or company of a premise, at least the wait after any meeting, at most the cap of meetings,
nothing on the learner's lists, the shared servable rule, new items first and only for a
class with nothing new left, the drawn split kept, the label only on a graded answer, the
record but never the history, a missed revisit like any miss, and no check from a revisit.
"""

from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.records import AnswerPhase
from phishai.domain.progression.rounds import ServedItem, can_compose, compose_round
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NO_REVISITS,
    PremiseSeen,
    RevisitItems,
    RevisitRules,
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
BOTH = frozenset(Verdict)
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
    classes: frozenset[Verdict] = BOTH,
    modules: frozenset[ScenarioType] = ALL,
    in_view: frozenset[str] = frozenset(),
    rules: RevisitRules = DEFAULT_REVISIT_RULES,
) -> RevisitItems:
    return revisits_for_learner(
        pool,
        {i.id for i in seen},
        _history(pool, seen, on),
        now=now,
        classes=classes,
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
    assert offered[0].revisit == Revisit(last_seen_on=SEEN_ON, days_since_seen=21)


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
    assert later[0].revisit.days_since_seen == 30


def test_the_wait_counts_from_the_last_meeting_with_any_item_of_the_premise() -> None:
    (tpl,) = _templates(PHISHING, 1)
    first, second, third = _variants(PHISHING, tpl, "x")
    pool = [first, second, third]
    seen = {first.id, second.id}
    met = premises_seen(pool, seen, {tpl}, {(tpl, SEEN_ON), (tpl, SEEN_ON + timedelta(days=10))})
    early = revisits_for_learner(pool, seen, met, now=DUE, classes=BOTH, modules=ALL, in_view=())
    assert early == ()
    on_time = DUE + timedelta(days=10)
    offered = revisits_for_learner(
        pool, seen, met, now=on_time, classes=BOTH, modules=ALL, in_view=()
    )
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


def test_only_the_classes_with_nothing_new_left_are_revisited() -> None:
    (phish,) = _templates(PHISHING, 1)
    (genuine,) = _templates(LEGITIMATE, 1)
    pool = [*_variants(PHISHING, phish, "p"), *_variants(LEGITIMATE, genuine, "g")]
    seen = [pool[0], pool[3]]
    offered = _offered(pool, seen, classes=frozenset({LEGITIMATE}))
    assert {c.item.answer for c in offered} == {LEGITIMATE}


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
        classes=BOTH,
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
        [met, entry_item], seen, history, now=DUE, classes=BOTH, modules=ALL, in_view=()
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
        classes=BOTH,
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
        classes=BOTH,
        modules=ALL,
        in_view=(),
        enough=lambda offered: len(offered) > 1,
    )
    assert never is None


# How a round takes them


def _new(answer: Verdict, count: int, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=answer, template=t)
        for n, t in enumerate(library_templates(answer, EMAIL)[-count:])
    ]


def _revisits(answer: Verdict, count: int, prefix: str) -> tuple[list[PoolItem], RevisitItems]:
    """`count` premises met on SEEN_ON, each with a second item about another company."""
    templates = _templates(answer, count)
    met = [_variants(answer, t, f"{prefix}{n}-")[0] for n, t in enumerate(templates)]
    back = [_variants(answer, t, f"{prefix}{n}-")[1] for n, t in enumerate(templates)]
    return met, _offered(met + back, met)


def test_without_revisits_a_round_is_composed_as_it_always_was() -> None:
    pool = _new(PHISHING, 6, "a") + _new(LEGITIMATE, 6, "b")
    for seed in range(20):
        fresh = new_to_learner(pool, (), ())
        plain = compose_round(fresh, weak_categories=(), tiers=EASY, rng=Random(seed))
        none = compose_round(
            fresh, revisits=NO_REVISITS, weak_categories=(), tiers=EASY, rng=Random(seed)
        )
        assert plain == none
        assert plain.revisits == {}


def test_revisits_fill_only_what_new_items_cannot_and_keep_the_drawn_split() -> None:
    """New items of a class come first; revisits make up the rest of the split drawn, so a
    learner who has used up the genuine class still meets 3 to 5 genuine items, never a
    split they could count on."""
    _, back = _revisits(LEGITIMATE, 6, "g")
    pool = _new(PHISHING, 8, "p") + _new(LEGITIMATE, 1, "n")
    fresh = new_to_learner(pool, (), ())
    splits = set()
    for seed in range(40):
        plan = compose_round(fresh, revisits=back, weak_categories=(), tiers=EASY, rng=Random(seed))
        genuine = [i for i in plan.items if i.answer is LEGITIMATE]
        assert len(plan.items) == 8
        assert all(i.id not in plan.revisits for i in plan.items if i.answer is PHISHING)
        assert any(i.id == "n0" for i in genuine)  # the new genuine item first
        assert set(plan.revisits) == {i.id for i in genuine} - {"n0"}
        assert len({i.template_id for i in plan.items}) == len(plan.items)
        splits.add(len(genuine))
    assert splits == {3, 4, 5}


def test_a_round_of_revisits_alone_counts_like_any_other() -> None:
    _, phishing = _revisits(PHISHING, 5, "p")
    _, genuine = _revisits(LEGITIMATE, 5, "g")
    both = RevisitItems((*phishing, *genuine))
    assert can_compose(new_to_learner([], (), ()), both)
    assert not can_compose(new_to_learner([], (), ()), phishing)
    plan = compose_round(
        new_to_learner([], (), ()), revisits=both, weak_categories=(), tiers=EASY, rng=Random(3)
    )
    assert len(plan.items) == 8
    assert set(plan.revisits) == {i.id for i in plan.items}


def test_adding_new_items_never_shrinks_a_round_with_revisits() -> None:
    _, back = _revisits(LEGITIMATE, 5, "g")
    rng = Random(11)
    for _ in range(60):
        pool = _new(PHISHING, rng.randint(3, 8), "p") + _new(LEGITIMATE, rng.randint(0, 4), "n")
        seed = rng.randrange(1000)
        smaller = compose_round(
            new_to_learner(pool[:-1], (), ()),
            revisits=back,
            weak_categories=(),
            tiers=EASY,
            rng=Random(seed),
        )
        larger = compose_round(
            new_to_learner(pool, (), ()),
            revisits=back,
            weak_categories=(),
            tiers=EASY,
            rng=Random(seed),
        )
        assert len(larger.items) >= len(smaller.items)
        assert len(larger.revisits) <= len(larger.items)


# How their answers count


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
    assert record.phishing_history == md.History()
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
    assert settled.module(EMAIL).phishing_history == md.History()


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


def test_a_check_never_serves_a_revisit() -> None:
    """A fix-it check proves its fix-it on two new items only; a revisit's premise was met,
    so start refuses it as a check item."""
    state, items = _round_state()
    state, _ = ln.answer(state, round_id="r1", item_id=items[0].id, verdict=LEGITIMATE, now=DUE)
    state, _ = ln.close_open_round(state, DUE + timedelta(minutes=1))
    fix_it = state.fix_its[0]
    state, _ = ln.acknowledge_fix_it(state, fix_it.id, DUE)
    later = DUE + timedelta(days=2)
    (tpl,) = [t for t in _templates(PHISHING, 6) if t not in {i.template_id for i in items}][:1]
    first, second, _ = _variants(PHISHING, tpl, "c")
    contrast = _new(LEGITIMATE, 6, "k")[0]
    check = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=second.id, contrast_id=contrast.id)
    served = ln.serve(
        [second, contrast],
        {first.id},
        {first.template_id},
        {second.id: Revisit(last_seen_on=SEEN_ON, days_since_seen=30)},
    )
    with pytest.raises(ValueError, match="check serves its two new items"):
        ln.start(state, served, round_id="check", now=later, check=check)


def test_a_right_revisit_never_lowers_a_score_and_a_wrong_one_never_raises_it() -> None:
    """The direction property of modules, through revisits: random records of new items
    and revisits, then one more revisit answer of either kind, right or wrong, once a
    score is shown (showing a score is not raising one, test_modules.py)."""
    rng = Random(7)
    compared = 0
    for _ in range(400):
        record = md.ModuleRecord()
        stamp = DUE
        for n in range(rng.randint(0, 24)):
            answer = rng.choice([PHISHING, LEGITIMATE])
            target = item(f"h{n}", answer=answer, tier=rng.randint(1, 3))
            record = md.record_answer(
                record, target, correct=rng.random() < 0.8, at=stamp, revisit=rng.random() < 0.5
            )
            stamp += timedelta(minutes=1)
        fix_its = rng.randint(0, 1)
        target = item("last", answer=rng.choice([PHISHING, LEGITIMATE]), tier=rng.randint(1, 3))
        right = md.record_answer(record, target, correct=True, at=stamp, revisit=True)
        wrong = md.record_answer(record, target, correct=False, at=stamp, revisit=True)
        assert right.phishing_history == record.phishing_history
        assert right.genuine_history == record.genuine_history
        before = md.assess(record, fix_its).score
        if before is None:
            continue
        compared += 1
        assert (md.assess(right, fix_its).score or 0) >= before
        assert (md.assess(wrong, fix_its + 1).score or 0) <= before
    assert compared > 100


def test_a_memorising_guesser_never_passes_the_history_bar_with_revisits() -> None:
    """A guesser who answers every revisit right (it remembers the answer it was shown)
    fills the record with right answers, but the history holds its guesses only: the bar
    stays unmet, so the score shows at most 79."""
    rng = Random(5)
    record = md.ModuleRecord()
    stamp = DUE
    for n in range(40):  # guesses on new items, then the library is used up
        answer = PHISHING if n % 2 else LEGITIMATE
        record = md.record_answer(
            record, item(f"g{n}", answer=answer, tier=2), correct=rng.random() < 0.5, at=stamp
        )
    for n in range(16):  # every revisit right
        answer = PHISHING if n % 2 else LEGITIMATE
        target = item(f"r{n}", answer=answer, tier=2)
        record = md.record_answer(record, target, correct=True, at=stamp, revisit=True)
    assessed = md.assess(record, 0)
    assert assessed.raw_score == 100
    assert record.phishing_history.answered + record.genuine_history.answered == 40
    assert not md.history_bar_met(record)
    assert assessed.score == md.DEFAULT_MODULE_RULES.below_pass
