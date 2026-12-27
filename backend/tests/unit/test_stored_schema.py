"""The stored-schema snapshot (api/compatibility/stored-schema.json, tests/stored_schema.py)
and the release gate's comparison of it (.github/scripts/release_gates.py,
docs/architecture.md, Stored records).

The snapshot must be current: a change to a persisted model that leaves it stale fails
here. Then the reproductions: each change the reviews showed slipping past generated
fixtures is applied to a copy of this release's source, the snapshot is generated from
that copy, and the gate's comparison must hold it back until exactly that difference is
acknowledged, while a change that stores nothing new passes.
"""

import dataclasses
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
from tests.stored_schema import code, fingerprint, fingerprint_of, snapshot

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
    assert len(models) == len(persisted.persisted_models()) == 54
    assert "Outbox" not in built["definitions"]  # LearnerState.outbox is never stored


def test_the_snapshot_records_the_raw_layout() -> None:
    """Every item attribute the adapter writes outside model documents (tests/stored_items.py,
    LAYOUT) is in the snapshot, by key space."""
    raw = snapshot()["raw"]
    assert raw["USER# QUOTA#"]["count"] == {"encoding": "number", "required": True}
    assert raw["POOL# INDEX"]["pending"] == {
        "encoding": "json-in-text",
        "model": "Reservation",
        "required": True,
    }
    assert raw["WAITLIST ENTRY#"].keys() == {
        "consentVersion",
        "expiresAt",
        "joinedOn",
        "revision",
        "source",
    }


def test_a_renamed_raw_attribute_changes_the_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex, round four, 1: the quota counter's attribute renamed, count to used, in the
    adapter and its layout. Raw attributes are not model documents, so only the raw layout
    shows it; the gate holds it back until it is acknowledged."""
    from tests import stored_items  # noqa: PLC0415

    before = snapshot()
    renamed = tuple(
        dataclasses.replace(x, attribute="used")
        if (x.sort, x.attribute) == ("QUOTA#", "count")
        else x
        for x in stored_items.LAYOUT
    )
    monkeypatch.setattr(stored_items, "LAYOUT", renamed)
    after = snapshot()
    gates = _gates()
    differences = gates.schema_differences(before, after)
    assert set(differences) == {"raw:USER# QUOTA#", "raw:GLOBAL QUOTA#", "raw:TEAM# QUOTA#"}
    assert any(line.startswith("/count: removed") for line in differences["raw:USER# QUOTA#"])
    assert any(line.startswith("/used: added") for line in differences["raw:USER# QUOTA#"])
    (problem,) = gates.compare_schemas(before, after, [], "the release before")
    assert "Nothing acknowledges it." in problem


def test_the_snapshot_fingerprint_is_the_gates() -> None:
    built = snapshot()
    assert fingerprint(built) == _gates().fingerprint(built)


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

_CAP = (
    "\n\ndef _cap(value: str, maximum: int) -> str:\n"
    "    if len(value) > maximum:\n"
    '        raise ValueError("too long")\n'
    "    return value\n\n\n"
    "def _cap_at(maximum: int) -> Callable[[str], str]:\n"
    "    def check(value: str) -> str:\n"
    "        return _cap(value, maximum)\n\n"
    "    return check\n"
)


def _capped(expression: str) -> list[tuple[str, str, str]]:
    """AnswerEntry.item_id under a validator whose limit is bound by `expression`."""
    return [
        (
            RECORDS,
            "from enum import StrEnum\n",
            "from collections.abc import Callable\nfrom enum import StrEnum\n"
            "from functools import partial\n",
        ),
        (RECORDS, "from pydantic import Field\n", "from pydantic import AfterValidator, Field\n"),
        (RECORDS, "\n\nclass AnswerPhase", _CAP + "\n\nclass AnswerPhase"),
        (
            RECORDS,
            "class AnswerEntry(StoredModel):\n    round_id: Text | None = None\n"
            "    item_id: Text\n",
            "class AnswerEntry(StoredModel):\n    round_id: Text | None = None\n"
            f"    item_id: Annotated[Text, AfterValidator({expression})]\n",
        ),
    ]


# Each: the file, the text it holds, what it becomes, and a definition the change must show
# (several edits: a list of (file, text, replacement), and the definition).
type Edit = tuple[str, str, str]
CHANGES: dict[str, tuple[str, str, str, str] | tuple[list[Edit], str]] = {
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
    # Codex, round three, 1: a serialization alias changes the name written.
    "serialization alias": (
        [
            (RECORDS, "from pydantic import Field\n", "from pydantic import AliasChoices, Field\n"),
            (
                RECORDS,
                "    item_id: Text\n    template_id: Text\n    module: ScenarioType\n",
                '    item_id: Text = Field(\n        serialization_alias="itemKey",'
                ' validation_alias=AliasChoices("itemKey", "itemId")\n    )\n'
                "    template_id: Text\n    module: ScenarioType\n",
            ),
        ],
        "serialization:AnswerEntry",
    ),
    # Codex, round three, 1: a conditional exclusion leaves a field out of what is written.
    "exclude_if": (
        [
            (
                RECORDS,
                "    counted: bool  # entered its module's record\n    attempt:",
                '    counted: bool = Field(exclude_if=lambda v: v == "future-item")\n    attempt:',
            )
        ],
        "AnswerEntry",
    ),
    # Codex, round three, 2: a validator's limit bound by functools.partial, 30 to 31.
    "partial limit": (_capped("partial(_cap, maximum=31)"), "AnswerEntry"),
    # Codex, round three, 2: the same limit captured by a closure, 30 to 31.
    "closure limit": (_capped("_cap_at(31)"), "AnswerEntry"),
}
# The release a change is compared with, when it is not this one: Codex's limits at 30.
BASES: dict[str, list[Edit]] = {
    "partial limit": _capped("partial(_cap, maximum=30)"),
    "closure limit": _capped("_cap_at(30)"),
}
NO_OP = (
    LEARNER,
    "class OpenRound(StoredModel):\n",
    "class OpenRound(StoredModel):\n    # A comment, and a docstring: nothing stored changes.\n"
    '    """A round in play."""\n\n',
)


def _edits(name: str) -> list[Edit]:
    change = CHANGES[name]
    if isinstance(change[0], list):
        return change[0]
    path, old, new, _ = change
    return [(path, old, new)]


def _definition(name: str) -> str:
    definition = CHANGES[name][-1]
    assert isinstance(definition, str)
    return definition


def _snapshot_of(copy: Path, edits: list[Edit], seed: str = "0") -> dict[str, Any]:
    """The snapshot of a copy of this release's source with the edits applied, in a fresh
    process with the given hash seed. The compiled modules are copied too, so only the
    changed ones are compiled again."""
    shutil.copytree(BACKEND / "src", copy)
    for path, old, new in edits:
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
        env={**os.environ, "PYTHONHASHSEED": seed},
    )
    assert ran.returncode == 0, ran.stderr
    loaded: dict[str, Any] = json.loads(ran.stdout)
    return loaded


@pytest.fixture(scope="module")
def changed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    """The snapshot of each change, and of the change that stores nothing new (None),
    generated side by side."""
    root = tmp_path_factory.mktemp("sources")
    every: dict[str | None, list[Edit]] = (
        {name: _edits(name) for name in CHANGES}
        | {f"base:{name}": edits for name, edits in BASES.items()}
        | {None: [NO_OP]}
    )
    with ThreadPoolExecutor(max_workers=len(every)) as pool:
        futures = {
            name: pool.submit(_snapshot_of, root / f"src{n}", edits)
            for n, (name, edits) in enumerate(every.items())
        }
        return {str(name): future.result() for name, future in futures.items()}


@pytest.mark.parametrize("change", list(CHANGES), ids=list(CHANGES))
def test_the_gate_holds_back_every_change_to_what_can_be_stored_until_it_is_acknowledged(
    changed: dict[str, dict[str, Any]], change: str
) -> None:
    gates = _gates()
    definition = _definition(change)
    previous = changed.get(f"base:{change}") or snapshot()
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


# The computed-field fingerprint (Codex, round three): its decorator's info holds the
# property object, whose repr names its address, so the snapshot differed between
# processes. It must be the same in every process, whatever the hash seed.
COMPUTED = (
    LEARNER,
    "class OpenRound(StoredModel):\n",
    "class OpenRound(StoredModel):\n"
    "    @computed_field  # type: ignore[prop-decorator]\n"
    "    @property\n"
    "    def answered(self) -> int:\n"
    "        return len(self.answers)\n\n",
)


def test_the_snapshot_is_the_same_in_every_process(tmp_path: Path) -> None:
    text = (BACKEND / "src" / LEARNER).read_text()
    assert "from pydantic import " in text
    imports = (LEARNER, "from pydantic import ", "from pydantic import computed_field, ")
    with ThreadPoolExecutor(max_workers=4) as pool:
        plain = [
            pool.submit(_snapshot_of, tmp_path / f"p{n}", [], seed)
            for n, seed in enumerate(("1", "2"))
        ]
        computed = [
            pool.submit(_snapshot_of, tmp_path / f"c{n}", [imports, COMPUTED], seed)
            for n, seed in enumerate(("3", "4"))
        ]
        first, second = (f.result() for f in plain)
        third, fourth = (f.result() for f in computed)
    assert first == second == snapshot()
    assert third == fourth
    assert "computed_fields.answered" in third["definitions"]["OpenRound"]["x-code"]
    assert third != first  # and the computed field is a change
