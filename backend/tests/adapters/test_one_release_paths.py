"""The release gate end to end (.github/scripts/release_gates.py, its probe and this
release's reader), on the three changes an acknowledgement lets through in one release, and
on the changes it does not (docs/architecture.md, Stored records, Two-step changes).

Each case is a small repository: this release committed as the one a rollback returns to,
then the change on top of it, with its snapshot, records and stored items generated from
its own source, and the entry acknowledging it. The real gate then runs against it, the
release's backend probed in this interpreter (the gate's own environment set-up, uv
installing the release's lockfile, is what CI adds):

- a limit widened for reading only (the tier bound 3 to 4, declared readsOnly at 3): passes,
  and the writing release after it passes against it; without the declaration it fails;
- an optional field added to a tolerant model (LearnerState.hints_enabled): passes when
  acknowledged, fails when not;
- a new independent item type (ExportReceipt, under its own key space): passes when
  acknowledged, fails when not, and fails acknowledged when its key space meets one the
  release reads;
- a strict root made tolerant (LearnerProfile, the reading release): passes when
  acknowledged, and fails when the same release also writes a new field;
- a new field on a strict model, and a removed field: fail even acknowledged, saying so.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
GATE_SCRIPT = REPO_ROOT / ".github" / "scripts" / "release_gates.py"

type Edit = tuple[str, str, str]  # a file under backend/, a text it holds once, its replacement

ITEMS = "src/phishai/domain/progression/items.py"
LEARNER = "src/phishai/domain/progression/learner.py"
RECORDS = "src/phishai/domain/progression/records.py"
PERSISTED = "src/phishai/domain/persisted.py"
PROFILE = "src/phishai/domain/profile.py"
READER = "tests/stored_items.py"

TIER: list[Edit] = [
    (
        ITEMS,
        "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER)]\n",
        "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER + 1)]\n",
    )
]
HINTS: list[Edit] = [
    (
        LEARNER,
        "    modules_migrated: bool = False\n",
        "    modules_migrated: bool = False\n    hints_enabled: bool = False\n",
    )
]


def _receipt(sort: str) -> list[Edit]:
    """ExportReceipt, a new root model stored under `sort` (USER#<sub> <sort>...)."""
    return [
        (
            RECORDS,
            "\n\nclass AnswerPhase",
            "\n\nclass ExportReceipt(StoredModel):\n    exported_on: Text\n    rows: int = 0\n"
            "\n\nclass AnswerPhase",
        ),
        (
            PERSISTED,
            "from phishai.domain.progression.records import AnswerEntry, ModuleEvent\n",
            "from phishai.domain.progression.records import AnswerEntry, ExportReceipt,"
            " ModuleEvent\n",
        ),
        (PERSISTED, "    Attempt,\n)", "    Attempt,\n    ExportReceipt,\n)"),
        (
            READER,
            "from phishai.domain.progression.records import AnswerEntry, ModuleEvent\n",
            "from phishai.domain.progression.records import AnswerEntry, ExportReceipt,"
            " ModuleEvent\n",
        ),
        (
            READER,
            '    Layout("USER#", "SCENARIO#", _TTL, "number"),\n',
            '    Layout("USER#", "SCENARIO#", _TTL, "number"),\n'
            f'    Layout("USER#", "{sort}", "receipt", "map", ExportReceipt),\n',
        ),
    ]


# LearnerProfile and its nested stored models become tolerant (the reading release the
# architecture documents), moving the root from persisted.STRICT to persisted.TOLERANT.
TOLERANT_PROFILE: list[Edit] = [
    (
        PROFILE,
        "from pydantic import",
        "from phishai.domain.stored import StoredModel\nfrom pydantic import",
    ),
    *[
        (PROFILE, f"class {name}(DomainModel):", f"class {name}(StoredModel):")
        for name in ("TypeProgress", "IndicatorStats", "AttemptRecord", "LearnerProfile")
    ],
    (
        PERSISTED,
        "    LearnerProfile: (\n"
        '        "the legacy learner profile\'s module is inside the content-rules fingerprint"\n'
        '        " (phishai.domain.content_rules): making it tolerant moves the pin"\n'
        "    ),\n",
        "",
    ),
    (PERSISTED, "    Attempt,\n)", "    Attempt,\n    LearnerProfile,\n)"),
]
# The same, and the release also writes a new field in the same release.
TOLERANT_PROFILE_WRITING: list[Edit] = [
    *TOLERANT_PROFILE,
    (
        PROFILE,
        "    recent: tuple[AttemptRecord, ...] = Field(default=(), max_length=MAX_RECENT)\n",
        "    recent: tuple[AttemptRecord, ...] = Field(default=(), max_length=MAX_RECENT)\n"
        "    hints: bool = True\n",
    ),
]

# Only a model nested in the strict LearnerProfile becomes tolerant: its root stays strict.
TOLERANT_NESTED: list[Edit] = [
    TOLERANT_PROFILE[0],
    (PROFILE, "class TypeProgress(DomainModel):", "class TypeProgress(StoredModel):"),
]
TOLERANT_NESTED_WRITING: list[Edit] = [
    *TOLERANT_NESTED,
    (
        PROFILE,
        "    window: tuple[bool, ...] = ()\n",
        "    window: tuple[bool, ...] = ()\n    streak: int = 0\n",
    ),
]

STRICT_FIELD: list[Edit] = [
    (
        PROFILE,
        "    recent: tuple[AttemptRecord, ...] = Field(default=(), max_length=MAX_RECENT)\n",
        "    recent: tuple[AttemptRecord, ...] = Field(default=(), max_length=MAX_RECENT)\n"
        "    hints: bool = True\n",
    )
]
# LearnerState.modules_migrated removed, and the code that read it treating every state as
# migrated.
REMOVED_FIELD: list[Edit] = [
    (LEARNER, "    modules_migrated: bool = False\n", ""),
    (
        LEARNER,
        "    if state.modules_migrated:\n        return state\n    fix_its",
        "    if True:\n        return state\n    fix_its",
    ),
    (
        LEARNER,
        '    return state.model_copy(update={"modules_migrated": True})\n',
        "    return state\n",
    ),
    (
        "src/phishai/progression_service.py",
        "        if state.modules_migrated:\n",
        "        if True:\n",
    ),
    (
        "tests/unit/test_compatibility_probe.py",
        'state.model_copy(update={"modules_migrated": True}).drained()[0]',
        "state.drained()[0]",
    ),
]

_GENERATE = """import json, sys
root = sys.argv[1]
sys.path[:0] = [root + "/backend/src", root + "/backend"]
compat = root + "/api/compatibility/"
if sys.argv[2] == "schema":
    from tests import stored_schema
    text = json.dumps(stored_schema.snapshot(), indent=1, ensure_ascii=False) + "\\n"
    open(compat + "stored-schema.json", "w").write(text)
    sys.exit(0)
from tests.unit import test_compatibility_probe as records
from tests import stored_items_journey as journey
open(compat + "progression-1.7.0.json", "w").write(json.dumps(records._built(), indent=2) + "\\n")
future = json.dumps(records._future_built(), indent=2, ensure_ascii=False) + "\\n"
open(compat + "future-records.json", "w").write(future)
journey.main([compat + "stored-items.json"])
print(json.dumps(journey.reads_only_problems(journey.reads_only())))
"""


@cache
def _gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_gates_paths", GATE_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_GIT = ("-c", "user.name=gate", "-c", "user.email=gate@example.com", "-c", "commit.gpgsign=false")


def _git(root: Path, *args: str) -> str:
    ran = subprocess.run(  # noqa: S603 - git, on our own temporary repository
        ["git", "-C", str(root), *_GIT, *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    return ran.stdout.strip()


def _release(root: Path) -> str:
    """This release, committed in a new repository: what a rollback returns to."""
    for part in ("src", "tests", "scripts"):
        shutil.copytree(
            BACKEND / part, root / "backend" / part, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copy(BACKEND / "pyproject.toml", root / "backend" / "pyproject.toml")
    shutil.copytree(REPO_ROOT / "api", root / "api")
    (root / ".github" / "scripts").mkdir(parents=True)
    for script in ("release_gates.py", "compat_probe.py"):
        shutil.copy(REPO_ROOT / ".github" / "scripts" / script, root / ".github" / "scripts")
    _git(root, "init", "--quiet", "--initial-branch=main")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "--message", "the release before")
    return _git(root, "rev-parse", "HEAD")


def _generate(root: Path, step: str) -> str:
    script = root.parent / f"{root.name}-generate.py"
    script.write_text(_GENERATE)
    ran = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", str(script), str(root), step],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr[-4000:]
    return ran.stdout.strip().splitlines()[-1] if ran.stdout.strip() else ""


type Declare = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


def _plain(_previous: dict[str, Any], _candidate: dict[str, Any]) -> dict[str, Any]:
    return {}


def _reads_only(previous: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    return {"readsOnly": _gates().widened_limits(previous, candidate)}


def _independent(_previous: dict[str, Any], _candidate: dict[str, Any]) -> dict[str, Any]:
    return {"independentRoots": ["ExportReceipt"]}


def _gates_file(root: Path) -> Path:
    return root / "api" / "release-gates.json"


def _acknowledge(root: Path, entries: list[dict[str, Any]]) -> None:
    path = _gates_file(root)
    gates = json.loads(path.read_text())
    (gate,) = gates["gates"]
    gate["schemaChanges"] = entries
    path.write_text(json.dumps(gates, indent=2) + "\n")


def _change(
    root: Path, edits: list[Edit], declare: Declare | None, base: str
) -> tuple[dict[str, Any], str]:
    """The change on top of the release: its source edited, its snapshot generated and
    (unless `declare` is None) acknowledged with what `declare` adds, then its records and
    stored items generated. Returns the entry (empty: none) and what reads_only_problems
    found in it."""
    for path, old, new in edits:
        target = root / "backend" / path
        text = target.read_text()
        assert text.count(old) == 1, f"{path} no longer holds {old!r} once: update the case"
        target.write_text(text.replace(old, new))
    previous = json.loads(_git(root, "show", f"{base}:api/compatibility/stored-schema.json"))
    _generate(root, "schema")
    candidate = json.loads((root / "api" / "compatibility" / "stored-schema.json").read_text())
    gates = _gates()
    entry: dict[str, Any] = {}
    if declare is not None:
        entry = {
            "from": gates.fingerprint(previous),
            "to": gates.fingerprint(candidate),
            "changed": sorted(gates.schema_differences(previous, candidate)),
            "rollbackSafe": "reviewed in this test: what the release before does with it",
            "decidedBy": "the owner",
        } | declare(previous, candidate)
        _acknowledge(root, [entry])
    writers = _generate(root, "records")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "--message", "the change")
    return entry, writers


def _gate(root: Path, base: str) -> list[str]:
    found: list[str] = _gates().problems(
        root, "main", base, python_in=lambda _backend: [sys.executable, "-I"]
    )
    return found


@dataclass
class Case:
    """A change, how it is acknowledged, and what the gate found: `runs` by name."""

    edits: list[Edit]
    declare: Declare | None
    runs: dict[str, list[str]] = field(default_factory=dict)
    writers: str = ""


def _tier(root: Path, case: Case) -> None:
    base = _release(root)
    entry, case.writers = _change(root, case.edits, case.declare, base)
    case.runs["acknowledged"] = _gate(root, base)
    if case.declare is _reads_only:
        # The writing release: the read-only mark removed, its snapshot the reading
        # release's, which is now what a rollback returns to.
        reading = _git(root, "rev-parse", "HEAD")
        _acknowledge(root, [{k: v for k, v in entry.items() if k != "readsOnly"}])
        _generate(root, "records")
        _git(root, "add", "--all")
        _git(root, "commit", "--quiet", "--message", "the writing release")
        case.runs["writing release"] = _gate(root, reading)
        case.runs["writing release, against the release before the reading one"] = _gate(root, base)


def _with_and_without(root: Path, case: Case) -> None:
    base = _release(root)
    _, case.writers = _change(root, case.edits, case.declare, base)
    case.runs["acknowledged"] = _gate(root, base)
    _acknowledge(root, [])
    case.runs["not acknowledged"] = _gate(root, base)


def _tampered(how: Callable[[dict[str, Any]], None]) -> Callable[[Path, Case], None]:
    """The change acknowledged and its records generated, then the committed
    future-records.json edited by `how` (a fixture missing or out of date), as a change
    committed with a stale fixture would be."""

    def run(root: Path, case: Case) -> None:
        base = _release(root)
        _change(root, case.edits, case.declare, base)
        path = root / "api" / "compatibility" / "future-records.json"
        document = json.loads(path.read_text())
        how(document)
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        _git(root, "add", "--all")
        _git(root, "commit", "--quiet", "--message", "the fixture edited")
        case.runs["acknowledged"] = _gate(root, base)

    return run


def _strip_written(document: dict[str, Any]) -> None:
    for record in document["records"]:
        record.pop("written", None)


def _stale_written(document: dict[str, Any]) -> None:
    for record in document["records"]:
        if record["model"].endswith(":LearnerProfile"):
            record.get("written", {}).pop("hints", None)


CASES: dict[str, tuple[Case, Callable[[Path, Case], None]]] = {
    "tier, read only": (Case(TIER, _reads_only), _tier),
    "tier, not declared read only": (Case(TIER, _plain), _tier),
    "optional field on a tolerant model": (Case(HINTS, _plain), _with_and_without),
    "independent item type": (Case(_receipt("EXPORT#"), _independent), _with_and_without),
    "independent item type, under a key the release reads": (
        Case(_receipt("PROFILE"), _independent),
        _with_and_without,
    ),
    "strict root made tolerant": (Case(TOLERANT_PROFILE, _plain), _with_and_without),
    "strict root made tolerant, writing a new field": (
        Case(TOLERANT_PROFILE_WRITING, _plain),
        _with_and_without,
    ),
    "strict root, nested model made tolerant": (Case(TOLERANT_NESTED, _plain), _with_and_without),
    "strict root, nested model made tolerant, writing a new nested field": (
        Case(TOLERANT_NESTED_WRITING, _plain),
        _with_and_without,
    ),
    "strict root made tolerant, removing a field": (
        Case([*TOLERANT_PROFILE, *REMOVED_FIELD], _plain),
        _with_and_without,
    ),
    "strict root made tolerant, no written evidence": (
        Case(TOLERANT_PROFILE_WRITING, _plain),
        _tampered(_strip_written),
    ),
    "strict root made tolerant, stale written evidence": (
        Case(TOLERANT_PROFILE_WRITING, _plain),
        _tampered(_stale_written),
    ),
    "field on a strict model": (Case(STRICT_FIELD, _plain), _with_and_without),
    "removed field": (Case(REMOVED_FIELD, _plain), _with_and_without),
}


@pytest.fixture(scope="module")
def cases(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Case]:
    root = tmp_path_factory.mktemp("one-release-paths")
    with ThreadPoolExecutor(max_workers=len(CASES)) as pool:
        futures = [
            pool.submit(run, root / f"case{n}", case)
            for n, (case, run) in enumerate(CASES.values())
        ]
        for future in futures:
            future.result()
    return {name: case for name, (case, _) in CASES.items()}


def _has(lines: list[str], *texts: str) -> bool:
    return any(all(t in line for t in texts) for line in lines)


def test_a_limit_widened_for_reading_only_passes_and_its_writing_release_follows(
    cases: dict[str, Case],
) -> None:
    case = cases["tier, read only"]
    assert case.writers == "[]"  # the writers keep to the declared bound, checked
    assert case.runs["acknowledged"] == []
    assert case.runs["writing release"] == []
    # The writing release skipping its reading release: what it writes is refused.
    skipped = case.runs["writing release, against the release before the reading one"]
    assert _has(skipped, "less than or equal to 3"), skipped


def test_a_widened_limit_not_declared_read_only_fails(cases: dict[str, Case]) -> None:
    found = cases["tier, not declared read only"].runs["acknowledged"]
    assert _has(found, "stored-items.json", "less than or equal to 3"), found
    assert _has(found, "ships in two releases"), found


def test_an_optional_field_on_a_tolerant_model_passes_once_acknowledged(
    cases: dict[str, Case],
) -> None:
    case = cases["optional field on a tolerant model"]
    assert case.runs["acknowledged"] == []
    found = case.runs["not acknowledged"]
    assert _has(found, "Nothing acknowledges it."), found
    assert _has(found, "LearnerState", "does not know /hintsEnabled"), found


def test_an_independent_item_type_passes_once_acknowledged(cases: dict[str, Case]) -> None:
    case = cases["independent item type"]
    assert case.runs["acknowledged"] == []
    found = case.runs["not acknowledged"]
    assert _has(found, "Nothing acknowledges it."), found
    assert _has(found, "ExportReceipt", "no such model"), found


def test_an_item_type_under_a_key_the_release_reads_is_not_independent(
    cases: dict[str, Case],
) -> None:
    found = cases["independent item type, under a key the release reads"].runs["acknowledged"]
    assert _has(found, "ExportReceipt is stored under USER# PROFILE", "meets USER# PROFILE"), found


def test_a_strict_root_made_tolerant_passes_once_acknowledged(cases: dict[str, Case]) -> None:
    """The reading release of a strict model: raw items and behaviour are the release
    before's, and only the model's tolerance changes. The release before is not asked to
    keep unknown fields this release never writes."""
    case = cases["strict root made tolerant"]
    assert case.runs["acknowledged"] == []
    found = case.runs["not acknowledged"]
    assert _has(found, "Nothing acknowledges it."), found


def test_a_strict_root_made_tolerant_that_also_writes_a_field_still_fails(
    cases: dict[str, Case],
) -> None:
    found = cases["strict root made tolerant, writing a new field"].runs["acknowledged"]
    assert _has(found, "LearnerProfile", "refused"), found
    assert not _has(found, "Nothing acknowledges it."), found


def test_only_a_nested_model_made_tolerant_is_probed_with_what_the_root_writes(
    cases: dict[str, Case],
) -> None:
    """The root stays strict, so its records are the full-field `written` documents, and
    the release that writes a new nested field is refused by the release before."""
    assert cases["strict root, nested model made tolerant"].runs["acknowledged"] == []
    name = "strict root, nested model made tolerant, writing a new nested field"
    found = cases[name].runs["acknowledged"]
    assert _has(found, "LearnerProfile", "refused"), found
    assert not _has(found, "Nothing acknowledges it."), found


def test_an_acknowledged_tolerance_and_removal_is_refused_by_the_probe_itself(
    cases: dict[str, Case],
) -> None:
    found = cases["strict root made tolerant, removing a field"].runs["acknowledged"]
    assert _has(found, "PROGRESSION state: not written back as stored"), found
    assert not _has(found, "Nothing acknowledges it."), found


def test_written_evidence_must_be_there_and_current_for_the_gate_to_pass(
    cases: dict[str, Case],
) -> None:
    missing = cases["strict root made tolerant, no written evidence"].runs["acknowledged"]
    assert _has(missing, "no written evidence for newly tolerant root", "LearnerProfile"), missing
    stale = cases["strict root made tolerant, stale written evidence"].runs["acknowledged"]
    assert _has(stale, "written is stale", "/hints"), stale


@pytest.mark.parametrize(
    ("name", "finding"),
    [
        ("field on a strict model", "PROFILE profile: refused"),
        ("removed field", "PROGRESSION state: not written back as stored"),
    ],
)
def test_a_change_that_needs_two_releases_fails_in_one_even_acknowledged(
    cases: dict[str, Case], name: str, finding: str
) -> None:
    found = cases[name].runs["acknowledged"]
    assert _has(found, finding), found
    assert _has(found, "ships in two releases"), found
    assert not _has(found, "Nothing acknowledges it."), found
