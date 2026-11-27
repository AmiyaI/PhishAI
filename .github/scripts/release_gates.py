"""Release gates: a contract version that may reach a branch only once a precondition is met.

A rollback hands the records a release stored to the release before it, so a change may
reach `main` (production) only when what it can store is what the release it would roll
back to can read and write back (docs/architecture.md, Stored records). A gate in
api/release-gates.json names the branch, the first contract version it holds back
(`fromContract`) and what must be true (`requires`); CI runs this on every pull request and
push (its `ci-ok` gate needs it) and the deploy workflow runs it before it deploys anything
(infra/README.md, Release gates).

A gate with a probe (`probe`: a records file, or a directory of them, api/compatibility/)
is checked against the release a rollback returns to: the branch's commit before the
change (`--base` for a pull request; its first parent when `--base` is the change itself,
as in the deploy run), and also `metBy` when the owner records one (the release prod
serves, when that is not the branch's previous commit: after a rollback, or a deploy that
did not finish). Three checks, each against each of those releases:

- The stored schema (`schema`, api/compatibility/stored-schema.json, generated from the
  models by backend/tests/stored_schema.py). The change's snapshot is compared with that
  release's, as committed there. Identical, it passes. Different, it fails, with the
  difference shown model by model, unless the gate's `schemaChanges` holds an entry for
  exactly that pair of fingerprints, naming exactly the definitions that changed, with
  the reviewed statement of why a rollback across it is safe and who decided. The
  snapshot is the reviewable record of intent: it detects a change to what the models
  declare (docs/architecture.md, Stored records, What the gate guarantees); whether a
  rollback across one is safe is a judgement about meaning, the owner's.
- The round trip (.github/scripts/compat_probe.py): that release's own backend, with its
  locked dependencies, reads every records file of the change and writes each record back
  whole. The dependencies are installed as the Lambda package's are
  (backend/scripts/build_lambda.sh): exported from the release's own uv.lock, hash
  checked, binary wheels only, into a fresh environment, with the release's `probe`
  dependency group (moto) beside them; the release's own source is put on the path,
  never built.
- The raw-items probe (`items`, api/compatibility/stored-items.json: every DynamoDB item
  the change's journey stores, as stored): that release's own raw-items reader
  (backend/tests/stored_items.py, from its tree) loads them into moto, reads every item
  through its adapter and services, computes the journey's views and rewrites each kind
  of document, which must leave the items unchanged but for what each rewrite changes.
  The behavioural backstop: it catches what the change writes that the release cannot
  read, whatever the schema shows.

When no release of the backend has reached the branch yet there is nothing to roll back
to: there is no schema to compare, and the change's own backend must pass the round trip,
so that it is a release a later one can roll back to. What this cannot see is which
release is deployed and serving: the operator confirms that (infra/README.md, Release
gates).

A gate without a probe, or one that names an exact compatibility version
(`compatibilityContract`), is met only by a recorded `metBy` below `fromContract` that is
on the branch, carries that version and passes the probe, as before.

Usage (from the repository root, with the history fetched):

    python3 .github/scripts/release_gates.py --branch main --base <commit of main>

Standard library only, so it runs on a bare runner.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GATES = Path("api/release-gates.json")
CONTRACT = Path("api/openapi.yaml")
PROBE = Path(".github/scripts/compat_probe.py")
# The whole gate, every release's set-up and probe together: the Release gates jobs of
# ci.yml and deploy.yml allow 15 minutes, this plus checkout and uv (a test checks), so the
# gate fails closed with its own message, never by the job being cancelled. Measured with an
# empty uv cache (about 100 MB of wheels per release): 7 to 10 s per release probed on a
# laptop; a runner also fetches the Python the release requires. Two releases at most.
GATE_SECONDS = 12 * 60
JOB_MINUTES = 15
_DEADLINE: list[float] = []  # when the gate's time runs out (time.monotonic), set by problems
_VERSION = re.compile(r"^info:\n(?:  .*\n)*?  version: ['\"]?(\d+)\.(\d+)\.(\d+)['\"]?$", re.MULTILINE)
_COMMIT = re.compile(r"^[0-9a-f]{40}$")

type Version = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Gate:
    id: str
    branch: str
    from_contract: Version
    requires: str
    met_by: dict[str, str] | None
    compatibility_contract: Version | None = None  # the exact version that meets it
    probe: Path | None = None  # stored records (a file, or a directory of them) kept whole
    schema: Path | None = None  # the stored-schema snapshot, compared with the release's
    schema_changes: tuple[dict[str, Any], ...] = ()  # the acknowledged differences
    items: Path | None = None  # raw stored items, for the release's raw-items reader


def parse_version(text: str) -> Version:
    major, minor, patch = (int(p) for p in text.split("."))
    return major, minor, patch


def contract_version(openapi: str) -> Version:
    """The `info.version` of an OpenAPI document, read without a YAML parser."""
    found = _VERSION.search(openapi)
    if found is None:
        raise ValueError("api/openapi.yaml has no info.version")
    return int(found[1]), int(found[2]), int(found[3])


def load_gates(text: str) -> list[Gate]:
    return [
        Gate(
            id=g["id"],
            branch=g["branch"],
            from_contract=parse_version(g["fromContract"]),
            requires=g["requires"],
            met_by=g.get("metBy"),
            compatibility_contract=parse_version(g["compatibilityContract"]) if "compatibilityContract" in g else None,
            probe=Path(g["probe"]) if "probe" in g else None,
            schema=Path(g["schema"]) if "schema" in g else None,
            schema_changes=tuple(g.get("schemaChanges", ())),
            items=Path(g["items"]) if "items" in g else None,
        )
        for g in json.loads(text)["gates"]
    ]


def records_files(repo: Path, probe: Path, schema: Path | None = None, items: Path | None = None) -> list[Path]:
    """The records files a probe names: the file, or every JSON file in the directory but
    the stored-schema snapshot and the stored items."""
    path = repo / probe
    found = sorted(path.glob("*.json")) if path.is_dir() else [path]
    other = {(repo / p).resolve() for p in (schema, items) if p is not None}
    return [f for f in found if f.resolve() not in other]


# The stored schema

type Snapshot = Mapping[str, Any]
SCHEMA_RULE = (
    "A change to stored data whose meaning the release a rollback returns to would"
    " mishandle ships in two releases: a reading release, which reads and correctly handles"
    " the new data but writes none, then a writing release, after the reading one is on"
    " main and serving. An acknowledgement lets four changes through in one release: an"
    " optional field added to a tolerant model (the release before must keep it whole, and"
    " the statement says why ignoring it is correct); a strict model made tolerant (the"
    " release before is asked for what this one writes of it, not for unknown fields); a new root model that is an"
    " independent item type (independentRoots: its items in a key space the release before"
    " never reads); and a limit widened for reading only (readsOnly: this release writes"
    " nothing beyond the old bound, and its tests check its writers). Anything else (a new"
    " field on a strict model such as Scenario or LearnerProfile, a required field, a new"
    " enum value or union alternative written, a removed field) still fails in one release"
    " wherever the release before cannot read what this one writes: two releases"
    " (docs/architecture.md, Stored records, Two-step changes)."
)
_FINGERPRINT = re.compile(r"^[0-9a-f]{16}$")
_SHOWN_CHARS = 160  # of a value in a difference


def fingerprint(snapshot: Snapshot) -> str:
    """The fingerprint of a snapshot: everything in it but its description."""
    body = {k: v for k, v in snapshot.items() if k != "description"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _shown(value: object) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return text if len(text) <= _SHOWN_CHARS else text[: _SHOWN_CHARS - 3] + "..."


def _scalars(value: object) -> bool:
    return isinstance(value, list) and all(not isinstance(v, dict | list) for v in value)


def _changes(old: object, new: object, at: str = "") -> Iterator[str]:
    """The differences between two JSON values, one line each, by JSON pointer."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            path = f"{at}/{key}"
            if key not in new:
                yield f"{path}: removed (was {_shown(old[key])})"
            elif key not in old:
                yield f"{path}: added {_shown(new[key])}"
            else:
                yield from _changes(old[key], new[key], path)
    elif old != new:
        if _scalars(old) and _scalars(new):
            added = [v for v in new if v not in old]  # type: ignore[union-attr]
            gone = [v for v in old if v not in new]  # type: ignore[union-attr]
            if added or gone:
                yield f"{at or '/'}: " + ", ".join(
                    [*(f"+ {_shown(v)}" for v in added), *(f"- {_shown(v)}" for v in gone)]
                )
                return
        yield f"{at or '/'}: {_shown(old)} -> {_shown(new)}"


def schema_differences(old: Snapshot, new: Snapshot) -> dict[str, list[str]]:
    """What changed from one snapshot to the other: per definition (and `roots`), the
    differences, one line each."""
    found: dict[str, list[str]] = {}
    if lines := list(_changes(old.get("roots", {}), new.get("roots", {}))):
        found["roots"] = lines
    # Validation-mode definitions by name; any other section (serialization) by
    # "section:name".
    sections = sorted((old.keys() | new.keys()) - {"description", "roots"})
    for section in sections:
        before, after = old.get(section, {}), new.get(section, {})
        prefix = "" if section == "definitions" else f"{section}:"
        for name in sorted(before.keys() | after.keys()):
            if name not in after:
                found[prefix + name] = ["removed"]
            elif name not in before:
                found[prefix + name] = [f"added: {_shown(after[name])}"]
            elif lines := list(_changes(before[name], after[name])):
                found[prefix + name] = lines
    return found


# Words that stand for a statement not yet written. The gate binds an acknowledgement to
# one change; it cannot judge the statement or authenticate who wrote it: the owner's review
# of api/release-gates.json in the pull request is the control (CONTRIBUTING.md).
_PLACEHOLDERS = frozenset({"todo", "tbd", "tba", "fixme", "xxx", "n/a", "na", "none", "null", "pending", "unknown", "-", "?", "..."})
_STATEMENT_CHARS = 40  # the shortest rollbackSafe statement that can say why
_STATEMENT_WORDS = 6


def _missing(value: object) -> bool:
    return not isinstance(value, str) or not value.strip() or value.strip().startswith("<")


def _placeholder(value: str) -> bool:
    """A statement that is, or starts with, a placeholder word (TODO, TBD, n/a, ...)."""
    words = value.strip().lower().split()
    first = words[0].strip(".,:;!()[]") if words else ""
    return first in _PLACEHOLDERS or value.strip().lower().strip(".,:;!") in _PLACEHOLDERS


def acknowledgement_problems(entry: Mapping[str, Any], changed: Sequence[str]) -> list[str]:
    """What is wrong with an entry acknowledging a schema change whose differences are in
    `changed` (empty when it acknowledges it)."""
    found: list[str] = []
    if sorted(entry.get("changed", [])) != sorted(changed):
        found.append(
            f"it names {', '.join(sorted(entry.get('changed', []))) or 'nothing'} as changed,"
            f" and the difference changes {', '.join(sorted(changed))}"
        )
    statement = entry.get("rollbackSafe")
    if _missing(statement):
        found.append("its rollbackSafe statement is missing")
    elif _placeholder(str(statement)):
        found.append("its rollbackSafe statement is a placeholder")
    elif len(str(statement).strip()) < _STATEMENT_CHARS or len(str(statement).split()) < _STATEMENT_WORDS:
        found.append(
            f"its rollbackSafe statement is shorter than {_STATEMENT_CHARS} characters and"
            f" {_STATEMENT_WORDS} words: say why a rollback across the change is safe"
        )
    decided = entry.get("decidedBy")
    if _missing(decided) or _placeholder(str(decided)):
        found.append("it does not say who decided (decidedBy: the owner)")
    return found


# The numeric and length limits of a snapshot, by key: "<definition>/<field>[/item|/value]
# <keyword>", as the stored-items journey names them (backend/tests/stored_items_journey.py).
_BOUNDS = ("maxLength", "minLength", "maxItems", "minItems", "maximum", "minimum", "exclusiveMaximum", "exclusiveMinimum")
_UPPER = frozenset({"maxLength", "maxItems", "maximum", "exclusiveMaximum"})


def _bounds(schema: object, position: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], str, Any]]:
    if not isinstance(schema, Mapping):
        return
    for keyword in _BOUNDS:
        if keyword in schema:
            yield position, keyword, schema[keyword]
    for alternative in schema.get("anyOf", ()):
        yield from _bounds(alternative, position)
    yield from _bounds(schema.get("items"), (*position, "item"))
    yield from _bounds(schema.get("additionalProperties"), (*position, "value"))


def limits_of(snapshot: Snapshot) -> dict[str, Any]:
    """Every numeric and length limit of a snapshot's definitions, by key."""
    found: dict[str, Any] = {}
    for name, definition in snapshot.get("definitions", {}).items():
        for field, schema in definition.get("properties", {}).items():
            for position, keyword, bound in _bounds(schema, ()):
                found[f"{name}/{field}{''.join(f'/{p}' for p in position)} {keyword}"] = bound
    return found


def widened_limits(previous: Snapshot, candidate: Snapshot) -> dict[str, Any]:
    """The limits the candidate accepts more widely than the previous release, each with
    the previous release's bound."""
    old, new = limits_of(previous), limits_of(candidate)
    return {
        key: bound
        for key, bound in sorted(old.items())
        if key in new and (new[key] > bound if key.rpartition(" ")[2] in _UPPER else new[key] < bound)
    }


def additive_fields(previous: Snapshot, candidate: Snapshot, name: str) -> list[str] | None:
    """The fields a change to one definition adds, when that is all it does and the model
    is tolerant in both releases (extra fields allowed) and every added field optional; None
    when the change to it is anything else. In serialization mode a defaulted field is
    listed as required: that is part of adding it."""
    before = previous.get("definitions", {}).get(name)
    after = candidate.get("definitions", {}).get(name)
    if not isinstance(before, Mapping) or not isinstance(after, Mapping):
        return None
    if before.get("x-config", {}).get("extra") != "allow" or after.get("x-config", {}).get("extra") != "allow":
        return None
    added = sorted(set(after.get("properties", {})) - set(before.get("properties", {})))
    if not added or set(after.get("required", ())) & set(added):
        return None

    def without(schema: Mapping[str, Any], *, required: bool) -> dict[str, Any]:
        kept = {**schema, "properties": {k: v for k, v in schema.get("properties", {}).items() if k not in added}}
        if required and "required" in kept:
            kept["required"] = [r for r in kept["required"] if r not in added]
        return kept

    if without(after, required=False) != dict(before):
        return None
    written_before = previous.get("serialization", {}).get(name)
    written_after = candidate.get("serialization", {}).get(name)
    if (written_before is None) != (written_after is None):
        return None
    if written_after is not None:
        trimmed = without(written_after, required=True)
        if "required" not in written_before and not trimmed.get("required"):
            trimmed.pop("required", None)
        if trimmed != dict(written_before):
            return None
    return added


def _extra(snapshot: Snapshot, name: str) -> str | None:
    definition = snapshot.get("definitions", {}).get(name)
    return definition.get("x-config", {}).get("extra") if isinstance(definition, Mapping) else None


# Keys whose values are data, never schema: a pointer-like string in them is no reference.
_DATA = frozenset({"default", "const", "enum", "examples", "example", "description", "title"})
# Keys whose values map a name to a schema: the names are data, the values schemas.
_SCHEMA_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"})


def _refs(schema: object) -> Iterator[str]:
    """The definitions a schema refers to: its real `$ref` entries, found structurally in
    schema positions, never a string in a default, enum, const, example or description."""
    if isinstance(schema, list):
        for part in schema:
            yield from _refs(part)
    elif isinstance(schema, dict):
        for key, value in schema.items():
            if key == "$ref" and isinstance(value, str):
                yield value.removeprefix("#/$defs/")
            elif key in _SCHEMA_MAPS and isinstance(value, dict):
                for part in value.values():
                    yield from _refs(part)
            elif key not in _DATA:
                yield from _refs(value)


def _reachable(snapshot: Snapshot, name: str) -> set[str]:
    """`name` and every definition its fields refer to, at any depth."""
    seen: set[str] = set()
    todo = [name]
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            todo += _refs(snapshot.get("definitions", {}).get(current, {}))
    return seen


def newly_tolerant_roots(previous: Snapshot, candidate: Snapshot) -> list[str]:
    """The stored roots the release before reads strictly that this change makes tolerant
    (the root or a model nested in it, a definition both snapshots hold, goes from
    refusing unknown fields to allowing them), by their qualified name (`module:Class`). A reading release does this
    and writes nothing new: the release before is asked to read what this one writes, never
    unknown fields this one has no field to write (compat_probe.py, `newlyTolerant`)."""
    newly = {
        name
        for name in candidate.get("definitions", {})
        if _extra(candidate, name) == "allow" and _extra(previous, name) not in (None, "allow")
    }
    return sorted(
        {
            root
            for root, name in candidate.get("roots", {}).items()
            if root in previous.get("roots", {}) and newly & _reachable(candidate, name)
        }
    )


def allowances(previous: Snapshot, candidate: Snapshot, entry: Mapping[str, Any]) -> dict[str, Any]:
    """What an acknowledgement lets the round trip and the raw-items probe accept, for the
    probe (compat_probe.py --allow): the optional fields added to tolerant models among the
    definitions it names (checked as kept whole, not as known), the independent roots it
    declares (not instantiated; their key space checked apart from the release's), and the
    differences in meaning it lists, and the roots this change makes tolerant (probed with
    what this release writes of them, not with synthetic unknown fields)."""
    preserved = [
        [name, field]
        for name in entry.get("changed", ())
        if ":" not in name and name != "roots"
        for field in additive_fields(previous, candidate, name) or ()
    ]
    return {
        "preserved": preserved,
        "independentRoots": sorted(entry.get("independentRoots") or ()),
        "newlyTolerant": newly_tolerant_roots(previous, candidate),
        "probeDifferences": sorted(entry.get("probeDifferences") or ()),
    }


def _declaration_problems(entry: Mapping[str, Any], previous: Snapshot, candidate: Snapshot) -> list[str]:
    """What is wrong with what an entry declares beyond its statement: readsOnly limits,
    independentRoots, probeDifferences."""
    found: list[str] = []
    reads_only = entry.get("readsOnly") or {}
    widened = widened_limits(previous, candidate)
    if not isinstance(reads_only, Mapping):
        found.append('readsOnly must map each limit to the bound the release before accepts ({"PoolItem/tier maximum": 3})')
        reads_only = {}
    for key, bound in sorted(reads_only.items()):
        definition = key.partition("/")[0]
        if key not in widened:
            found.append(f"readsOnly names {key}, which is not a limit this change widens from the release's")
        elif bound != widened[key]:
            found.append(f"readsOnly gives {key} as {bound}, and the release's bound is {widened[key]}")
        elif definition not in entry.get("changed", ()):
            found.append(f"readsOnly names {key}, whose definition {definition} it does not name as changed")
    old_roots = set(previous.get("roots", {}).values())
    new_roots = set(candidate.get("roots", {}).values())
    for root in entry.get("independentRoots") or ():
        if root not in new_roots - old_roots:
            found.append(f"independentRoots names {root}, which is not a root this change adds")
    differences = entry.get("probeDifferences") or []
    if not isinstance(differences, list) or not all(isinstance(d, str) and d.startswith("/") for d in differences):
        found.append('probeDifferences must list paths, as the probe names them ("/reads/...")')
    return found


def acknowledgement_for(
    previous: Snapshot, candidate: Snapshot, acknowledged: Sequence[Mapping[str, Any]]
) -> tuple[Mapping[str, Any] | None, list[str]]:
    """The entry acknowledging the difference between two snapshots (their pair of
    fingerprints, which are one when they are identical), once it holds; or what is wrong
    with the entries for that pair."""
    old, new = fingerprint(previous), fingerprint(candidate)
    changed = sorted(schema_differences(previous, candidate))
    wrong: list[str] = []
    for entry in (a for a in acknowledged if a.get("from") == old and a.get("to") == new):
        found = acknowledgement_problems(entry, changed) + _declaration_problems(entry, previous, candidate)
        if not found:
            return entry, []
        wrong += found
    return None, wrong


def compare_schemas(
    previous: Snapshot, candidate: Snapshot, acknowledged: Sequence[Mapping[str, Any]], release: str
) -> list[str]:
    """Empty when the snapshots are identical (and any entry for that pair holds), or
    their difference is acknowledged; otherwise the one problem, with the difference, the
    rule and the entry to add."""
    old, new = fingerprint(previous), fingerprint(candidate)
    entry, wrong = acknowledgement_for(previous, candidate, acknowledged)
    if old == new:
        if wrong:
            return [f"the stored schema is {release}'s, and the entry for that pair is not enough: {'; '.join(wrong)}."]
        return []
    if entry is not None:
        return []
    differences = schema_differences(previous, candidate)
    changed = sorted(differences)
    widened = widened_limits(previous, candidate)
    shown = "\n".join(f"  {name}:\n" + "\n".join(f"    {line}" for line in lines) for name, lines in differences.items())
    template = {
        "from": old,
        "to": new,
        "changed": changed,
        "rollbackSafe": "<why a rollback from this change to the release before it is safe>",
        "decidedBy": "<who decided: the owner>",
    }
    why = (
        f" The entry for this pair is not enough: {'; '.join(wrong)}."
        if wrong
        else " Nothing acknowledges it."
    )
    reading = (
        "\nIt widens limits. If this release reads them but writes nothing beyond the old"
        " bounds (a reading release), add to the entry, and its tests check the writers"
        f" (backend/tests/stored_items_journey.py, WRITER_CAPS): \"readsOnly\": {json.dumps(widened)}"
        if widened
        else ""
    )
    return [
        f"the stored schema differs from {release}'s ({old} -> {new}), in {', '.join(changed)}."
        f"{why}\n{shown}\n{SCHEMA_RULE}\nOnce the owner has judged a rollback across it safe,"
        f" add this to the gate's schemaChanges in {GATES}, the statement filled in:\n"
        + json.dumps(template, indent=2)
        + reading
    ]


def _snapshot_at(repo: Path, commit: str, schema: Path) -> Snapshot:
    """A release's committed snapshot; empty for a release from before snapshots."""
    shown = _git(repo, "show", f"{commit}:{schema.as_posix()}")
    return json.loads(shown.stdout) if shown.returncode == 0 else {}


def schema_problems(repo: Path, gate: Gate, commit: str) -> tuple[list[str], dict[str, Any] | None]:
    """The stored schema of the change (the working tree) against the release's, and what
    the acknowledgement of their difference lets the probe accept (None: nothing)."""
    assert gate.schema is not None
    path = repo / gate.schema
    if not path.is_file():
        return [f"the change has no {gate.schema}: generate it (backend/tests/stored_schema.py)."], None
    candidate = json.loads(path.read_text())
    previous = _snapshot_at(repo, commit, gate.schema)
    found = compare_schemas(previous, candidate, gate.schema_changes, commit)
    entry, _ = acknowledgement_for(previous, candidate, gate.schema_changes)
    return found, None if entry is None else allowances(previous, candidate, entry)


# The Python environment of a release's own backend (its locked runtime dependencies), as
# the command that runs a script in it.
type PythonIn = Callable[[Path], list[str]]


def _seconds_left() -> float:
    """What is left of the gate's time, for the next step (never nothing: a step started
    with no time left times out at once, and the gate fails closed)."""
    if not _DEADLINE:
        return float(GATE_SECONDS)
    return max(_DEADLINE[0] - time.monotonic(), 0.001)


class ProbeSetupError(Exception):
    """The release's environment could not be set up: the gate fails closed."""


def _setup(command: list[str], cwd: Path) -> None:
    ran = subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd, timeout=_seconds_left())
    if ran.returncode != 0:
        last = (ran.stderr.strip().splitlines() or [""])[-1]
        raise ProbeSetupError(f"{' '.join(command[:3])} failed (exit {ran.returncode}): {last}")


def release_python(backend: Path) -> list[str]:
    """A fresh environment holding the release's locked runtime dependencies and its
    `probe` group (moto, for the raw-items reader; no dev group, not the project itself:
    the probe imports it from source), installed as the Lambda
    package's are: exported from its uv.lock, hash checked, binary wheels only, no
    dependency resolution. The Python is the one its pyproject.toml requires."""
    work = backend.parent
    requirements = work / "probe-requirements.txt"
    environment = work / "probe-environment"
    requires = tomllib.loads((backend / "pyproject.toml").read_text())["project"]["requires-python"]
    _setup(
        [
            "uv", "export", "--frozen", "--no-dev", "--group", "probe", "--no-emit-project", "--format", "requirements.txt",
            "--project", str(backend), "--output-file", str(requirements), "--quiet",
        ],
        work,
    )
    _setup(["uv", "venv", "--quiet", "--no-project", "--python", requires, str(environment)], work)
    python = environment / "bin" / "python"
    _setup(
        [
            "uv", "pip", "install", "--quiet", "--python", str(python), "--require-hashes",
            "--no-deps", "--only-binary", ":all:", "--requirement", str(requirements),
        ],
        work,
    )
    return [str(python), "-I"]


def run_probe(
    repo: Path,
    commit: str,
    records: Sequence[Path],
    python_in: PythonIn = release_python,
    items: Path | None = None,
    allow: Mapping[str, Any] | None = None,
) -> list[str]:
    """What the compatibility probe found running the commit's own backend against the
    records files (empty when every record is read and written back whole) and, with
    `items`, the commit's own raw-items reader against the change's stored items; `allow`,
    what the acknowledgement of the change lets it accept (allowances)."""
    archive = _git_bytes(repo, "archive", "--format=tar", commit, "backend")
    if archive is None:
        return [f"{commit} has no backend/ to probe."]
    if not records:
        return ["the probe names no records files."]
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(tmp, filter="data")
        backend = Path(tmp) / "backend"
        files = [str((repo / r).resolve()) for r in records]
        try:
            command = [*python_in(backend), str((repo / PROBE).resolve()), "--src", str(backend / "src"), "--src", str(backend)]
            if items is not None:
                command += ["--items", str((repo / items).resolve())]
            if allow:
                allowed = Path(tmp) / "allow.json"
                allowed.write_text(json.dumps(allow))
                command += ["--allow", str(allowed)]
            command += files
            ran = subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp, timeout=_seconds_left())
        except FileNotFoundError as error:
            return [f"the compatibility probe needs {error.filename or 'uv'}, which is not installed."]
        except subprocess.TimeoutExpired:
            return [f"the compatibility probe did not finish within the gate's {GATE_SECONDS} s."]
        except ProbeSetupError as error:
            return [f"the compatibility probe could not set up {commit}'s backend: {error}"]
    if ran.returncode == 0:
        return []
    lines = ran.stdout.strip().splitlines() or [f"exit {ran.returncode}: " + (ran.stderr.strip().splitlines() or [""])[-1]]
    return [f"the compatibility probe failed against {commit}: {line}" for line in lines]


def _git_bytes(repo: Path, *args: str) -> bytes | None:
    ran = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    return ran.stdout if ran.returncode == 0 else None


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def _commit(repo: Path, revision: str) -> str | None:
    ran = _git(repo, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
    return ran.stdout.strip() if ran.returncode == 0 else None


def previous_release(repo: Path, base: str) -> str | None:
    """The branch's commit before the change under test (HEAD): `base` itself for a pull
    request, whose base is the branch; its first parent when `base` is the change, as in
    the deploy run of a push; None when the branch had no commit before it."""
    head, at = _commit(repo, "HEAD"), _commit(repo, base)
    if at is None or at != head:
        return at
    return _commit(repo, f"{at}^1")


def _has_backend(repo: Path, commit: str | None) -> bool:
    return commit is not None and _git(repo, "cat-file", "-e", f"{commit}:backend").returncode == 0


def _show(v: Version) -> str:
    return ".".join(str(p) for p in v)


def _recorded(repo: Path, gate: Gate, base: str, held: str) -> tuple[str | None, list[str]]:
    """The recorded `metBy` commit, once it is verified as far as history can verify it,
    or what is wrong with the record."""
    met = gate.met_by or {}
    commit, recorded = met.get("commit", ""), met.get("contract", "")
    if not _COMMIT.match(commit):
        return None, [f"release gate {gate.id}: metBy.commit must be a full commit id."]
    if _git(repo, "merge-base", "--is-ancestor", commit, base).returncode != 0:
        return None, [
            f"release gate {gate.id}: {held} The recorded commit {commit} is not on"
            f" {gate.branch} (not an ancestor of {base}), so the release that meets it is not"
            " live there yet."
        ]
    shown = _git(repo, "show", f"{commit}:{CONTRACT}")
    if shown.returncode != 0:
        return None, [f"release gate {gate.id}: {commit} has no {CONTRACT}."]
    at_commit = contract_version(shown.stdout)
    exact = gate.compatibility_contract
    # A probe gate's record is the release prod serves, at any version: the probe is the
    # evidence. Any other record is a release below the gate's first version.
    below = (gate.probe is not None and exact is None) or at_commit < gate.from_contract
    if not below or _show(at_commit) != recorded:
        return None, [
            f"release gate {gate.id}: the recorded commit {commit} carries contract"
            f" {_show(at_commit)}, not the recorded {recorded or '(none)'}"
            + ("." if gate.probe is not None and exact is None else f" below {_show(gate.from_contract)}.")
        ]
    if exact is not None and at_commit != exact:
        return None, [
            f"release gate {gate.id}: the recorded commit {commit} carries contract"
            f" {_show(at_commit)}, not the compatibility release {_show(exact)} the gate"
            " waits for."
        ]
    return commit, []


def _probe_gate(repo: Path, gate: Gate, base: str, held: str, python_in: PythonIn) -> list[str]:
    """A probe gate: the releases a rollback can return to keep every record whole."""
    assert gate.probe is not None
    files = records_files(repo, gate.probe, gate.schema, gate.items)
    if gate.items is not None and not (repo / gate.items).is_file():
        return [
            f"release gate {gate.id}: {held} The change has no {gate.items}: generate it"
            " (backend/tests/stored_items_journey.py)."
        ]
    previous = previous_release(repo, base)
    targets: list[str] = []
    found: list[str] = []
    if gate.met_by is not None:
        commit, found = _recorded(repo, gate, base, held)
        if commit is None:
            return found
        targets.append(commit)
    if _has_backend(repo, previous):
        assert previous is not None
        targets.insert(0, previous)
    elif not targets:
        # No release of the backend is on the branch: there is nothing to roll back to, and
        # this change is what the next one rolls back to, so it must keep the records itself.
        found += [f"release gate {gate.id}: {held} {p}" for p in run_probe(repo, "HEAD", files, python_in, items=gate.items)]
        return found
    tolerated: set[str] = set()
    for commit in dict.fromkeys(targets):
        allow = None
        if gate.schema is not None:
            schema, allow = schema_problems(repo, gate, commit)
            found += [f"release gate {gate.id}: {held} {p}" for p in schema]
        found += [
            f"release gate {gate.id}: {held} {p}"
            for p in run_probe(repo, commit, files, python_in, items=gate.items, allow=allow)
        ]
        tolerated |= set((allow or {}).get("newlyTolerant", ()))
    if tolerated:
        # What the release before is asked to read of a root this change makes tolerant is
        # the change's own `written` evidence, so the change's own backend must show it is
        # present and current: it reads it, writes it back whole and finds it sets every
        # field the models declare (a fixture generated before the last edit is stale).
        found += [
            f"release gate {gate.id}: {held} {p}"
            for p in run_probe(repo, "HEAD", files, python_in, allow={"currentWritten": sorted(tolerated)})
        ]
    return found


def problems(repo: Path, branch: str, base: str, python_in: PythonIn = release_python) -> list[str]:
    """What stops the working tree's contract from reaching `branch`, whose commit is
    `base`; empty when nothing does. `python_in` is how the probe runs a release's own
    backend."""
    version = contract_version((repo / CONTRACT).read_text())
    _DEADLINE[:] = [time.monotonic() + GATE_SECONDS]
    found: list[str] = []
    for gate in load_gates((repo / GATES).read_text()):
        if gate.branch != branch or version < gate.from_contract:
            continue
        held = (
            f"{CONTRACT} is {_show(version)}, and contract {_show(gate.from_contract)} or later"
            f" may reach {branch} only after this is true: {gate.requires}"
        )
        if gate.probe is not None and gate.compatibility_contract is None:
            found += _probe_gate(repo, gate, base, held, python_in)
            continue
        if gate.met_by is None:
            found.append(
                f"release gate {gate.id}: {held} Once that release is on {branch}, record it in"
                f" {GATES} as metBy (its contract version and its commit on {branch});"
                " infra/README.md, Release gates."
            )
            continue
        commit, wrong = _recorded(repo, gate, base, held)
        found += wrong
        if commit is not None and gate.probe is not None:
            found += [
                f"release gate {gate.id}: {p}"
                for p in run_probe(repo, commit, records_files(repo, gate.probe, gate.schema, gate.items), python_in)
            ]
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--branch", required=True, help="the branch the change is headed to")
    parser.add_argument("--base", required=True, help="that branch's commit")
    parser.add_argument("--repo", type=Path, default=Path())
    args = parser.parse_args(argv)
    found = problems(args.repo, args.branch, args.base)
    for problem in found:
        sys.stdout.write(f"::error::{problem}\n")
    if not found:
        sys.stdout.write(f"No release gate holds back {args.branch}.\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
