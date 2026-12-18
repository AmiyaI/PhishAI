"""The reach simulation runs the real rules, a perfect learner gets everywhere, and in
simulated play no metadata a learner sees before answering tells an item's answer."""

import importlib.util
import math
import sys
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretext_library import PRETEXTS
from phishai.domain.pretexts import never_calls_organizations
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.standing import template_id

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "simulate_module_reach.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("simulate_module_reach", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through it
    spec.loader.exec_module(module)
    return module


SIM = _load()


def _run(learner: int, accuracy: float, **changes: Any) -> Any:
    job = SIM.Job(1, learner, SIM.Rules.AFTER, SIM.Player.HONEST, SIM.Way.DAILY, accuracy)
    return SIM.run(job.__class__(**{**{f: getattr(job, f) for f in job.__slots__}, **changes}))


def test_the_pool_is_the_one_the_filler_builds() -> None:
    """Every catalog template once, each about a company and at a tier its entry admits."""
    pool = SIM.filler_pool("1:0")
    assert len({i.template_id for i in pool}) == len(pool) == 252
    assert SIM.filler_pool("1:0") is pool  # built once per seed


def test_the_pool_with_variants_stocks_each_template_up_to_three_about_other_companies() -> None:
    """The pool the filler builds once every template is published goes on with each
    template's revisit variants (423 more items with today's library), and the pool without
    them is the one the rules before had, item for item."""
    first = SIM.filler_pool("1:0")
    full = SIM.filler_pool("1:0", True)
    assert full[: len(first)] == first
    assert len(full) - len(first) == 423
    by_template: dict[str, list[Any]] = {}
    for item in full:
        by_template.setdefault(item.template_id, []).append(item)
    assert all(
        len({i.organization for i in items}) == len(items) <= 3 for items in by_template.values()
    )
    assert len({i.id for i in full}) == len(full)


def test_a_learner_under_the_revisits_rules_is_served_returning_stories_after_the_library() -> None:
    """The same learner (same pool seed, same answers to every new item) plays on after the
    library is used up: revisits come three weeks after each premise was last met, in rounds
    of revisits that count, and a returning pair clears the fix-its no new pair is left for."""
    before = _run(2, 0.9)
    after = _run(2, 0.9, rules=SIM.Rules.REVISITS)
    assert before.revisits == 0
    assert after.revisits > 100
    assert after.rounds > before.rounds + 10
    assert after.stranded <= before.stranded
    assert set(after.proficient) >= set(before.proficient)


def test_most_guessers_who_remember_every_premise_reach_nothing_and_one_reaches_87(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The strongest blind play (a coin on new items, every revisit remembered, checks by
    the opposite of the first answer's grade): the history bar is over new items, which
    memory cannot lift, so most reach nothing; one that passes the bar on a short history
    by luck reaches 87 in a returning round (PINNED: a later rule change, or a library
    change, that moves it is deliberate, docs/progression.md, The residual risk). The
    earlier reproduction (seed 2, learner 62, web, day 29) was found on the 235 template
    library and no longer reaches 80 on the 252 template one; this one was found on the 252
    template library by searching 1,000 guessers on each of seeds 1 to 3."""
    for learner in range(3):
        reach = _run(learner, 0.5, rules=SIM.Rules.REVISITS, player=SIM.Player.GUESSER)
        assert not reach.proficient
    job = SIM.Job(1, 634, SIM.Rules.REVISITS, SIM.Player.GUESSER, SIM.Way.DAILY, 0.5)
    # Instrument the play: after every round, the voice module's score and how many of the
    # round's items were returning ones.
    seen: list[tuple[int, int, int | None, str]] = []
    real = SIM._Learner.play_round

    def watched(self: Any, items: Any, now: Any, **kwargs: Any) -> Any:
        ended = real(self, items, now, **kwargs)
        view = ln.module_view(self.state, ScenarioType.VOICE)
        seen.append((self.day, len(kwargs.get("revisits") or ()), view.score, view.status.value))
        return ended

    monkeypatch.setattr(SIM._Learner, "play_round", watched)
    lucky = SIM.run(job)
    assert lucky.proficient == {ScenarioType.VOICE: 27}
    promoted = next(r for r in seen if r[3] in {"proficient", "mastered"})
    # Day 27, the score 87, in a round of eight returning items (a round of revisits only).
    assert promoted == (27, 8, 87, "proficient")


def test_a_perfect_learner_masters_every_module_however_they_play() -> None:
    """Never wrong, so only a round left halfway opens fix-its (for its unanswered items),
    and their checks clear them: every way of playing reaches 100 everywhere."""
    for way in SIM.Way:
        reach = _run(0, 1.0, way=way)
        assert set(reach.mastered) == set(md.MODULES), way
        assert reach.rounds >= 15
        assert reach.checks_cleared == reach.checks
        if way is not SIM.Way.ABANDONED:
            assert reach.checks == 0


def test_a_careful_learner_clears_fix_its_through_checks_on_later_days() -> None:
    reach = _run(3, 0.9)
    assert reach.checks > 0
    assert reach.checks_cleared > reach.checks / 2
    assert reach.mastered


def test_a_round_left_halfway_is_settled_and_play_goes_on() -> None:
    learner = SIM._Learner(pool=SIM.filler_pool("1:1"), accuracy=1.0, streams=SIM._Streams(1, 4))
    planned = learner.round_items()
    assert planned is not None
    items, _ = planned
    learner.play_round(items, SIM.START, abandon=True)
    assert learner.state.open_round is None  # settled at its expiry
    unanswered = len(items) - len(items) // 2
    assert len(learner.state.fix_its) == unanswered  # each unanswered item opened one
    assert learner.round_items() is not None


def test_a_learner_who_sees_why_late_still_checks_and_one_who_never_does_cannot() -> None:
    late = _run(5, 0.9, way=SIM.Way.LATE_ACK)
    assert late.checks > 0
    assert late.checks_cleared > 0
    never = _run(5, 0.9, way=SIM.Way.NEVER_ACK)
    assert never.checks == 0
    assert never.stranded > 0


def test_the_same_learner_answers_the_same_item_the_same_way_under_both_rules() -> None:
    """Paired: a first answer is drawn once per learner and item."""
    first = SIM._Streams(1, 7).chance("sim-tpl-x")
    assert SIM._Streams(1, 7).chance("sim-tpl-x") == first
    assert SIM._Streams(1, 8).chance("sim-tpl-x") != first


def test_the_strongest_blind_guesser_is_right_half_the_time_now_and_more_before() -> None:
    """A guesser who never reads an item answers each round item with the kind most likely
    given the grades already shown in its round, and each check's second item with the
    opposite of the first's grade. Before, 3 to 5 genuine items in every round made that
    right well over half the time (139 / 240 on a full round); now every place's kind is
    a coin of its own."""
    results = {
        rules: [_run(n, 0.5, rules=rules, player=SIM.Player.GUESSER) for n in range(12)]
        for rules in (SIM.Rules.AFTER, SIM.Rules.BEFORE)
    }
    for rules, reaches in results.items():
        right = sum(r.round_answers_right for r in reaches)
        answers = sum(r.round_answers for r in reaches)
        share, sd = right / answers, math.sqrt(0.25 / answers)
        if rules is SIM.Rules.AFTER:
            assert abs(share - 0.5) <= 4 * sd, share
        else:
            assert share > 0.5 + 4 * sd, share
        assert sum(r.checks_cleared for r in reaches) / sum(r.checks for r in reaches) > 0.4
        assert all(not r.mastered for r in reaches)


def test_in_simulated_play_channels_and_positions_say_nothing() -> None:
    """Honest learners over every round they play: in every channel and at every position
    the phishing share is one half within 4 standard deviations."""
    found = SIM.audit([_run(n, 0.9, keep_rounds=True) for n in range(10)])
    assert found.items > 1500
    assert found.worst_channel_sd < 4
    assert found.worst_position_sd < 4
    # A call about a company that says it never phones is phishing: the lesson, not a leak.
    assert found.company_never_calls > 0.99
    # Every other item: the library's known limit (docs/progression.md, Known limits),
    # 56.7 percent from the company alone with the library's frequencies, pinned a point
    # above so no library change raises it unnoticed.
    assert found.company_rest <= COMPANY_REST_PIN, found.company_rest


# The company's advantage outside the never-calls lane, measured on this branch's library
# and pinned a point above (docs/progression.md, Known limits: the work list that lowers
# it is the library's). Lower them when a library change lowers the measure.
COMPANY_REST_PIN = 0.577
COMPANY_BY_CHANNEL_PIN = {"email": 0.567, "voice": 0.593, "web": 0.557}


def test_the_company_tells_no_more_than_the_known_limit_in_any_channel() -> None:
    """Over whole pools (every template once, three pools the filler builds), guessing each
    item's kind from its company with the library's frequencies (12 other pools): emails
    56.7 percent, calls 58.3 (outside the never-calls lane), sign-in pages 54.7, each
    pinned a point above (the email pin stays at origin/dev's, 56.7, which the measure,
    56.67, just meets). The three pools are one draw: a library change moves each
    figure by a few points either way, so means over many pools are in docs/progression.md
    (Known limits)."""
    library = SIM._library_company_counts(12)
    never = {o.id for o in never_calls_organizations(ScenarioType.VOICE)}
    companies = len({c for _, c, _ in library})
    for channel in ScenarioType:
        per_kind = {
            v: sum(n for (c, _, k), n in library.items() if c is channel and k is v)
            for v in Verdict
        }
        right, items = Fraction(0), 0
        for k in range(3):
            for i in SIM.filler_pool(f"1:{k}"):
                if i.channel is not channel or (
                    channel is ScenarioType.VOICE and i.organization in never
                ):
                    continue
                items += 1
                right += SIM._call(
                    i,
                    {
                        v: Fraction(
                            library[channel, i.organization, v] + 1, per_kind[v] + companies
                        )
                        for v in Verdict
                    },
                )
        assert items > 150
        assert right / items <= COMPANY_BY_CHANNEL_PIN[channel.value], (
            channel,
            float(right / items),
        )


# What the company and the story family tell together. A guesser learns from 12 filler pools
# how often each (company, story family) pair holds each kind, then is scored on 24 held-out
# pools (balanced over the two kinds, the never-calls lane left out). The company alone and
# the family alone are each pinned elsewhere; together they are the strongest cue a learner
# who knows the library has, and a library change that lowers one can raise the other
# (docs/progression.md, Known limits). Pinned a point above the measure.
COMBINED_CUE_PIN = {"email": 0.650, "voice": 0.690, "web": 0.645}


def _combined_cue(channel: ScenarioType, held_out: int = 24) -> float:
    family = {template_id(p): p.family.value for p in PRETEXTS}
    never = {o.id for o in never_calls_organizations(ScenarioType.VOICE)}

    def rows(prefix: str, k: int) -> list[tuple[str, str, Verdict]]:
        return [
            (i.organization or "", family[i.template_id], i.answer)
            for i in SIM.filler_pool(f"{prefix}{k}")
            if i.channel is channel
            and not (channel is ScenarioType.VOICE and i.organization in never)
        ]

    learned: dict[tuple[str, str], dict[Verdict, int]] = {}
    for k in range(12):
        for org, fam, answer in rows("library:", k):
            learned.setdefault((org, fam), dict.fromkeys(Verdict, 0))[answer] += 1
    kinds = {v: sum(c[v] for c in learned.values()) for v in Verdict}
    right = {v: Fraction(0) for v in Verdict}
    total = dict.fromkeys(Verdict, 0)
    for k in range(held_out):
        for org, fam, answer in rows("1:", k):
            counts = learned.get((org, fam), dict.fromkeys(Verdict, 0))
            score = {v: Fraction(counts[v] + 1, kinds[v] + len(learned)) for v in Verdict}
            total[answer] += 1
            if score[Verdict.PHISHING] == score[Verdict.LEGITIMATE]:
                right[answer] += Fraction(1, 2)
            else:
                other = Verdict.PHISHING if answer is Verdict.LEGITIMATE else Verdict.LEGITIMATE
                right[answer] += score[answer] > score[other]
    return float(sum(right[v] / total[v] for v in Verdict) / 2)


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_the_company_and_the_story_family_together_tell_no_more_than_the_known_limit(
    channel: ScenarioType,
) -> None:
    assert _combined_cue(channel) <= COMBINED_CUE_PIN[channel.value], channel


def test_the_table_and_the_audit_print(capsys: pytest.CaptureFixture[str]) -> None:
    SIM.main(["--learners", "1", "--accuracy", "0.9", "--audit"])
    out = capsys.readouterr().out
    assert "all 100" in out
    assert "90%" in out
    assert "right by company knowing the library" in out
