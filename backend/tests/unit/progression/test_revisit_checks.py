"""A fix-it with no new pair left is held a returning pair of spaced revisits, so a mistake
after the library is used up leaves no obligation nothing can clear (docs/progression.md,
Fix-its). A check serves two new items or two revisits, never one of each, and never the
fix-it's own premise."""

from datetime import UTC, date, datetime, timedelta

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NO_REVISITS,
    RevisitItems,
    new_to_learner,
    premises_seen,
    revisits_for_learner,
    template_companies,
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


def _templates(answer: Verdict, count: int) -> list[str]:
    fitting = [t for t in library_templates(answer, EMAIL) if len(_companies(answer, t)) >= 3]
    assert len(fitting) >= count
    return fitting[:count]


def _variants(answer: Verdict, template: str, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=answer, template=template, organization=org)
        for n, org in enumerate(_companies(answer, template)[:3])
    ]


def _offered(pool: list[PoolItem], seen: list[PoolItem]) -> RevisitItems:
    return revisits_for_learner(
        pool,
        {i.id for i in seen},
        premises_seen(
            pool,
            {i.id for i in seen},
            {i.template_id for i in seen},
            {(i.template_id, SEEN_ON) for i in seen},
        ),
        now=DUE,
        modules=ALL,
        in_view=(),
    )


def _new(answer: Verdict, count: int, prefix: str) -> list[PoolItem]:
    return [
        item(f"{prefix}{n}", answer=answer, template=t)
        for n, t in enumerate(library_templates(answer, EMAIL)[-count:])
    ]


def _missed_fix_it() -> tuple[ln.LearnerState, list[PoolItem], fx.FixIt]:
    """A learner who missed the first of eight items of a round of new ones, and saw why."""
    items = [item(f"p{n}", answer=PHISHING, tier=2) for n in range(4)] + [
        item(f"g{n}", answer=LEGITIMATE, tier=2) for n in range(4)
    ]
    state, _ = ln.start(ln.LearnerState(), ln.serve(items, set(), set()), round_id="r1", now=DUE)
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
    # Revisits never enter the record or the history in a check, as no check answer does.
    assert state.module(EMAIL) == before


def test_a_fix_it_with_no_new_pair_left_is_held_a_returning_pair() -> None:
    """A mistake after the library is used up left a fix-it no check could ever clear
    (the second review, finding 2). With no new pair left it is held two revisits, one
    similar and one of the other kind, never its own premise; a new pair, while one is
    left, always comes first."""
    state, items, fix_it = _missed_fix_it()
    used = {i.template_id for i in items}
    met_p, back_p = _returning(PHISHING, "h", used)
    met_g, back_g = _returning(LEGITIMATE, "j", used)
    own = items[0].model_copy(update={"id": "own-variant", "organization": "zz"})
    pool = [met_p, back_p, met_g, back_g, items[0], own]
    returning = _offered(pool, [met_p, met_g, items[0]])
    assert {c.item.id for c in returning} >= {back_p.id, back_g.id}
    held = fx.holds(state.fix_its, new_to_learner([], (), ()), EASY, returning=returning)
    pair = held[fix_it.id]
    assert {pair.similar.id, pair.contrast.id} == {back_p.id, back_g.id}
    assert pair.similar.answer is fix_it.kind
    assert pair.returning
    assert set(pair.revisits) == {back_p.id, back_g.id}
    assert own.template_id == fix_it.template_id  # its own premise is never one of them
    new_p, new_g = _new(PHISHING, 1, "np")[0], _new(LEGITIMATE, 1, "ng")[0]
    with_new = fx.holds(
        state.fix_its, new_to_learner([new_p, new_g], (), ()), EASY, returning=returning
    )
    assert not with_new[fix_it.id].returning
    assert fx.holds(state.fix_its, new_to_learner([], (), ()), EASY, returning=NO_REVISITS) == {}


def test_two_fix_its_never_hold_the_same_returning_item() -> None:
    state, items, _ = _missed_fix_it()
    second_item = items[1]
    used = {i.template_id for i in items}
    met_p, back_p = _returning(PHISHING, "t", used)
    met_g, back_g = _returning(LEGITIMATE, "u", used)
    pool = [met_p, back_p, met_g, back_g]
    returning = _offered(pool, [met_p, met_g])
    both = (
        *state.fix_its,
        fx.open_fix_it(
            second_item,
            cause=fx.FixItCause.WRONG,
            at=DUE,
            zone=state.zone,
            round_id="r1",
            verdict=other(second_item.answer),
        ),
    )
    held = fx.holds(both, new_to_learner([], (), ()), EASY, returning=returning)
    used_ids = [i.id for pair in held.values() for i in pair.items]
    assert len(used_ids) == len(set(used_ids))
    assert len(held) == 1  # the one pair there is goes to the oldest fix-it
