"""The release gates: a change reaches main only when the release a rollback returns to
keeps every record it stores (the probe gate), and a gate that waits for a recorded
compatibility release checks that record against main's history.

Run against throwaway repositories, and against this repository's own gate file and
workflows: CI's ci-ok gate needs the job that runs it, and the deploy runs it first.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve().parent / "release_gates.py"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]


def _gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_gates", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _openapi(version: str) -> str:
    return f"openapi: 3.1.0\ninfo:\n  title: T\n  description: >\n    text\n  version: {version}\npaths: {{}}\n"


def _gate_file(
    met_by: dict[str, str] | None,
    *,
    evidence: bool = True,
    probe_gate: bool = False,
    schema: bool = False,
    changes: list[dict[str, object]] | None = None,
) -> str:
    gate: dict[str, object] = {"id": "g", "branch": "main", "fromContract": "1.7.0", "requires": "the compatibility release.", "metBy": met_by}
    if probe_gate:
        gate |= {"probe": "api/compatibility/"}
        if schema:
            gate |= {"schema": "api/compatibility/stored-schema.json", "schemaChanges": changes or []}
    elif evidence:
        gate |= {"compatibilityContract": "1.6.1", "probe": "api/compatibility/records.json"}
    return json.dumps({"gates": [gate]})


# Stand-ins for a release's stored models, without pydantic (these tests run on the standard
# library and pyyaml): "forbid" refuses a field it does not know, as 1.6.0's models do;
# "ignore" drops it on the way back; "keep" writes it back, as a tolerant release does. The
# probe writes back in the storage context (compat_probe.STORAGE_CONTEXT), as the adapter does.
_MODELS = """import json


class LearnerState:
    FIELDS = ("version", "totalXp")
    MODE = "{mode}"
    model_fields = dict.fromkeys(FIELDS)

    def __init__(self, data):
        self.data = data
        self.__pydantic_extra__ = {{k: v for k, v in data.items() if k not in self.FIELDS}}

    def __getattr__(self, name):
        return self.__dict__["data"][name]

    @classmethod
    def model_validate_json(cls, text):
        data = json.loads(text)
        unknown = set(data) - set(cls.FIELDS)
        if unknown and cls.MODE == "forbid":
            raise ValueError(f"{{len(unknown)}} validation errors for LearnerState\\nextra")
        if cls.MODE == "ignore":
            data = {{k: v for k, v in data.items() if k in cls.FIELDS}}
        return cls(data)

    def model_dump_json(self, context=None):
        assert context == {{"phishai.storage": True}}
        return json.dumps(self.data)
"""

# What a later release writes: a field the release under test does not know, nested.
_RECORDS = {"expect": "kept", "records": [{"model": "stored.models:LearnerState", "what": "t", "stored": {"version": 3, "totalXp": 10, "openRound": {"check": {"fixItId": "x"}}}}]}
# A second records file, as a later release adds one to api/compatibility/.
_MORE = {"expect": "kept", "records": [{"model": "stored.models:LearnerState", "what": "more", "stored": {"version": 4, "revisits": [1]}}]}


def _local_python(_backend: Path) -> list[str]:
    """The release's backend run with this interpreter (no uv, no dependencies to install)."""
    return [sys.executable, "-I"]


def _commit(
    repo: Path,
    version: str,
    met_by: dict[str, str] | None = None,
    *,
    models: str | None = "keep",
    evidence: bool = True,
    probe_gate: bool = False,
    snapshot: dict[str, object] | None = None,
    changes: list[dict[str, object]] | None = None,
) -> str:
    """A commit of the gate file, records and probe, with a backend whose stored models
    behave as `models` says, or none (`models=None`: no release of the backend yet), and
    with `snapshot`, its stored-schema snapshot, under a gate that compares it."""
    (repo / "api" / "compatibility").mkdir(parents=True, exist_ok=True)
    (repo / "api" / "openapi.yaml").write_text(_openapi(version))
    gate = _gate_file(met_by, evidence=evidence, probe_gate=probe_gate, schema=snapshot is not None, changes=changes)
    (repo / "api" / "release-gates.json").write_text(gate)
    if snapshot is not None:
        (repo / "api" / "compatibility" / "stored-schema.json").write_text(json.dumps(snapshot))
    (repo / "api" / "compatibility" / "records.json").write_text(json.dumps(_RECORDS))
    if probe_gate:
        (repo / "api" / "compatibility" / "zz-more.json").write_text(json.dumps(_MORE))
    (repo / ".github" / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".github" / "scripts" / "compat_probe.py").write_text((SCRIPT.parent / "compat_probe.py").read_text())
    if models is None:
        subprocess.run([*GIT, "-C", str(repo), "rm", "-rq", "--ignore-unmatch", "backend"], check=True)
    else:
        (repo / "backend" / "src" / "stored").mkdir(parents=True, exist_ok=True)
        (repo / "backend" / "src" / "stored" / "__init__.py").write_text("")
        (repo / "backend" / "src" / "stored" / "models.py").write_text(_MODELS.format(mode=models))
    subprocess.run([*GIT, "-C", str(repo), "add", "."], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "--allow-empty", "-m", version], check=True)
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run([*GIT, "init", "-q", "-b", "main", str(tmp_path)], check=True)
    return tmp_path


# The probe gate: the release a rollback returns to must keep every record.


def test_the_first_release_of_the_backend_must_keep_records_itself(repo: Path) -> None:
    """main holds no release of the backend (prod serves none): nothing to roll back to,
    so the change's own backend must pass, to be a release the next one can roll back to."""
    gates = _gates()
    base = _commit(repo, "1.0.0", models=None, probe_gate=True)
    _commit(repo, "1.7.0", models="keep", probe_gate=True)
    assert gates.problems(repo, "main", base, _local_python) == []
    _commit(repo, "1.7.0", models="forbid", probe_gate=True)
    (found, *more) = gates.problems(repo, "main", base, _local_python)
    assert "the compatibility probe failed against HEAD" in found
    assert "refused (ValueError: 1 validation errors for LearnerState)" in found
    assert len(more) == 1  # the second records file, named
    assert "zz-more.json: record 0" in more[0]


def test_a_change_is_held_back_while_the_release_before_it_loses_records(repo: Path) -> None:
    """The precise rule: the release on main before a change that stores new fields must
    read them and write them back whole. A release that refuses them (1.6.0's strict
    models) or drops them holds every later change back until a tolerant one is there."""
    gates = _gates()
    for models, finding in (("forbid", "refused (ValueError"), ("ignore", "not written back whole: /openRound")):
        strict = _commit(repo, "1.6.0", models=models, probe_gate=True)
        _commit(repo, "1.7.0", models="keep", probe_gate=True)
        found = gates.problems(repo, "main", strict, _local_python)
        assert found, models
        assert all(f"the compatibility probe failed against {strict}" in f for f in found)
        assert finding in found[0]
        assert "may reach main only after this is true: the compatibility release." in found[0]
    tolerant = _commit(repo, "1.7.0", models="keep", probe_gate=True)
    _commit(repo, "1.8.0", models="keep", probe_gate=True)
    assert gates.problems(repo, "main", tolerant, _local_python) == []


def test_the_deploy_run_probes_the_release_before_the_pushed_commit(repo: Path) -> None:
    """The deploy passes the pushed commit itself as the base: the release a rollback
    returns to is then its first parent, not the change."""
    gates = _gates()
    _commit(repo, "1.6.0", models="forbid", probe_gate=True)
    head = _commit(repo, "1.7.0", models="keep", probe_gate=True)
    (found, *_) = gates.problems(repo, "main", head, _local_python)
    assert "failed against" in found
    assert head not in found
    assert gates.previous_release(repo, head) != head


def test_the_release_prod_serves_is_probed_too_when_it_is_recorded(repo: Path) -> None:
    """After a rollback prod may serve an older commit than main's: the owner records it as
    metBy, and it must keep the records as well, at any contract version (the probe is
    the evidence)."""
    gates = _gates()
    serving = _commit(repo, "1.7.0", models="forbid", probe_gate=True)
    base = _commit(repo, "1.7.0", models="keep", probe_gate=True)
    _commit(repo, "1.8.0", {"contract": "1.7.0", "commit": serving}, probe_gate=True)
    found = gates.problems(repo, "main", base, _local_python)
    assert found
    assert all(f"failed against {serving}" in f for f in found)
    fixed = _commit(repo, "1.7.0", models="keep", probe_gate=True)
    _commit(repo, "1.8.0", {"contract": "1.7.0", "commit": fixed}, probe_gate=True)
    assert gates.problems(repo, "main", fixed, _local_python) == []
    _commit(repo, "1.8.0", {"contract": "1.6.9", "commit": fixed}, probe_gate=True)
    (wrong,) = gates.problems(repo, "main", fixed, _local_python)
    assert "carries contract 1.7.0, not the recorded 1.6.9." in wrong


def test_a_recorded_serving_release_must_be_on_main(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True)
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "-b", "elsewhere"], check=True)
    off_main = _commit(repo, "1.7.0", probe_gate=True)
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "main"], check=True)
    _commit(repo, "1.8.0", {"contract": "1.7.0", "commit": off_main}, probe_gate=True)
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert "is not on main" in found


def test_the_probe_gate_spares_dev_and_contracts_below_it(repo: Path) -> None:
    gates = _gates()
    _commit(repo, "1.6.0", models="forbid", probe_gate=True)
    head = _commit(repo, "1.6.5", models="forbid", probe_gate=True)
    assert gates.problems(repo, "main", head, _local_python) == []  # below fromContract
    head = _commit(repo, "1.7.0", models="forbid", probe_gate=True)
    assert gates.problems(repo, "dev", head, _local_python) == []  # the gate is for main only


def test_a_field_the_release_before_does_not_know_holds_the_change_back(repo: Path) -> None:
    """The two-step rule: what the change can store (a "known" records file) must be known
    to the release a rollback returns to, which keeping it as an unknown field is not."""
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True)
    shapes = {"expect": "known", "records": [{"model": "stored.models:LearnerState", "what": "every field set", "stored": {"version": 1, "totalXp": 2, "streakFreezes": 1}}]}
    (repo / "api" / "compatibility" / "shapes.json").write_text(json.dumps(shapes))
    subprocess.run([*GIT, "-C", str(repo), "add", "."], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "-m", "1.8.0"], check=True)
    found = gates.problems(repo, "main", base, _local_python)
    assert any("does not know /streakFreezes" in p for p in found)
    assert any("ships in two releases" in p for p in found)


# The stored schema: any difference from the release a rollback returns to is held back
# until exactly that difference is acknowledged.

_SCHEMA = {
    "description": "d",
    "roots": {"stored.models:LearnerState": "LearnerState"},
    "definitions": {
        "LearnerState": {"properties": {"version": {"type": "integer"}}, "type": "object"},
        "Phase": {"enum": ["first", "review"], "type": "string"},
    },
}


def _widened() -> dict[str, object]:
    changed = json.loads(json.dumps(_SCHEMA))
    changed["definitions"]["Phase"]["enum"].append("revisit")
    changed["definitions"]["LearnerState"]["properties"]["reviews"] = {"maxItems": 31, "type": "array"}
    return changed


def _entry(gates: ModuleType, old: dict[str, object], new: dict[str, object], **more: object) -> dict[str, object]:
    return {
        "from": gates.fingerprint(old),
        "to": gates.fingerprint(new),
        "changed": ["LearnerState", "Phase"],
        "rollbackSafe": "step one of revisits: nothing writes the value yet",
        "decidedBy": "owner",
    } | more


def test_an_identical_stored_schema_passes(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    _commit(repo, "1.8.0", probe_gate=True, snapshot={**_SCHEMA, "description": "reworded"})
    assert gates.problems(repo, "main", base, _local_python) == []


def test_a_changed_stored_schema_is_held_back_and_shown(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=_widened())
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert f"the stored schema differs from {base}'s" in found
    assert "in LearnerState, Phase. Nothing acknowledges it." in found
    assert '/enum: + "revisit"' in found
    assert '/properties/reviews: added {"maxItems": 31, "type": "array"}' in found
    assert "ships in two releases" in found
    assert f'"from": "{gates.fingerprint(_SCHEMA)}"' in found
    assert gates.main(["--repo", str(repo), "--branch", "main", "--base", base]) == 1


def test_an_acknowledged_difference_passes_and_only_that_one(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=_widened(), changes=[_entry(gates, _SCHEMA, _widened())])
    assert gates.problems(repo, "main", base, _local_python) == []
    # The same entry does not let a different difference through.
    further = _widened()
    further["definitions"]["Phase"]["enum"].append("replay")
    _commit(repo, "1.8.0", probe_gate=True, snapshot=further, changes=[_entry(gates, _SCHEMA, _widened())])
    assert "Nothing acknowledges it." in gates.problems(repo, "main", base, _local_python)[0]


@pytest.mark.parametrize(
    ("more", "finding"),
    [
        ({"changed": ["Phase"]}, "it names Phase as changed, and the difference changes LearnerState, Phase"),
        ({"rollbackSafe": "<why a rollback ...>"}, "its rollbackSafe statement is missing"),
        ({"rollbackSafe": "  "}, "its rollbackSafe statement is missing"),
        ({"decidedBy": None}, "it does not say who decided"),
        ({"rollbackSafe": "TODO"}, "its rollbackSafe statement is a placeholder"),
        ({"rollbackSafe": "tbd."}, "its rollbackSafe statement is a placeholder"),
        ({"rollbackSafe": "N/A"}, "its rollbackSafe statement is a placeholder"),
        ({"rollbackSafe": "TODO: say why a rollback across this change is safe later"}, "its rollbackSafe statement is a placeholder"),
        ({"rollbackSafe": "safe, reviewed"}, "its rollbackSafe statement is shorter than"),
        ({"decidedBy": "TODO"}, "it does not say who decided"),
        ({"decidedBy": "n/a"}, "it does not say who decided"),
    ],
    ids=[
        "other definitions", "the placeholder", "blank", "nobody decided", "TODO", "TBD", "n/a",
        "a TODO with words", "too short", "decided by TODO", "decided by n/a",
    ],
)
def test_an_incomplete_acknowledgement_is_not_one(repo: Path, more: dict[str, object], finding: str) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=_widened(), changes=[_entry(gates, _SCHEMA, _widened(), **more)])
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert "The entry for this pair is not enough" in found
    assert finding in found


def test_a_release_from_before_snapshots_compares_as_empty(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=_SCHEMA)
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert f"({gates.fingerprint({})} -> {gates.fingerprint(_SCHEMA)})" in found
    assert "roots:" in found


def test_a_change_without_its_snapshot_fails_closed(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=_SCHEMA)
    (repo / "api" / "compatibility" / "stored-schema.json").unlink()
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert "the change has no api/compatibility/stored-schema.json" in found


def test_the_recorded_serving_release_is_compared_too(repo: Path) -> None:
    gates = _gates()
    serving = _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    base = _commit(repo, "1.7.0", probe_gate=True, snapshot=_widened())
    _commit(repo, "1.8.0", {"contract": "1.7.0", "commit": serving}, probe_gate=True, snapshot=_widened())
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert f"differs from {serving}'s" in found


def test_without_a_release_on_main_there_is_no_schema_to_compare(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.0.0", models=None, probe_gate=True)
    _commit(repo, "1.7.0", probe_gate=True, snapshot=_widened())
    assert gates.problems(repo, "main", base, _local_python) == []


def test_the_snapshot_is_not_a_records_file(repo: Path) -> None:
    gates = _gates()
    _commit(repo, "1.7.0", probe_gate=True, snapshot=_SCHEMA)
    files = gates.records_files(repo, Path("api/compatibility"), Path("api/compatibility/stored-schema.json"))
    assert {f.name for f in files} == {"records.json", "zz-more.json"}


# The one-release paths an acknowledgement opens (docs/architecture.md, Stored records,
# Two-step changes); backend/tests/adapters/test_one_release_paths.py runs each end to end
# with the real models.

_TOLERANT = {"extra": "allow"}


def _tolerant(**properties: object) -> dict[str, object]:
    return {
        "description": "d",
        "roots": {"stored.models:LearnerState": "LearnerState"},
        "definitions": {
            "LearnerState": {
                "properties": {"version": {"type": "integer"}, "reviews": {"items": {"type": "string"}, "maxItems": 30, "type": "array"}, **properties},
                "required": ["version"],
                "type": "object",
                "x-config": _TOLERANT,
            },
        },
        "serialization": {
            "LearnerState": {"properties": {"version": {"type": "integer"}, **properties}, "required": ["version", *properties], "type": "object"},
        },
    }


def test_an_optional_field_added_to_a_tolerant_model_is_additive() -> None:
    gates = _gates()
    before, after = _tolerant(), _tolerant(hintsEnabled={"default": False, "type": "boolean"})
    assert gates.additive_fields(before, after, "LearnerState") == ["hintsEnabled"]
    entry = _entry(gates, before, after, changed=["LearnerState", "serialization:LearnerState"])
    assert gates.allowances(before, after, entry)["preserved"] == [["LearnerState", "hintsEnabled"]]
    # Required, on a strict model, or beside any other change: not additive.
    required = json.loads(json.dumps(after))
    required["definitions"]["LearnerState"]["required"].append("hintsEnabled")
    strict = json.loads(json.dumps(after))
    strict["definitions"]["LearnerState"]["x-config"] = {"extra": "forbid"}
    strict_before = json.loads(json.dumps(before))
    strict_before["definitions"]["LearnerState"]["x-config"] = {"extra": "forbid"}
    more = json.loads(json.dumps(after))
    more["definitions"]["LearnerState"]["properties"]["version"]["maximum"] = 9
    assert gates.additive_fields(before, required, "LearnerState") is None
    assert gates.additive_fields(strict_before, strict, "LearnerState") is None
    assert gates.additive_fields(before, more, "LearnerState") is None
    assert gates.additive_fields(before, before, "LearnerState") is None


def test_a_limit_widened_for_reading_only_is_declared_with_the_release_bound() -> None:
    gates = _gates()
    before = _tolerant()
    after = json.loads(json.dumps(before))
    after["definitions"]["LearnerState"]["properties"]["reviews"]["maxItems"] = 31
    assert gates.widened_limits(before, after) == {"LearnerState/reviews maxItems": 30}
    changed = sorted(gates.schema_differences(before, after))

    def found(reads_only: object) -> list[str]:
        entry = _entry(gates, before, after, changed=changed, readsOnly=reads_only)
        return gates.compare_schemas(before, after, [entry], "it")

    assert found({"LearnerState/reviews maxItems": 30}) == []
    assert "the release's bound is 30" in found({"LearnerState/reviews maxItems": 31})[0]
    assert "not a limit this change widens" in found({"LearnerState/version maximum": 3})[0]
    assert "must map each limit" in found(["LearnerState/reviews maxItems"])[0]
    # The gate prints the declaration a reading release would add.
    (shown,) = gates.compare_schemas(before, after, [], "it")
    assert '"readsOnly": {"LearnerState/reviews maxItems": 30}' in shown
    assert "WRITER_CAPS" in shown


def test_an_independent_root_must_be_one_the_change_adds() -> None:
    gates = _gates()
    before = _tolerant()
    after = json.loads(json.dumps(before))
    after["roots"]["stored.models:ExportReceipt"] = "ExportReceipt"
    after["definitions"]["ExportReceipt"] = {"properties": {}, "type": "object"}
    changed = sorted(gates.schema_differences(before, after))
    ok = _entry(gates, before, after, changed=changed, independentRoots=["ExportReceipt"])
    assert gates.compare_schemas(before, after, [ok], "it") == []
    assert gates.allowances(before, after, ok)["independentRoots"] == ["ExportReceipt"]
    old = _entry(gates, before, after, changed=changed, independentRoots=["LearnerState"])
    assert "LearnerState, which is not a root this change adds" in gates.compare_schemas(before, after, [old], "it")[0]


def test_identical_snapshots_may_carry_acknowledged_differences_in_meaning() -> None:
    """A change that alters what a read path returns from the same items, its snapshot
    unchanged: the entry for that pair (from and to one fingerprint) lists them."""
    gates = _gates()
    same = _tolerant()
    entry = _entry(gates, same, same, changed=[], probeDifferences=["/reads/view getProgression USER#u/level"])
    assert gates.compare_schemas(same, same, [entry], "it") == []
    assert gates.allowances(same, same, entry)["probeDifferences"] == ["/reads/view getProgression USER#u/level"]
    unsigned = entry | {"rollbackSafe": "TODO"}
    (found,) = gates.compare_schemas(same, same, [unsigned], "it")
    assert "the entry for that pair is not enough" in found
    wrong = entry | {"probeDifferences": ["reads/x"]}
    assert "probeDifferences must list paths" in gates.compare_schemas(same, same, [wrong], "it")[0]


# A stand-in reader that knows `allowed` and lays out one key space, as
# backend/tests/stored_items.py does.
_ALLOWING_READER = """class Layout:
    def __init__(self, partition, sort):
        self.partition, self.sort = partition, sort


LAYOUT = (Layout("USER#", "PROGRESSION"), Layout("USER#", "QUOTA#"))


def read_back(fixture, allowed=()):
    found = [("/reads/quota USER#u QUOTA#m#d/user", "this release has 0, the journey 1")]
    return [f"expected {p}: {line}" for p, line in found if not any(p == a or p.startswith(a + "/") for a in allowed)]
"""


def _allowing(repo: Path, version: str, layout: list[dict[str, object]], changes: list[dict[str, object]] | None = None, snapshot: dict[str, object] | None = None) -> str:
    _items_gate(repo, version)
    gate = json.loads((repo / "api" / "release-gates.json").read_text())
    gate["gates"][0] |= {"schema": "api/compatibility/stored-schema.json", "schemaChanges": changes or []}
    (repo / "api" / "release-gates.json").write_text(json.dumps(gate))
    (repo / "api" / "compatibility" / "stored-schema.json").write_text(json.dumps(snapshot or _SCHEMA))
    path = repo / "api" / "compatibility" / "stored-items.json"
    fixture = json.loads(path.read_text()) | {"layout": layout}
    path.write_text(json.dumps(fixture))
    (repo / "backend" / "tests" / "stored_items.py").write_text(_ALLOWING_READER)
    subprocess.run([*GIT, "-C", str(repo), "add", "-A"], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "-m", f"{version} allowing"], check=True)
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def test_the_probe_accepts_only_the_differences_in_meaning_acknowledged(repo: Path) -> None:
    gates = _gates()
    base = _allowing(repo, "1.7.0", [])
    _allowing(repo, "1.8.0", [])
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "expected /reads/quota USER#u QUOTA#m#d/user: this release has 0, the journey 1" in found
    entry = _entry(gates, _SCHEMA, _SCHEMA, changed=[], probeDifferences=["/reads/quota USER#u QUOTA#m#d"])
    _allowing(repo, "1.8.0", [], changes=[entry])
    assert gates.problems(repo, "main", base, _local_python) == []


def test_an_independent_item_type_must_keep_out_of_every_key_space_the_release_reads(repo: Path) -> None:
    gates = _gates()
    base = _allowing(repo, "1.7.0", [], snapshot=_SCHEMA)
    after = json.loads(json.dumps(_SCHEMA))
    after["roots"]["stored.models:ExportReceipt"] = "ExportReceipt"
    after["definitions"]["ExportReceipt"] = {"properties": {}, "type": "object"}
    entry = _entry(gates, _SCHEMA, after, changed=sorted(gates.schema_differences(_SCHEMA, after)), independentRoots=["ExportReceipt"], probeDifferences=["/reads"])

    def receipt(sort: str) -> list[dict[str, object]]:
        return [{"partition": "USER#", "sort": sort, "attribute": "receipt", "encoding": "map", "model": "stored.models:ExportReceipt", "required": True}]

    _allowing(repo, "1.8.0", receipt("EXPORT#"), changes=[entry], snapshot=after)
    assert gates.problems(repo, "main", base, _local_python) == []
    _allowing(repo, "1.8.0", receipt("QUOTA#export#"), changes=[entry], snapshot=after)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "ExportReceipt is stored under USER# QUOTA#export#, which meets USER# QUOTA#" in found
    _allowing(repo, "1.8.0", [], changes=[entry], snapshot=after)
    assert "the change's layout names no key space for ExportReceipt" in "\n".join(gates.problems(repo, "main", base, _local_python))


# The raw-items probe: the release's own reader (backend/tests/stored_items.py) over the
# change's raw items. A stand-in reader here: it refuses an item holding "unreadable".
_READER = """def read_back(fixture):
    return [f"{i['pk']['S']} {i['sk']['S']} state: refused" for i in fixture["items"] if "unreadable" in str(i)]
"""


def _items_gate(repo: Path, version: str, *, reader: bool = True, unreadable: bool = False, items: bool = True) -> str:
    """A probe gate with raw items, and a backend with (or without) its raw-items reader."""
    _commit(repo, version, probe_gate=True)
    gate = json.loads((repo / "api" / "release-gates.json").read_text())
    gate["gates"][0]["items"] = "api/compatibility/stored-items.json"
    (repo / "api" / "release-gates.json").write_text(json.dumps(gate))
    path = repo / "api" / "compatibility" / "stored-items.json"
    value = "unreadable" if unreadable else "fine"
    if items:
        path.write_text(json.dumps({"expect": "readable", "now": "2026-11-26T00:00:00+00:00", "items": [{"pk": {"S": "USER#u"}, "sk": {"S": "PROGRESSION"}, "state": {"S": value}}]}))
    else:
        path.unlink(missing_ok=True)
    tests = repo / "backend" / "tests"
    if reader:
        tests.mkdir(parents=True, exist_ok=True)
        (tests / "__init__.py").write_text("")
        (tests / "stored_items.py").write_text(_READER)
    elif tests.exists():
        subprocess.run([*GIT, "-C", str(repo), "rm", "-rq", "backend/tests"], check=True)
    subprocess.run([*GIT, "-C", str(repo), "add", "-A"], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "--allow-empty", "-m", f"{version} items"], check=True)
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def test_the_stored_items_are_not_a_records_file(repo: Path) -> None:
    gates = _gates()
    _items_gate(repo, "1.7.0")
    files = gates.records_files(repo, Path("api/compatibility"), None, Path("api/compatibility/stored-items.json"))
    assert {f.name for f in files} == {"records.json", "zz-more.json"}


def test_the_release_before_reads_the_changes_raw_items_with_its_own_reader(repo: Path) -> None:
    gates = _gates()
    base = _items_gate(repo, "1.7.0")
    _items_gate(repo, "1.8.0")
    assert gates.problems(repo, "main", base, _local_python) == []
    _items_gate(repo, "1.8.0", unreadable=True)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert f"the compatibility probe failed against {base}: stored-items.json: USER#u PROGRESSION state: refused" in found
    assert "ships in two releases" in found


def test_a_release_without_a_raw_items_reader_fails_closed(repo: Path) -> None:
    gates = _gates()
    base = _items_gate(repo, "1.7.0", reader=False)
    _items_gate(repo, "1.8.0")
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "the release has no raw-items reader" in found


def test_a_change_without_its_raw_items_fails_closed(repo: Path) -> None:
    gates = _gates()
    base = _items_gate(repo, "1.7.0")
    _items_gate(repo, "1.8.0", items=False)
    (found,) = gates.problems(repo, "main", base, _local_python)
    assert "The change has no api/compatibility/stored-items.json" in found


def test_the_first_release_reads_its_own_raw_items(repo: Path) -> None:
    gates = _gates()
    _commit(repo, "1.6.0", models=None)
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    _items_gate(repo, "1.7.0", unreadable=True)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "the compatibility probe failed against HEAD: stored-items.json" in found


def test_the_probe_environment_is_installed_as_the_lambda_package_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pinned and hash checked from the release's own lockfile, binary wheels only, no
    resolution, the project itself from source; and a setup that fails fails closed."""
    gates = _gates()
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text('[project]\nname = "x"\nrequires-python = ">=3.14,<3.15"\n')
    ran: list[list[str]] = []

    def fake(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        ran.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(gates.subprocess, "run", fake)
    python = gates.release_python(backend)
    export, venv, install = ran
    assert export[:2] == ["uv", "export"]
    assert {"--frozen", "--no-dev", "--no-emit-project"} <= set(export)
    assert export[export.index("--group") + 1] == "probe"  # moto, for the raw-items reader
    assert venv[:2] == ["uv", "venv"] and ">=3.14,<3.15" in venv
    assert install[:3] == ["uv", "pip", "install"]
    assert {"--require-hashes", "--no-deps"} <= set(install)
    assert install[install.index("--only-binary") + 1] == ":all:"
    assert python == [str(tmp_path / "probe-environment" / "bin" / "python"), "-I"]

    def failing(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 2, "", "error: hash mismatch")

    monkeypatch.setattr(gates.subprocess, "run", failing)
    with pytest.raises(gates.ProbeSetupError, match="hash mismatch"):
        gates.release_python(backend)


def test_a_probe_environment_that_cannot_be_set_up_fails_closed(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True)
    _commit(repo, "1.8.0", probe_gate=True)

    def refuse(_backend: Path) -> list[str]:
        raise gates.ProbeSetupError("uv pip install failed (exit 2): error: hash mismatch")

    (found,) = gates.problems(repo, "main", base, refuse)
    assert "could not set up" in found
    assert "hash mismatch" in found


def test_without_uv_the_probe_gate_fails_closed(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.7.0", probe_gate=True)
    _commit(repo, "1.8.0", probe_gate=True)
    (found,) = gates.problems(repo, "main", base, lambda _: ["no-such-python-for-the-probe"])
    assert "the compatibility probe needs no-such-python-for-the-probe, which is not installed." in found


# A gate that waits for a recorded compatibility release (no such gate is live; the script
# keeps the rule for one that names an exact version).


def test_1_7_0_is_held_back_from_main_until_the_compatibility_release_is_recorded(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    _commit(repo, "1.7.0")
    found = gates.problems(repo, "main", base)
    assert len(found) == 1
    assert "1.7.0 or later may reach main only after" in found[0]
    assert "the compatibility release." in found[0]
    assert "record it in api/release-gates.json" in found[0]
    assert gates.main(["--repo", str(repo), "--branch", "main", "--base", base]) == 1


def test_dev_and_contracts_below_the_gate_pass(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    assert gates.problems(repo, "main", base) == []  # 1.6.0 is not held back
    head = _commit(repo, "1.7.0")
    assert gates.problems(repo, "dev", head) == []  # the gate is for main only


def test_a_recorded_compatibility_release_on_main_opens_the_gate(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible})
    assert gates.problems(repo, "main", compatible, _local_python) == []


def test_a_gate_without_a_probe_is_met_by_its_record_alone(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1", evidence=False)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible}, evidence=False)
    assert gates.main(["--repo", str(repo), "--branch", "main", "--base", compatible]) == 0


def test_the_plain_release_below_the_gate_is_not_the_compatibility_release(repo: Path) -> None:
    """Third review: metBy naming the plain 1.6.0 commit (whose stored models forbid unknown
    fields) passed, because the gate checked only ancestry and "an older version". The gate
    now wants the exact compatibility version, and the release's own models to pass."""
    gates = _gates()
    plain = _commit(repo, "1.6.0", models="forbid")
    _commit(repo, "1.7.0", {"contract": "1.6.0", "commit": plain})
    (found,) = gates.problems(repo, "main", plain, _local_python)
    assert "carries contract 1.6.0, not the compatibility release 1.6.1" in found


@pytest.mark.parametrize(
    ("models", "finding"),
    [("forbid", "refused (ValueError: 1 validation errors for LearnerState)"), ("ignore", "not written back whole: /openRound")],
)
def test_a_release_at_the_right_version_whose_models_lose_records_is_refused(repo: Path, models: str, finding: str) -> None:
    """The version is a label; the probe is the evidence. A 1.6.1 whose models refuse a
    later contract's record, or read it and drop what they do not know (which would reset
    the log counts on the way back), does not meet the gate."""
    gates = _gates()
    labelled = _commit(repo, "1.6.1", models=models)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": labelled})
    (found,) = gates.problems(repo, "main", labelled, _local_python)
    assert f"the compatibility probe failed against {labelled}" in found
    assert finding in found


def test_the_probe_runs_the_recorded_commit_not_the_working_tree(repo: Path) -> None:
    """The models probed are the recorded commit's own: fixing them in the change under
    test, after that release, proves nothing about the release."""
    gates = _gates()
    labelled = _commit(repo, "1.6.1", models="forbid")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": labelled}, models="keep")
    assert "refused" in gates.problems(repo, "main", labelled, _local_python)[0]


def test_without_uv_the_probe_fails_closed(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible})
    (found,) = gates.problems(repo, "main", compatible, lambda _: ["no-such-python-for-the-probe"])
    assert "the compatibility probe needs no-such-python-for-the-probe, which is not installed." in found


def test_a_recorded_release_that_is_not_on_main_or_not_below_the_gate_is_refused(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "-b", "elsewhere"], check=True)
    off_main = _commit(repo, "1.6.1")
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "main"], check=True)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": off_main})
    assert "is not on main" in gates.problems(repo, "main", base)[0]
    # On main, but at 1.7.0 itself: it is not the release the gate waits for.
    too_new = _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": "0" * 40})
    _commit(repo, "1.7.0", {"contract": "1.7.0", "commit": too_new})
    assert "carries contract 1.7.0" in gates.problems(repo, "main", too_new)[0]
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": "abc"})
    assert "full commit id" in gates.problems(repo, "main", too_new)[0]


# This repository's gate.


def _live_gate(gates: ModuleType) -> object:
    (gate,) = [g for g in gates.load_gates((REPO_ROOT / "api" / "release-gates.json").read_text()) if g.from_contract == (1, 7, 0)]
    return gate


def test_this_repository_holds_main_to_the_probe_of_every_records_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """The live gate is a probe gate for main over every file in api/compatibility/: the
    records each release stores and the future records. Dev is never held back. Whatever
    release main holds before the change is what is probed (the probe itself is stubbed
    here: this suite has no backend environment)."""
    gates = _gates()
    gate = _live_gate(gates)
    assert gate.branch == "main"
    assert gate.compatibility_contract is None
    assert gate.probe == Path("api/compatibility")
    assert gate.schema == Path("api/compatibility/stored-schema.json")
    snapshot = json.loads((REPO_ROOT / gate.schema).read_text())
    assert snapshot["roots"] and snapshot["definitions"]
    for entry in gate.schema_changes:  # each acknowledgement is complete
        assert gates._FINGERPRINT.match(entry["from"]) and gates._FINGERPRINT.match(entry["to"])
        assert entry["changed"] and not gates.acknowledgement_problems(entry, entry["changed"])
    assert gate.items == Path("api/compatibility/stored-items.json")
    items = json.loads((REPO_ROOT / gate.items).read_text())
    assert items["expect"] == "readable" and items["items"] and items["viewers"]
    files = gates.records_files(REPO_ROOT, gate.probe, gate.schema, gate.items)
    assert {f.name for f in files} == {"progression-1.7.0.json", "future-records.json"}
    expect = {f.name: json.loads(f.read_text())["expect"] for f in files}
    assert expect == {"progression-1.7.0.json": "known", "future-records.json": "kept"}
    future = json.loads((REPO_ROOT / "api" / "compatibility" / "future-records.json").read_text())
    assert {r["model"].rpartition(":")[2] for r in future["records"]} >= {"LearnerState", "ClosedRecord", "PoolItem"}
    assert gates.problems(REPO_ROOT, "dev", "HEAD") == []
    probed: list[tuple[str, list[Path]]] = []
    def fake_probe(_repo: Path, commit: str, records: list[Path], _python: object, items: Path | None = None, allow: object = None) -> list[str]:
        assert items == gate.items
        assert allow is None
        probed.append((commit, list(records)))
        return ["lost"]

    monkeypatch.setattr(gates, "run_probe", fake_probe)
    monkeypatch.setattr(gates, "schema_problems", lambda *_args: ([], None))
    assert gates.problems(REPO_ROOT, "main", "HEAD")
    ((commit, records),) = probed
    assert records == files
    assert commit in {gates.previous_release(REPO_ROOT, "HEAD"), "HEAD"}
    # The runbook that tells the owner what to record and when (under infra/, which runs
    # this suite; the guides under docs/ never do, test_ci_docs_job.py).
    runbook = " ".join((REPO_ROOT / "infra" / "README.md").read_text().split())
    assert "the release a rollback returns to" in runbook
    assert "future-records.json" in runbook
    assert "stored-schema.json" in runbook and "schemaChanges" in runbook


def _jobs(workflow: str) -> dict:
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / workflow).read_text())["jobs"]


def test_ci_runs_the_gate_on_every_change_and_ci_ok_needs_it() -> None:
    jobs = _jobs("ci.yml")
    job = jobs["release-gates"]
    assert "needs" not in job and "if" not in job  # every pull request and push
    assert "release-gates" in jobs["ci-ok"]["needs"]
    (checkout,) = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["fetch-depth"] == 0  # the recorded commit is looked up in history
    (step,) = [s for s in job["steps"] if "release_gates.py" in str(s.get("run", ""))]
    assert step["run"] == 'python3 .github/scripts/release_gates.py --branch "$TARGET_BRANCH" --base "$TARGET_SHA"'
    _uv_before(job["steps"], step)
    assert step["env"]["TARGET_BRANCH"] == "${{ github.base_ref || github.ref_name }}"
    assert step["env"]["TARGET_SHA"] == "${{ github.event.pull_request.base.sha || github.sha }}"


def test_the_deploy_runs_the_gate_before_it_selects_an_environment() -> None:
    """In a job of its own that reads the repository only, which the environment's job
    (and through it every deploy job) needs."""
    jobs = _jobs("deploy.yml")
    gate = jobs["release-gates"]
    assert "needs" not in gate and "if" not in gate
    assert gate["permissions"] == {"contents": "read"}
    assert "outputs" not in gate and "environment" not in gate
    assert jobs["config"]["needs"] == ["release-gates"]
    assert not [s for s in jobs["config"]["steps"] if "release_gates.py" in str(s.get("run", ""))]
    (checkout,) = [s for s in gate["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["persist-credentials"] is False
    (step,) = [s for s in gate["steps"] if s.get("name") == "Release gates"]
    assert step["run"] == 'python3 .github/scripts/release_gates.py --branch "$GITHUB_REF_NAME" --base "$GITHUB_SHA"'
    _uv_before(gate["steps"], step)


def test_the_gate_stops_within_its_jobs_time() -> None:
    """The gate's own deadline (every set-up and probe together) ends before the jobs that
    run it are cancelled, so a slow probe fails closed with the gate's message."""
    gates = _gates()
    for workflow in ("ci.yml", "deploy.yml"):
        assert _jobs(workflow)["release-gates"]["timeout-minutes"] == gates.JOB_MINUTES
    assert gates.GATE_SECONDS + 120 <= gates.JOB_MINUTES * 60


_SLOW_READER = """import time


def read_back(fixture):
    time.sleep(30)
    return []
"""


def test_a_probe_past_the_gates_deadline_fails_closed(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gates = _gates()
    _items_gate(repo, "1.7.0")
    (repo / "backend" / "tests" / "stored_items.py").write_text(_SLOW_READER)  # the release's
    subprocess.run([*GIT, "-C", str(repo), "commit", "-qam", "slow"], check=True)
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    _items_gate(repo, "1.8.0")
    monkeypatch.setattr(gates, "GATE_SECONDS", 2)
    found = gates.problems(repo, "main", base, _local_python)
    assert any("did not finish within the gate's 2 s" in line for line in found), found


def _uv_before(steps: list[dict], gate: dict) -> None:
    """The probe runs a release's own backend with uv, set up uncached before the gate."""
    (uv,) = [s for s in steps if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")]
    assert steps.index(uv) < steps.index(gate)
    assert uv["with"]["enable-cache"] is False


# A reading release that only starts to tolerate unknown fields on a model the release
# before reads strictly (docs/architecture.md, Stored records, Two-step changes): the release
# before is asked to read what this one writes, never synthetic unknown fields it has no
# field to write.


def _model(extra: str, *fields: str) -> dict[str, object]:
    return {
        "description": "d",
        "roots": {"stored.models:LearnerState": "LearnerState"},
        "definitions": {
            "LearnerState": {
                "properties": {name: {"type": "integer"} for name in ("version", "totalXp", *fields)},
                "type": "object",
                "x-config": {"extra": extra},
            },
        },
    }


# What a reading release writes of the model: the fields it declares, nothing more. The
# synthetic unknown fields of the other "kept" records (no `written`) are never written.
_WRITTEN = {"expect": "kept", "records": [{"model": "stored.models:LearnerState", "what": "t", "stored": {"version": 3, "totalXp": 10, "openRound": {"check": {"fixItId": "x"}}}, "written": {"version": 3, "totalXp": 10}}]}


def _release_of_tolerance(repo: Path, old: dict[str, object], new: dict[str, object], written: dict[str, object] | None = None, entry: bool = True) -> tuple[ModuleType, str]:
    """The release before (strict models, `old`'s snapshot), then a change whose snapshot is
    `new`, acknowledged by an entry for exactly that difference, its records as `written`."""
    gates = _gates()
    base = _commit(repo, "1.7.0", models="forbid", probe_gate=True, snapshot=old)
    changes = [_entry(gates, old, new, changed=sorted(gates.schema_differences(old, new)))] if entry else []
    _commit(repo, "1.8.0", probe_gate=True, snapshot=new, changes=changes)
    (repo / "api" / "compatibility" / "records.json").write_text(json.dumps(written or _WRITTEN))
    subprocess.run([*GIT, "-C", str(repo), "commit", "-qam", "records", "--allow-empty"], check=True)
    return gates, base


def test_a_release_that_only_starts_tolerating_unknown_fields_passes(repo: Path) -> None:
    """Raw items and behaviour are the release before's: only the model's tolerance changes."""
    gates, base = _release_of_tolerance(repo, _model("forbid"), _model("allow"))
    assert gates.problems(repo, "main", base, _local_python) == []


def test_a_newly_tolerant_root_that_writes_a_new_field_is_still_held_back(repo: Path) -> None:
    written = {"expect": "kept", "records": [{**_WRITTEN["records"][0], "written": {"version": 3, "totalXp": 10, "streakFreezes": 1}}]}
    gates, base = _release_of_tolerance(repo, _model("forbid"), _model("allow", "streakFreezes"), written)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert f"the compatibility probe failed against {base}: records.json: record 0 (stored.models:LearnerState, t): refused" in found


def test_a_strict_root_gets_no_such_allowance_for_a_field_it_writes(repo: Path) -> None:
    """An acknowledged field added to a model that stays strict: its records are probed as
    stored, and the release before refuses them."""
    old, new = _model("forbid"), _model("forbid", "streakFreezes")
    gates, base = _release_of_tolerance(repo, old, new)
    assert gates.newly_tolerant_roots(old, new) == []
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "records.json: record 0 (stored.models:LearnerState, t): refused" in found


def test_a_removed_field_is_still_held_back_when_the_root_also_becomes_tolerant(repo: Path) -> None:
    old, tolerant = _model("forbid"), _model("allow")
    removed = json.loads(json.dumps(tolerant))
    del removed["definitions"]["LearnerState"]["properties"]["totalXp"]
    gates = _gates()
    base = _commit(repo, "1.7.0", models="forbid", probe_gate=True, snapshot=old)
    # An entry for the tolerance alone does not acknowledge this other difference.
    _commit(repo, "1.8.0", probe_gate=True, snapshot=removed, changes=[_entry(gates, old, tolerant, changed=["LearnerState"])])
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "/properties/totalXp: removed" in found
    assert "Nothing acknowledges it" in found


def test_the_unacknowledged_tolerance_change_is_held_back_too(repo: Path) -> None:
    gates, base = _release_of_tolerance(repo, _model("forbid"), _model("allow"), entry=False)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "x-config/extra" in found
    assert "Nothing acknowledges it" in found


def test_a_root_already_tolerant_is_probed_with_its_unknown_fields(repo: Path) -> None:
    """The allowance is for a root that becomes tolerant in this release only."""
    old, new = _model("allow"), _model("allow", "streakFreezes")
    gates = _gates()
    base = _commit(repo, "1.7.0", models="forbid", probe_gate=True, snapshot=old)
    _commit(repo, "1.8.0", probe_gate=True, snapshot=new, changes=[_entry(gates, old, new, changed=["LearnerState"])])
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "refused" in found  # the (stand-in) release before refuses the synthetic fields


def test_the_roots_a_change_makes_tolerant_include_those_through_a_nested_model() -> None:
    gates = _gates()

    def snapshot(parent: str, child: str, extra: str = "forbid") -> dict[str, object]:
        return {
            "roots": {"m:Parent": "Parent", "m:Other": "Other"},
            "definitions": {
                "Parent": {"properties": {"c": {"$ref": "#/$defs/Child"}}, "x-config": {"extra": parent}},
                "Child": {"properties": {}, "x-config": {"extra": child}},
                "Other": {"properties": {}, "x-config": {"extra": extra}},
            },
        }

    assert gates.newly_tolerant_roots(snapshot("allow", "forbid"), snapshot("allow", "allow")) == ["m:Parent"]
    assert gates.newly_tolerant_roots(snapshot("forbid", "forbid"), snapshot("allow", "allow", "allow")) == ["m:Other", "m:Parent"]
    assert gates.newly_tolerant_roots(snapshot("allow", "allow"), snapshot("allow", "allow")) == []
    assert gates.newly_tolerant_roots(snapshot("allow", "allow"), snapshot("forbid", "forbid")) == []
    assert gates.newly_tolerant_roots({}, snapshot("allow", "allow")) == []  # no release snapshot: strict, as before


def _with_child(**field: object) -> dict[str, object]:
    """Roots `Root` and `Child` (both strict before) in the shape of the snapshots: Root has a
    field `note` carrying `field` (a default, an enum, a const) and nothing that refers to Child."""
    return {
        "roots": {"m:Root": "Root", "m:Child": "Child"},
        "definitions": {
            "Root": {"properties": {"note": {"type": "string", **field}}, "x-config": {"extra": "forbid"}},
            "Child": {"properties": {}, "x-config": {"extra": "forbid"}},
        },
    }


@pytest.mark.parametrize(
    "field",
    [{"default": "#/$defs/Child"}, {"enum": ["#/$defs/Child"]}, {"const": "#/$defs/Child"}, {"examples": ["#/$defs/Child"]}, {"description": "#/$defs/Child"}],
    ids=["default", "enum", "const", "examples", "description"],
)
def test_a_pointer_like_string_in_a_schema_value_is_no_reference(field: dict[str, object]) -> None:
    """Only a real `$ref` ties a root to a nested model: a string that reads like one in
    a default, enum, const, example or description does not make the root tolerant."""
    gates = _gates()
    previous, candidate = _with_child(**field), _with_child(**field)
    candidate["definitions"]["Child"]["x-config"] = {"extra": "allow"}
    assert gates.newly_tolerant_roots(previous, candidate) == ["m:Child"]
    candidate["definitions"]["Root"]["properties"]["ref"] = {"$ref": "#/$defs/Child"}
    previous["definitions"]["Root"]["properties"]["ref"] = {"$ref": "#/$defs/Child"}
    assert gates.newly_tolerant_roots(previous, candidate) == ["m:Child", "m:Root"]


def test_a_root_is_known_by_its_module_too() -> None:
    """Two roots of one class name in different modules: only the one that changes is
    relaxed (the probe matches the qualified name)."""
    gates = _gates()

    def snapshot(extra: str) -> dict[str, object]:
        return {
            "roots": {"a:Thing": "ThingA", "b:Thing": "ThingB"},
            "definitions": {
                "ThingA": {"properties": {}, "x-config": {"extra": extra}},
                "ThingB": {"properties": {}, "x-config": {"extra": "forbid"}},
            },
        }

    assert gates.newly_tolerant_roots(snapshot("forbid"), snapshot("allow")) == ["a:Thing"]


def test_a_default_that_reads_like_a_reference_does_not_exempt_its_root_from_the_gate(repo: Path) -> None:
    """The reviewer's reproduction through the gate: only Child becomes tolerant, Root has
    a string default "#/$defs/Child" and stays strict, so its synthetic unknown fields are
    still asked of the release before, which refuses them."""
    old = _model("forbid")
    old["roots"]["stored.models:Child"] = "Child"
    old["definitions"]["Child"] = {"properties": {}, "x-config": {"extra": "forbid"}}
    old["definitions"]["LearnerState"]["properties"]["note"] = {"type": "string", "default": "#/$defs/Child"}
    new = json.loads(json.dumps(old))
    new["definitions"]["Child"]["x-config"] = {"extra": "allow"}
    gates, base = _release_of_tolerance(repo, old, new)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "no written evidence for newly tolerant root stored.models:Child" in found
    assert "stored.models:LearnerState, t): refused" in found  # Root is probed with its unknown fields


def test_a_newly_tolerant_root_without_written_evidence_is_held_back(repo: Path) -> None:
    """The release before is no longer asked for unknown fields, so the change must show
    what it writes: with no kept record carrying `written` the gate fails, not skips."""
    bare = {"expect": "kept", "records": [{k: v for k, v in _WRITTEN["records"][0].items() if k != "written"}]}
    gates, base = _release_of_tolerance(repo, _model("forbid"), _model("allow"), bare)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "no written evidence for newly tolerant root stored.models:LearnerState" in found


def test_a_stale_written_document_is_found_by_the_gate(repo: Path) -> None:
    """`written` must set every field the change's own models declare: a fixture generated
    before the last edit (here without totalXp) is found, though the release before reads it."""
    stale = {"expect": "kept", "records": [{**_WRITTEN["records"][0], "written": {"version": 3}}]}
    gates, base = _release_of_tolerance(repo, _model("forbid"), _model("allow"), stale)
    found = "\n".join(gates.problems(repo, "main", base, _local_python))
    assert "written is stale, it lacks what this release declares: /totalXp" in found
    assert f"the compatibility probe failed against {base}" not in found
