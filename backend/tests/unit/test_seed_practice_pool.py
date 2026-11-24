"""The one-time pool seed script: refuses paid calls without consent and a cap, and stops
at its cap or when the pool is stocked. No AWS is reached."""

import importlib.util
import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.generation import (
    GENERATION_MAX_TOKENS,
    GENERATION_SYSTEM_PROMPT,
    GenerationRejectedError,
    build_generation_prompt,
    correction_prompt,
    generation_schema,
)
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import (
    TIERS,
    FillTarget,
    cell_templates,
    plan_fill,
    template_catalog,
)
from phishai.progression_service import ProgressionService
from tests.unit.progression.factories import item
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_service import Generator

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_practice_pool.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_practice_pool", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _service(
    store: FakeProgressionStore, per_cell: int, generator: Generator
) -> ProgressionService:
    ids = iter(f"5eed0000-0000-4000-8000-{n:012d}" for n in range(1, 10_000))
    return ProgressionService(
        store=store,
        generator=generator,
        quota=object(),  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 11, 24, tzinfo=UTC),
        rng=Random(3),
        new_id=lambda: next(ids),
        sleep=lambda _: None,
        stock_per_cell=per_cell,
    )


def test_the_seed_stops_at_its_cap(script: Any) -> None:
    generator = Generator()
    outcomes = script.seed(_service(FakeProgressionStore(), 4, generator), 5)
    assert generator.calls == 5
    assert outcomes == Counter({"filled": 5, "cap": 1, "adopted": 0})


def test_the_seed_stops_when_every_cell_is_stocked(script: Any) -> None:
    store, generator = FakeProgressionStore(), Generator()
    outcomes = script.seed(_service(store, 1, generator), 100)
    cells = len(Verdict) * len(ScenarioType) * len(TIERS)
    assert generator.calls == cells
    assert outcomes["stocked"] == 1
    assert script.fills_left(store.get_pool(ItemUse.PRACTICE).items, 1) == 0


def test_fills_left_counts_every_cell_below_target(script: Any) -> None:
    cells = len(Verdict) * len(ScenarioType) * len(TIERS)
    assert script.fills_left([], 2) == 2 * cells
    assert script.fills_left([item("a", answer=Verdict.PHISHING, tier=1)], 2) == 2 * cells - 1


def test_the_ceiling_is_printed_in_dollars_and_converse_calls(script: Any) -> None:
    assert script.ceiling(72) == (
        "Cost ceiling: 72 fills x at most 0.025 USD = 1.80 USD at list prices "
        "(at most 144 Converse calls)."
    )


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ([], "Pass --confirm-cost"),
        (["--confirm-cost"], "pass --max-calls"),
    ],
)
def test_paid_runs_need_consent_and_a_cap(
    script: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    message: str,
) -> None:
    store = FakeProgressionStore()
    monkeypatch.setattr(script, "build_service", lambda _: (_service(store, 2, Generator()), store))
    args = ["--table", "t", "--model-id", "m", "--guardrail-id", "g", "--guardrail-version", "1"]
    assert script.main([*args, "--per-cell", "2", *extra]) == 2
    assert message in capsys.readouterr().err
    assert script.main([*args, "--per-cell", "0", "--dry-run"]) == 2
    assert script.main([*args, "--per-cell", "2", "--dry-run"]) == 0
    assert "Cost ceiling" in capsys.readouterr().out


def test_the_worst_case_per_fill_covers_the_longest_prompt_the_library_makes(
    script: Any,
) -> None:
    """Recomputes the printed ceiling from the code: the longest first request any cell's
    template can produce (system prompt, output schema, prompt), a corrective second call
    that adds the whole first reply and a reason that quotes at most all of it, two replies
    of GENERATION_MAX_TOKENS, and the guardrail's text units for every request and reply."""
    longest = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            catalog = template_catalog(verdict, channel)
            fixed = len(GENERATION_SYSTEM_PROMPT) + len(json.dumps(generation_schema(channel)))
            for tier in TIERS:
                for n, template in enumerate(sorted(cell_templates(verdict, channel, tier))):
                    for seed in (n, n + 1000):
                        plan = plan_fill(
                            FillTarget(verdict=verdict, channel=channel, tier=tier),
                            weak_categories=(),
                            unavailable=set(catalog) - {template},
                            seen_templates=set(),
                            rng=Random(seed),
                            today=None,
                        )
                        longest = max(longest, fixed + len(build_generation_prompt(plan)))
    wrapper = len(correction_prompt(GenerationRejectedError("any", "")))
    reply = GENERATION_MAX_TOKENS
    first_in = longest / script.CHARS_PER_TOKEN
    second_in = (longest + wrapper) / script.CHARS_PER_TOKEN + 2 * reply
    model = (first_in + second_in) * script.INPUT_USD_PER_MILLION_TOKENS / 1e6
    model += 2 * reply * script.OUTPUT_USD_PER_MILLION_TOKENS / 1e6
    reply_chars = reply * script.OUTPUT_CHARS_PER_TOKEN
    unit = script.GUARDRAIL_CHARS_PER_TEXT_UNIT
    units = sum(
        math.ceil(chars / unit)
        for chars in (longest, reply_chars, longest + wrapper + 2 * reply_chars, reply_chars)
    )
    guardrail = units * script.GUARDRAIL_USD_PER_1000_TEXT_UNITS / 1000
    assert longest < 8000  # the documented "about 6,900 characters" has room, not slack
    assert model + guardrail <= script.WORST_CASE_USD_PER_FILL
    assert model + guardrail > 0.8 * script.WORST_CASE_USD_PER_FILL  # not a stale overshoot
