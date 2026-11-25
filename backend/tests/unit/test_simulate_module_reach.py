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


def test_a_perfect_learner_reaches_proficient_in_every_module() -> None:
    sim = _load()
    rng = Random(1)
    reach = sim.play(sim.library_pool(rng), 1.0, rng)
    assert set(reach.proficient) == set(md.MODULES)
    assert reach.rounds >= 15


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
