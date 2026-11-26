"""The one rule for what a learner may be served as new (standing.new_to_learner)."""

from random import Random

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.rounds import compose_round
from phishai.domain.progression.standing import (
    ItemState,
    canonical_seen,
    item_state,
    new_to_learner,
    template_id,
)
from tests.pool_templates import library_templates

from .factories import LEGITIMATE, PHISHING, item

EMAIL = ScenarioType.EMAIL
EASY = dict.fromkeys(ScenarioType, 1)
ALIAS = next(p for p in PRETEXTS if p.alias_of is not None)
TARGET = next(p for p in PRETEXTS if p.id == ALIAS.alias_of)


def _live(item_id: str, answer: Verdict, n: int, channel: ScenarioType = EMAIL) -> PoolItem:
    return item(
        item_id, answer=answer, channel=channel, template=library_templates(answer, channel)[n]
    )


def test_seen_scenarios_and_templates_are_not_new() -> None:
    pool = [_live(f"p{n}", PHISHING, n) for n in range(4)]
    fresh = new_to_learner(pool, {"p0"}, {pool[1].template_id})
    assert [i.id for i in fresh] == ["p2", "p3"]


def test_assessment_items_are_never_new_in_practice() -> None:
    graded = item("a", answer=PHISHING, template=library_templates(PHISHING, EMAIL)[0])
    assert new_to_learner([graded.model_copy(update={"use": ItemUse.ASSESSMENT})], (), ()) == ()


def test_withdrawn_and_unverified_items_are_never_new() -> None:
    """A withdrawn item (here its stored scenario failed the content rules when judged
    again) and one not judged under the rules in force are never served as new; the
    replacement of a withdrawn item, the next claim generation, is."""
    tpl = library_templates(LEGITIMATE, EMAIL)[0]
    rejected = item("old", answer=LEGITIMATE, template=tpl).model_copy(update={"rejected": "x"})
    replacement = item("new", answer=LEGITIMATE, template=tpl).model_copy(update={"generation": 1})
    unverified = _live("u", LEGITIMATE, 1).model_copy(update={"checked": None})
    assert item_state(rejected) is ItemState.WITHDRAWN
    assert item_state(unverified) is ItemState.UNVERIFIED
    assert [i.id for i in new_to_learner([rejected, replacement, unverified], (), ())] == ["new"]
    # A learner who met the withdrawn item met its template: its replacement is not new.
    assert new_to_learner([rejected, replacement], {"old"}, {tpl}) == ()


def test_an_alias_met_stands_for_its_entry_and_an_alias_is_never_new() -> None:
    """An alias duplicates a live entry: a learner who met the alias has met its entry, so
    the entry's item is not new to them; an alias's own item is withdrawn."""
    alias_tpl, target_tpl = template_id(ALIAS), template_id(TARGET)
    assert ALIAS.scenario_type is not None
    assert TARGET.scenario_type is not None
    target = item("t", answer=TARGET.verdict, channel=TARGET.scenario_type, template=target_tpl)
    alias = item("a", answer=ALIAS.verdict, channel=ALIAS.scenario_type, template=alias_tpl)
    assert item_state(target) is ItemState.LIVE
    assert target_tpl in canonical_seen({alias_tpl})
    assert new_to_learner([target, alias], (), ()) == (target,)
    assert new_to_learner([target], (), {alias_tpl}) == ()


def test_a_round_composed_from_what_is_new_never_serves_the_rest() -> None:
    rng = Random(7)
    for seed in range(40):
        live = [_live(f"p{n}", PHISHING, n) for n in range(10)]
        live += [_live(f"l{n}", LEGITIMATE, n) for n in range(10)]
        withdrawn = [
            i.model_copy(update={"id": f"w-{i.id}", "rejected": "x"}) for i in rng.sample(live, 3)
        ]
        seen = {i.id for i in rng.sample(live, 3)}
        plan = compose_round(
            new_to_learner([*live, *withdrawn], seen, ()),
            weak_categories=(),
            tiers=EASY,
            rng=Random(seed),
        )
        served = {i.id for i in plan.items}
        assert not served & seen
        assert not served & {i.id for i in withdrawn}
        assert served
