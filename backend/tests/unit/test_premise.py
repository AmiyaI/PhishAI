"""A pool item is tied to the version of the entry it was written from
(pretext_model.premise_fingerprint, PoolItem.premise): the fingerprint covers exactly what
the plan and the prompt read from an entry, so a correction to any of it withdraws the
items written before it, and nothing else does."""

from dataclasses import fields, replace
from random import Random
from typing import ClassVar

from phishai.domain.generation import build_generation_prompt, plan_for, plannable
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretext_model import (
    PREMISE_ATTRIBUTES,
    Ask,
    Pretext,
    premise_fingerprint,
    premise_view,
)
from phishai.domain.pretexts import PRETEXTS
from tests.plans import pretext


class _Reading(Pretext):
    """An entry that records the attributes read from it from outside (a property counts
    as itself, not as the fields it derives from), while `recording` is on."""

    __slots__ = ()
    read: ClassVar[set[str]] = set()
    recording: ClassVar[list[int]] = [0]  # >0: on; a property in progress turns it off

    def __getattribute__(self, name: str) -> object:
        cls = type(self)
        on = cls.recording[0] > 0
        if on and not name.startswith("__"):
            cls.read.add(name)
        derived = isinstance(getattr(cls, name, None), property)
        if on and derived:
            cls.recording[0] = -cls.recording[0]
        try:
            return super().__getattribute__(name)
        finally:
            if on and derived:
                cls.recording[0] = -cls.recording[0]


def _read_by_the_plan_and_the_prompt() -> set[str]:
    """Every attribute plan_for and build_generation_prompt read from an entry, over every
    pairing a plan can make (each live entry, each company and difficulty plannable)."""
    _Reading.read.clear()
    for p in PRETEXTS:
        if not p.live or p.scenario_type is None:
            continue
        low, high = p.difficulty
        for difficulty in range(low, high + 1):
            for org_id in sorted(plannable(p.scenario_type, p.verdict, difficulty).get(p, ())):
                entry = _Reading(**{f.name: getattr(p, f.name) for f in fields(p)})
                _Reading.recording[0] = 1
                try:
                    plan = plan_for(
                        ORGANIZATIONS_BY_ID[org_id],
                        entry,
                        scenario_type=p.scenario_type,
                        difficulty=difficulty,
                        verdict=p.verdict,
                        targets=(),
                        rng=Random(difficulty),
                        today=None,
                    )
                    build_generation_prompt(plan)
                finally:
                    _Reading.recording[0] = 0
    return set(_Reading.read)


def test_the_premise_is_exactly_what_the_plan_and_the_prompt_read() -> None:
    """Derived from the code, so the list cannot drift: a new attribute the prompt reads
    must join the fingerprint, and one it stops reading must leave it."""
    assert _read_by_the_plan_and_the_prompt() == set(PREMISE_ATTRIBUTES)


def test_a_correction_to_what_the_model_is_asked_to_write_changes_the_premise() -> None:
    renewal = pretext("voice-learner-calls-support-plan-renewal")
    base = premise_fingerprint(renewal)
    corrected = [
        replace(renewal, story=renewal.story.replace("regular", "yearly")),
        replace(renewal, ask=Ask.CALL_OFFICIAL_NUMBER),
        replace(renewal, sender_role="the company's billing team"),
        replace(renewal, genuine_markers=(*renewal.genuine_markers, "names the plan")),
        # Who placed the call: the company calling back, or not declared as the learner's.
        replace(renewal, follows_request=True, placed_by_learner=False),
        replace(renewal, placed_by_learner=False),
    ]
    assert all(premise_fingerprint(c) != base for c in corrected)
    # Who it may be about and when are judged elsewhere (the company from today's facts,
    # the tier is the difficulty it was written at), and a citation is not written.
    unchanged = [
        replace(renewal, difficulty=(1, 5)),
        replace(renewal, sectors=frozenset(list(renewal.sectors)[:1])),
        replace(renewal, basis="another source", sources=renewal.sources[:1]),
    ]
    assert all(premise_fingerprint(c) == base for c in unchanged)


def test_an_attribute_at_its_default_is_left_out_so_a_new_one_moves_only_its_users() -> None:
    entry = pretext("web-account-recovery-requested")
    assert not entry.sign_in_page
    assert "sign_in_page" not in premise_view(entry)
    assert premise_view(pretext("web-signin-from-bookmark"))["sign_in_page"] is True


def test_every_live_entry_has_its_own_premise() -> None:
    live = [p for p in PRETEXTS if p.live]
    assert len({premise_fingerprint(p) for p in live}) == len(live)
