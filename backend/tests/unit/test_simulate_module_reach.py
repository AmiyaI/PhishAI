"""The reach simulation runs the real rules and a perfect learner gets everywhere."""

import importlib.util
import sys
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
        reach = sim.play(sim.library_pool(rng), 1.0, rng, way)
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
    reach = sim.play(sim.library_pool(rng), 0.9, rng, sim.Way.DAILY)
    assert reach.checks > 0
    assert reach.checks_cleared > reach.checks / 2
    assert reach.mastered


def test_a_round_left_halfway_is_settled_and_play_goes_on() -> None:
    sim = _load()
    rng = Random(4)
    pool = sim.library_pool(rng)
    learner = sim._Learner(pool=pool, accuracy=1.0, rng=rng)
    items = learner.round_items()
    assert items is not None
    learner.play_round(items, sim.START, abandon=True)
    assert learner.state.open_round is None  # settled at its expiry
    unanswered = len(items) - len(items) // 2
    assert len(learner.state.fix_its) == unanswered  # each unanswered item opened one
    assert learner.round_items() is not None


def test_a_guesser_is_not_proficient_and_the_table_prints(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sim = _load()
    rng = Random(2)
    assert sim.play(sim.library_pool(rng), 0.5, rng).mastered == {}
    sim.main(["--learners", "1", "--accuracy", "0.9"])
    out = capsys.readouterr().out
    assert "all 100" in out
    assert "90%" in out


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
