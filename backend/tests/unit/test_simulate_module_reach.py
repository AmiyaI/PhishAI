"""The reach simulation runs the real rules and a perfect learner gets everywhere."""

import importlib.util
import sys
from datetime import timedelta
from pathlib import Path
from random import Random
from types import ModuleType

import pytest

from phishai.domain.progression import modules as md

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "simulate_module_reach.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("simulate_module_reach", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through it
    spec.loader.exec_module(module)
    return module


def test_a_perfect_learner_masters_every_module_however_they_play() -> None:
    """Never wrong, so only a round left halfway opens fix-its (for its unanswered items),
    and their checks clear them: every way of playing reaches 100 everywhere."""
    sim = _load()
    for way in sim.Way:
        rng = Random(1)
        reach = sim.play(sim.library_pool(rng, 3), 1.0, rng, way)
        assert set(reach.mastered) == set(md.MODULES), way
        assert reach.rounds >= 15
        assert reach.checks_cleared == reach.checks
        if way is not sim.Way.ABANDONED:
            assert reach.checks == 0


def test_a_careful_learner_clears_fix_its_through_checks_on_later_days() -> None:
    """Mistakes open fix-its, and checks on later days clear most of them: the learner is
    never stranded with a fix-it that has a pair held but no way to start its check."""
    sim = _load()
    rng = Random(3)
    reach = sim.play(sim.library_pool(rng, 3), 0.9, rng, sim.Way.DAILY)
    assert reach.checks > 0
    assert reach.checks_cleared > reach.checks / 2
    assert reach.mastered


def test_a_round_left_halfway_is_settled_and_play_goes_on() -> None:
    sim = _load()
    rng = Random(4)
    pool = sim.library_pool(rng, 3)
    learner = sim._Learner(pool=pool, accuracy=1.0, rng=rng)
    plan = learner.round_plan(sim.START)
    assert plan is not None
    assert plan.revisits == {}  # nothing met yet
    learner.play_round(plan.items, sim.START, abandon=True)
    assert learner.state.open_round is None  # settled at its expiry
    unanswered = len(plan.items) - len(plan.items) // 2
    assert len(learner.state.fix_its) == unanswered  # each unanswered item opened one
    assert learner.round_plan(sim.START + timedelta(hours=1)) is not None


def test_a_guesser_is_not_proficient_and_the_table_prints(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sim = _load()
    rng = Random(2)
    assert sim.play(sim.library_pool(rng, 3), 0.5, rng).mastered == {}
    sim.main(["--learners", "1", "--accuracy", "0.9", "--way", "daily"])
    out = capsys.readouterr().out
    assert "all 100" in out
    assert "any stuck" in out
    assert "90%" in out


def test_revisits_carry_a_learner_past_the_library_and_off_turns_them_off() -> None:
    """With revisits a learner who has used up the library keeps playing rounds of premises
    met at least three weeks before, each another item about another company; without
    them (the before of docs/progression.md) none is served and play ends sooner."""
    sim = _load()
    rng = Random(6)
    pool = sim.library_pool(rng, 3)
    templates = {i.template_id for i in pool}
    assert len(pool) > 2 * len(templates)  # most templates are stocked three times
    after = sim.play(pool, 0.9, rng, sim.Way.DAILY)
    before = sim.play(sim.library_pool(rng), 0.9, rng, sim.Way.DAILY, rules=sim.NO_REVISITS)
    assert sum(before.revisits.values()) == 0
    assert sum(after.revisits.values()) > 100
    assert after.rounds > before.rounds + 15
    assert after.days > 21


def test_a_learner_who_recalls_every_premise_answers_every_revisit_right() -> None:
    """The worst case of the label: a learner who remembers the answer shown when they met
    the premise. Their revisits are all right; their new items are not."""
    sim = _load()
    rng = Random(8)
    recall = sim.play(sim.library_pool(rng, 3), 0.85, rng, memory=sim.Memory.RECALL)
    assert recall.revisits_right == sum(recall.revisits.values()) > 0
    honest = sim.play(sim.library_pool(rng, 3), 0.85, rng)
    assert honest.revisits_right < sum(honest.revisits.values())


def test_the_window_cap_experiment_serves_fewer_revisits() -> None:
    sim = _load()
    rng = Random(9)
    capped = sim.play(sim.library_pool(rng, 3), 0.9, rng, window_cap=2)
    free = sim.play(sim.library_pool(rng, 3), 0.9, rng)
    assert sum(capped.revisits.values()) < sum(free.revisits.values())


def test_a_learner_who_sees_why_late_still_checks_and_one_who_never_does_cannot() -> None:
    """Review S1 in the simulation: a learner who skips "see why" until no round can be
    made still finds a pair held for each mistake and clears fix-its through checks; one
    whose client never acknowledges can start none, and their fix-its stay open."""
    sim = _load()
    rng = Random(5)
    late = sim.play(sim.library_pool(rng), 0.9, rng, sim.Way.LATE_ACK)
    assert late.checks > 0
    assert late.checks_cleared > 0
    never = sim.play(sim.library_pool(rng), 0.9, rng, sim.Way.NEVER_ACK)
    assert never.checks == 0
    assert never.stranded > 0
