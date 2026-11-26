"""The stored-schema snapshot (api/compatibility/stored-schema.json, tests/stored_schema.py)
and the release gate's comparison of it (.github/scripts/release_gates.py,
docs/architecture.md, Stored records).

The snapshot must be current: a change to a persisted model that leaves it stale fails
here. Then the reproductions: each change the reviews showed slipping past generated
fixtures is applied to a copy of this release's source, the snapshot is generated from
that copy, and the gate's comparison must hold it back until exactly that difference is
acknowledged, while a change that stores nothing new passes.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain import persisted
from tests.stored_schema import code, fingerprint_of, snapshot

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
GATES = REPO_ROOT / "api" / "release-gates.json"
GATE_SCRIPT = REPO_ROOT / ".github" / "scripts" / "release_gates.py"


def _snapshot_path() -> Path:
    (gate,) = [g for g in json.loads(GATES.read_text())["gates"] if g["fromContract"] == "1.7.0"]
    return REPO_ROOT / str(gate["schema"])


@cache
def _gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_gates", GATE_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_snapshot_is_current() -> None:
    """Stale when anything about a persisted model changed. Regenerate with
    UPDATE_FIXTURES=1, then mind the gate: the difference from the release on main must
    be acknowledged before the change reaches it, and a change an older release would
    mishandle ships in two releases (docs/architecture.md, Stored records)."""
    built = snapshot()
    if os.environ.get("UPDATE_FIXTURES"):
        _snapshot_path().write_text(json.dumps(built, indent=1, ensure_ascii=False) + "\n")
    assert json.loads(_snapshot_path().read_text()) == built, (
        "What the backend can store changed: regenerate api/compatibility/stored-schema.json"
        " (UPDATE_FIXTURES=1 uv run pytest tests/unit/test_stored_schema.py --no-cov). The"
        " release gate holds the difference back from main until api/release-gates.json"
        " acknowledges it (docs/architecture.md, Stored records)."
    )


def test_the_snapshot_holds_every_persisted_model_and_every_root() -> None:
    built = snapshot()
    assert set(built["roots"]) == {f"{r.__module__}:{r.__qualname__}" for r in persisted.roots()}
    models = {d for d, s in built["definitions"].items() if "x-code" in s}
    assert len(models) == len(persisted.persisted_models()) == 45
    assert "Outbox" not in built["definitions"]  # LearnerState.outbox is never stored


def test_every_custom_validator_on_a_stored_model_is_fingerprinted() -> None:
    """Validators are plain Python, beyond any schema: each one that runs on a stored model
    is in the snapshot by the fingerprint of its source, the constants and the functions
    of ours it names, so a change to one is a change to the snapshot too."""
    from phishai.domain.models import Scenario  # noqa: PLC0415
    from phishai.domain.progression.rounds import Round  # noqa: PLC0415

    scenario = code(Scenario)
    assert {"model_validators._consistent", "model_validators._exact_evidence"} <= set(scenario)
    assert "model_validators._consistent" in code(Round)
    assert any(k.startswith("field.opened_at") for k in code(Round))
    every = [k for m in persisted.persisted_models() for k in code(m)]
    assert "model_serializers._unknown_fields_only_to_storage" in every


_ONE = "A = 1\n"


def test_a_fingerprint_follows_the_constants_and_functions_a_validator_names(
    tmp_path: Path,
) -> None:
    def load(name: str, source: str) -> Any:
        path = tmp_path / f"{name}.py"
        path.write_text(source)
        spec = importlib.util.spec_from_file_location(f"phishai_{name}", path)
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.check.__module__ = "phishai.probe"  # ours
        module.helper.__module__ = "phishai.probe"
        return module.check

    base = (
        "LIMIT = {limit}\n\n"
        "def helper(v):\n    return v <= LIMIT{more}\n\n"
        "def check(v):\n    return helper(v)\n"
    )
    first = fingerprint_of(load("a", base.format(limit=30, more="")))
    assert fingerprint_of(load("b", base.format(limit=30, more=""))) == first
    assert fingerprint_of(load("c", base.format(limit=31, more=""))) != first  # a constant
    assert fingerprint_of(load("d", base.format(limit=30, more=" or v"))) != first  # a helper


# The reproductions: a change applied to a copy of the source, its snapshot generated there.

_SNAPSHOT = """import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
from tests.stored_schema import snapshot
print(json.dumps(snapshot()))
"""

LEARNER = "phishai/domain/progression/learner.py"
RECORDS = "phishai/domain/progression/records.py"
ITEMS = "phishai/domain/progression/items.py"
MODELS = "phishai/domain/models.py"

# Each: the file, the text it holds, what it becomes, and a definition the change must show.
CHANGES: dict[str, tuple[str, str, str, str]] = {
    # Codex, verification 1: a union alternative inside a map's values.
    "union in a map value": (
        LEARNER,
        "    answers: dict[str, RecordedAnswer] = Field(default_factory=dict)\n",
        "    answers: dict[str, RecordedAnswer | Correction] = Field(default_factory=dict)\n",
        "OpenRound",
    ),
    # Codex, verification 1: a nullable alternative.
    "nullable alternative": (
        RECORDS,
        "    correct: bool\n",
        "    correct: bool | None\n",
        "AnswerEntry",
    ),
    # Codex, verification 2: a widened limit.
    "MAX_REVIEWS 30 to 31": (
        LEARNER,
        "MAX_REVIEWS = 30 ",
        "MAX_REVIEWS = 31 ",
        "LearnerState",
    ),
    # The independent re-review, B2: a widened bound inside an annotation alias.
    "tier bound 3 to 4": (
        ITEMS,
        "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER)]\n",
        "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER + 1)]\n",
        "PoolItem",
    ),
    # Codex, verification 3: a new enum value.
    "new enum value": (
        RECORDS,
        '    REVIEW = "review"  # a review of a past miss\n',
        '    REVIEW = "review"  # a review of a past miss\n    REVISIT = "revisit"\n',
        "AnswerPhase",
    ),
    # The independent re-review, S-a: a removed field that had a default.
    "removed defaulted field": (
        LEARNER,
        "    modules_migrated: bool = False\n",
        "",
        "LearnerState",
    ),
    # The independent review, B1: a new field on the strict scenario.
    "new field on Scenario": (
        MODELS,
        "    organization: ScenarioOrganization | None = None\n",
        "    organization: ScenarioOrganization | None = None\n    structure: str | None = None\n",
        "Scenario",
    ),
    # A validator's own code: the round's consistency rule, loosened.
    "changed validator": (
        "phishai/domain/progression/rounds.py",
        "    def _consistent(self) -> Self:\n",
        "    def _consistent(self) -> Self:\n        return self\n",
        "Round",
    ),
}
NO_OP = (
    LEARNER,
    "class OpenRound(StoredModel):\n",
    "class OpenRound(StoredModel):\n    # A comment, and a docstring: nothing stored changes.\n"
    '    """A round in play."""\n\n',
)


def _snapshot_of(copy: Path, path: str, old: str, new: str) -> dict[str, Any]:
    """The snapshot of a copy of this release's source with one change applied. The
    compiled modules are copied too, so only the changed one is compiled again."""
    shutil.copytree(BACKEND / "src", copy)
    target = copy / path
    text = target.read_text()
    assert text.count(old) >= 1, f"{path} no longer holds {old!r}: update the reproduction"
    target.write_text(text.replace(old, new, 1))
    script = copy.parent / f"{copy.name}.py"
    script.write_text(_SNAPSHOT)
    ran = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", str(script), str(copy), str(BACKEND)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    loaded: dict[str, Any] = json.loads(ran.stdout)
    return loaded


@pytest.fixture(scope="module")
def changed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    """The snapshot of each change, and of the change that stores nothing new (None),
    generated side by side."""
    root = tmp_path_factory.mktemp("sources")
    every: dict[str | None, tuple[str, str, str]] = {
        name: (path, old, new) for name, (path, old, new, _) in CHANGES.items()
    } | {None: NO_OP}
    with ThreadPoolExecutor(max_workers=len(every)) as pool:
        futures = {
            name: pool.submit(_snapshot_of, root / f"src{n}", *change)
            for n, (name, change) in enumerate(every.items())
        }
        return {str(name): future.result() for name, future in futures.items()}


@pytest.mark.parametrize("change", list(CHANGES), ids=list(CHANGES))
def test_the_gate_holds_back_every_change_to_what_can_be_stored_until_it_is_acknowledged(
    changed: dict[str, dict[str, Any]], change: str
) -> None:
    gates = _gates()
    definition = CHANGES[change][3]
    previous = snapshot()
    candidate = changed[change]
    differences = gates.schema_differences(previous, candidate)
    assert definition in differences, differences
    (problem,) = gates.compare_schemas(previous, candidate, [], "the release before")
    assert "the stored schema differs from the release before's" in problem
    assert "Nothing acknowledges it." in problem
    assert "ships in two releases" in problem
    assert f"  {definition}:\n" in problem
    pair = {"from": gates.fingerprint(previous), "to": gates.fingerprint(candidate)}
    statement = {"rollbackSafe": "reviewed: why a rollback across it is safe", "decidedBy": "owner"}
    acknowledged = pair | {"changed": sorted(differences)} | statement
    assert gates.compare_schemas(previous, candidate, [acknowledged], "the release before") == []
    # An entry for another change, or naming other definitions, is not this one's.
    elsewhere = acknowledged | {"from": "0" * 16}
    assert gates.compare_schemas(previous, candidate, [elsewhere], "it")
    narrower = acknowledged | {"changed": [definition, "Unrelated"]}
    (wrong,) = gates.compare_schemas(previous, candidate, [narrower], "it")
    assert "The entry for this pair is not enough" in wrong
    unsigned = acknowledged | {"rollbackSafe": "<why a rollback ...>"}
    assert gates.compare_schemas(previous, candidate, [unsigned], "it")


def test_a_change_that_stores_nothing_new_passes(changed: dict[str, dict[str, Any]]) -> None:
    gates = _gates()
    candidate = changed["None"]
    assert gates.compare_schemas(snapshot(), candidate, [], "the release before") == []
    assert gates.fingerprint(candidate) == gates.fingerprint(snapshot())
