"""The reach simulation runs the real rules on a pool the real filler builds, pairs its
comparisons on the same learners, and a perfect learner gets everywhere."""

import importlib.util
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import modules as md
from phishai.domain.progression.standing import ItemState, item_state, template_companies

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "simulate_module_reach.py"
POOL = "t:0"  # one pool for every test here: the filler builds it once (a few seconds)


def _load() -> ModuleType:
    if "simulate_module_reach" in sys.modules:
        return sys.modules["simulate_module_reach"]
    spec = importlib.util.spec_from_file_location("simulate_module_reach", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through it
    spec.loader.exec_module(module)
    return module


def _reach(
    sim: ModuleType,
    accuracy: float,
    n: int = 0,
    way: str = "daily",
    *,
    rules: Any = None,
    player: Any = None,
) -> Any:
    chosen = rules or sim.AFTER
    pool = sim.pool_for(POOL, chosen)
    return sim.play(
        pool, player or sim.Player(accuracy), sim._Streams("test", n), sim.Way(way), rules=chosen
    )


def test_the_pool_is_built_by_the_filler_through_the_real_planning_rules() -> None:
    """Codex's fifth finding: the old pool drew company and tier apart, so 38 of 648 items
    could never be planned. The filler's pool holds every catalog template, then its
    variants, each about a company its entry admits, every item live, never two of one
    template about one company; "before" is its first item of each template."""
    sim = _load()
    pool = sim.pool_for(POOL, sim.AFTER)
    before = sim.pool_for(POOL, sim.BEFORE)
    assert all(item_state(i) is ItemState.LIVE for i in pool)
    assert len({i.template_id for i in before}) == len(before) == 235
    assert {i.template_id for i in pool} == {i.template_id for i in before}
    assert len(pool) > 2 * len(before)
    for i in pool:
        assert i.organization in template_companies(i.answer, i.channel)[i.template_id]
    assert len({(i.template_id, i.organization) for i in pool}) == len(pool)


def test_a_perfect_learner_masters_every_module_however_they_play() -> None:
    """Never wrong, so only a round left halfway opens fix-its (for its unanswered items),
    and their checks clear them: every way of playing reaches 100 everywhere."""
    sim = _load()
    for way in sim.Way:
        reach = _reach(sim, 1.0, way=way.value)
        assert set(reach.mastered) == set(md.MODULES), way
        assert reach.rounds >= 15
        assert reach.checks_cleared == reach.checks
        if way is not sim.Way.ABANDONED:
            assert reach.checks == 0


def test_a_careful_learner_clears_fix_its_through_checks_on_later_days() -> None:
    sim = _load()
    reach = _reach(sim, 0.9, 3)
    assert reach.checks > 0
    assert reach.checks_cleared > reach.checks / 2
    assert reach.returning_checks > 0  # once the library is used up, a returning pair
    assert reach.mastered


def test_comparisons_are_paired_on_the_same_learners() -> None:
    """Codex's fifth finding, the second half: every random choice came from one advancing
    generator, so before and after were different learners. Each learner now answers the
    same item the same way under every rule set, and until the library is used up the two
    runs are the same rounds."""
    sim = _load()
    a, b = sim._Streams("x", 7), sim._Streams("x", 7)
    assert [a.chance(f"answer:{n}") for n in range(20)] == [
        b.chance(f"answer:{n}") for n in range(20)
    ]
    assert a.chance("answer:1") != sim._Streams("x", 8).chance("answer:1")
    before = _reach(sim, 0.85, 4, rules=sim.BEFORE)
    after = _reach(sim, 0.85, 4)
    assert after.rounds > before.rounds
    assert sum(after.revisits.values()) > 0 == sum(before.revisits.values())


def test_a_round_left_halfway_is_settled_and_play_goes_on() -> None:
    sim = _load()
    pool = sim.pool_for(POOL, sim.AFTER)
    learner = sim._Learner(pool=pool, player=sim.Player(1.0), streams=sim._Streams("t", 1))
    plan = learner.round_plan(sim.START)
    assert plan is not None
    assert plan.revisits == {}  # nothing met yet
    learner.play_round(plan.items, sim.START, abandon=True)
    assert learner.state.open_round is None  # settled at its expiry
    unanswered = len(plan.items) - len(plan.items) // 2
    assert len(learner.state.fix_its) == unanswered  # each unanswered item opened one
    assert learner.round_plan(sim.START + sim.SAME_DAY_GAP) is not None


def test_the_strongest_blind_guesser_clears_half_its_checks_and_the_table_prints(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Codex's fourth finding: the old guesser drew both check answers apart, clearing a
    quarter of its checks. The guesser now plays a coin on the first item and the opposite
    of its graded answer on the second, so it clears about half, and every revisit it
    remembers; it still reaches no module's 100."""
    sim = _load()
    guesser = sim.PLAYERS["guesser"](0.5)
    reaches = [_reach(sim, 0.5, n, player=guesser) for n in range(3)]
    checks = sum(r.checks for r in reaches)
    cleared = sum(r.checks_cleared for r in reaches)
    assert checks > 60
    assert 0.5 - 4 * (0.25 / checks) ** 0.5 <= cleared / checks <= 0.5 + 4 * (0.25 / checks) ** 0.5
    assert all(r.mastered == {} for r in reaches)
    sim.main(
        ["--learners", "1", "--seed", "t", "--pools", "1", "--accuracy", "0.9", "--way", "daily"]
    )
    out = capsys.readouterr().out
    assert "all 100" in out
    assert "any stuck" in out
    assert "90%" in out


def test_revisits_carry_a_learner_past_the_library_and_before_has_none() -> None:
    """With revisits a learner who has used up the library keeps playing rounds of premises
    met at least three weeks before; under the rules before them none is served and play
    ends sooner."""
    sim = _load()
    after = _reach(sim, 0.9, 6)
    before = _reach(sim, 0.9, 6, rules=sim.BEFORE)
    assert sum(before.revisits.values()) == 0
    assert sum(after.revisits.values()) > 100
    assert after.rounds > before.rounds + 15
    assert after.days > 21


def test_every_round_with_a_revisit_is_revisits_only_and_their_kinds_follow_the_split() -> None:
    """Review B1 in the simulation: before the fix 97 percent of the first revisits were
    genuine, served beside new phishing items. Now every round with a revisit holds
    revisits only, and guessing a returning item's kind from what was due in its module
    (the kind due more of) is right half the time, within four standard deviations."""
    sim = _load()
    right = total = 0
    for n in range(3):
        reach = _reach(sim, 0.85, 10 + n)
        for round_ in reach.revisit_rounds:
            assert len(round_.served) == 8
            for item in round_.served:
                offered = {v: round_.offered[item.channel, v] for v in Verdict}
                more = max(Verdict, key=lambda v: (offered[v], v is Verdict.PHISHING))
                right += item.answer is more
                total += 1
    assert total > 300
    assert abs(right / total - 0.5) <= 4 * (0.25 / total) ** 0.5


def test_a_memoriser_answers_every_revisit_right_and_a_partial_one_half_more() -> None:
    """The worst case of memory: every revisit right. A partial memoriser remembers half
    its premises; an honest learner answers a revisit like any item."""
    sim = _load()
    recall = _reach(sim, 0.85, 8, player=sim.PLAYERS["memoriser"](0.85))
    assert recall.revisits_right == sum(recall.revisits.values()) > 0
    partial = _reach(sim, 0.85, 8, player=sim.PLAYERS["partial"](0.85))
    honest = _reach(sim, 0.85, 8)

    def share(reach: Any) -> float:
        return float(reach.revisits_right / sum(reach.revisits.values()))

    assert share(honest) < share(partial) < 1


def test_the_window_cap_experiment_serves_fewer_revisits() -> None:
    sim = _load()
    capped = _reach(sim, 0.9, 9, rules=sim.SimRules(window_cap=2))
    free = _reach(sim, 0.9, 9)
    assert sum(capped.revisits.values()) < sum(free.revisits.values())


def test_a_learner_who_sees_why_late_still_checks_and_one_who_never_does_cannot() -> None:
    """Review S1 in the simulation: a learner who skips "see why" until no round can be
    made still finds a pair held for each mistake and clears fix-its through checks; one
    whose client never acknowledges can start none, and their fix-its stay open."""
    sim = _load()
    late = _reach(sim, 0.9, 5, "late-ack", rules=sim.BEFORE)
    assert late.checks > 0
    assert late.checks_cleared > 0
    never = _reach(sim, 0.9, 5, "never-ack", rules=sim.BEFORE)
    assert never.checks == 0
    assert never.stranded > 0


def test_a_module_s_history_is_kept_for_the_tables() -> None:
    sim = _load()
    reach = _reach(sim, 0.9, 2)
    assert set(reach.history) == set(ScenarioType)
    assert all(p > 0 and g > 0 for p, g in reach.history.values())
    assert Counter(reach.revisits)  # served by kind
