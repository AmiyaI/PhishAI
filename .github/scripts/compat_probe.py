"""The compatibility probe: does one release read another's stored records and write them
back whole?

Run by `release_gates.py` with the Python environment and source of the release under test
(a commit's own `backend/`, its locked dependencies installed), against stored records in
api/compatibility/. Each records file says what it expects of that release:

- `"expect": "known"`: records a release stores (progression-1.7.0.json: a learner's
  play as 1.7.0 stores it). The release must read each, know every field in it at every
  depth (none left over as a field it does not know), and write it back unchanged.
- `"expect": "kept"`: records with fields no release knows at every depth
  (future-records.json). The release must read each and write it back with every field
  unchanged and nothing added beside them.

Each record names its model (`module:Class`) and holds the JSON the DynamoDB adapter
stores. The release reads and writes it as its own adapter does: through
phishai.domain.persisted (read_json, storage_json) when it has one; a release from before
it with pydantic directly, writing in the storage context (STORAGE_CONTEXT below, the one
dump that carries unknown fields: phishai.domain.stored).

With `--items FILE` (api/compatibility/stored-items.json: every raw DynamoDB item a
release's journey stored), it also runs the release's own raw-items reader,
`tests.stored_items.read_back` from the release's backend tree (put on the path with
`--src`), which loads the items into moto and reads, views and rewrites them through that
release's adapter and services (backend/tests/stored_items.py). A release without that
reader cannot be shown to read what the change stores, and fails.

Usage: python -I compat_probe.py [--src DIR]... [--items FILE] RECORDS.json [RECORDS.json]...

Prints one line per failing record and exits 1 when any fails. Standard library only (the
models come from the release under test). This is the gate's second check: what the
change can store is detected by comparing stored-schema snapshots (release_gates.py); the
records here hold one value per field, never every shape a field accepts.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

_SHOWN = 5  # paths named per failing record
# phishai.domain.stored.STORAGE_CONTEXT, a stable name. A release from before it ignores
# the context, and its models (which forbid unknown fields) fail here as they should.
STORAGE_CONTEXT = {"phishai.storage": True}
EXPECTATIONS = ("known", "kept")
TWO_STEPS = (
    "What a change stores must be readable by the release a rollback returns to: a change"
    " an older release would mishandle ships in two releases, the first reading and"
    " correctly handling the new data without writing it, the second writing it"
    " (docs/architecture.md, Stored records, Two-step changes)."
)


def lost(stored: object, written: object, at: str = "") -> list[str]:
    """Paths in `stored` that `written` lacks or changed."""
    if isinstance(stored, dict):
        if not isinstance(written, dict):
            return [at or "/"]
        found: list[str] = []
        for key, value in stored.items():
            path = f"{at}/{key}"
            found += lost(value, written[key], path) if key in written else [path]
        return found
    if isinstance(stored, list):
        if not isinstance(written, list) or len(written) != len(stored):
            return [at or "/"]
        return [p for n, (s, w) in enumerate(zip(stored, written, strict=True)) for p in lost(s, w, f"{at}/{n}")]
    return [] if stored == written and type(stored) is type(written) else [at or "/"]


def added(stored: object, written: object, at: str = "") -> list[str]:
    """Paths in `written` that `stored` lacks."""
    if isinstance(stored, dict) and isinstance(written, dict):
        return [
            p
            for key, value in written.items()
            for p in ([f"{at}/{key}"] if key not in stored else added(stored[key], value, f"{at}/{key}"))
        ]
    if isinstance(stored, list) and isinstance(written, list):
        return [p for n, (s, w) in enumerate(zip(stored, written)) for p in added(s, w, f"{at}/{n}")]
    return []


def _nodes(value: object, document: object, at: str = "") -> Iterator[tuple[str, object, set[str]]]:
    """Each model object the release read, with its path and the names it declares."""
    fields = getattr(type(value), "model_fields", None)
    if isinstance(fields, dict) and isinstance(document, dict):
        declared = {getattr(f, "alias", None) or name for name, f in fields.items()}
        yield at or "/", value, declared
        for name, field in fields.items():
            key = getattr(field, "alias", None) or name
            if key in document and not getattr(field, "exclude", False):
                yield from _nodes(getattr(value, name), document[key], f"{at}/{key}")
    elif isinstance(value, dict) and isinstance(document, dict):
        for key, inner in value.items():
            text = str(getattr(key, "value", key))
            if text in document:
                yield from _nodes(inner, document[text], f"{at}/{text}")
    elif isinstance(value, list | tuple) and isinstance(document, list):
        for n, (inner, part) in enumerate(zip(value, document)):
            yield from _nodes(inner, part, f"{at}/{n}")


def unknown(parsed: object, stored: object) -> list[str]:
    """Paths of the fields the release read without knowing them."""
    return [f"{at.rstrip('/')}/{name}" for at, node, _ in _nodes(parsed, stored) for name in (getattr(node, "__pydantic_extra__", None) or {})]


def undeclared_additions(parsed: object, stored: object, written: object) -> list[str]:
    """Fields the release wrote that the record did not hold and the release does not
    declare there (a field it declares, added with its default, is its own)."""
    declared = {at: names for at, _, names in _nodes(parsed, written)}
    found: list[str] = []
    for path in added(stored, written):
        parent, _, name = path.rpartition("/")
        if name not in declared.get(parent or "/", set()):
            found.append(path)
    return found


def _first_line(error: BaseException) -> str:
    text = str(error).strip().splitlines()
    return f"{type(error).__name__}: {text[0]}" if text else type(error).__name__


type Boundary = tuple[Callable[[type, str], Any], Callable[[Any], str]]
_PLAIN: Boundary = (
    lambda cls, text: cls.model_validate_json(text),
    lambda model: model.model_dump_json(context=STORAGE_CONTEXT),
)


def _boundary(module: str) -> Boundary:
    """How the release reads and writes a stored model of its own: through its
    persisted boundary when it has one, as its adapter does."""
    if not module.startswith("phishai."):
        return _PLAIN
    try:
        persisted = importlib.import_module("phishai.domain.persisted")
    except ImportError:
        return _PLAIN
    return persisted.read_json, persisted.storage_json


def _paths(paths: list[str]) -> str:
    more = f" and {len(paths) - _SHOWN} more" if len(paths) > _SHOWN else ""
    return f"{', '.join(paths[:_SHOWN])}{more}"


def probe(records: dict[str, object], source: str = "") -> list[str]:
    found: list[str] = []
    entries = records.get("records")
    expect = records.get("expect")
    where = f"{source}: " if source else ""
    if not isinstance(entries, list) or not entries:
        return [f"{where}the records file holds no records"]
    if expect not in EXPECTATIONS:
        return [f"{where}the records file must say what it expects: \"expect\" is one of {', '.join(EXPECTATIONS)}"]
    for n, record in enumerate(entries):
        model = str(record["model"])
        name = f"{where}record {n} ({model}, {record.get('what', '')})"
        module, _, attribute = model.partition(":")
        try:
            cls = getattr(importlib.import_module(module), attribute)
        except (ImportError, AttributeError) as error:
            found.append(f"{name}: no such model ({_first_line(error)})")
            continue
        stored = record["stored"]
        read, write = _boundary(module)
        try:
            parsed = read(cls, json.dumps(stored))
            written = json.loads(write(parsed))
        except Exception as error:  # any refusal is the finding
            found.append(f"{name}: refused ({_first_line(error)})")
            continue
        if expect == "known" and (fields := unknown(parsed, stored)):
            found.append(f"{name}: does not know {_paths(fields)}")
            continue
        if missing := lost(stored, written):
            found.append(f"{name}: not written back whole: {_paths(missing)}")
            continue
        if extra := undeclared_additions(parsed, stored, written):
            found.append(f"{name}: written back with fields it was not given: {_paths(extra)}")
    return found


# The raw-items reader's module and entry point in a release's backend tree, a stable name.
ITEMS_READER = "tests.stored_items"


def items_probe(path: Path) -> list[str]:
    """What the release's own raw-items reader found in the stored items (empty: it reads,
    views and safely rewrites every one)."""
    fixture = json.loads(path.read_text())
    try:
        reader = importlib.import_module(ITEMS_READER)
    except ImportError as error:
        return [f"{path.name}: the release has no raw-items reader ({ITEMS_READER}: {_first_line(error)}), so it cannot be shown to read what the change stores"]
    read_back = getattr(reader, "read_back", None)
    if not callable(read_back):
        return [f"{path.name}: the release's {ITEMS_READER} has no read_back, so it cannot be shown to read what the change stores"]
    try:
        found = read_back(fixture)
    except Exception as error:  # the reader itself failing is the finding
        return [f"{path.name}: the release's raw-items reader failed: {_first_line(error)}"]
    return [f"{path.name}: {line}" for line in found]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--src", action="append", default=[], type=Path, help="put first on the import path")
    parser.add_argument("--items", type=Path, help="raw DynamoDB items for the release's raw-items reader")
    parser.add_argument("records", type=Path, nargs="+")
    args = parser.parse_args(argv)
    for src in reversed(args.src):
        sys.path.insert(0, str(src))
    named = len(args.records) > 1
    found: list[str] = []
    knew = True
    for path in args.records:
        records = json.loads(path.read_text())
        problems = probe(records, path.name if named else "")
        found += problems
        knew = knew and not (problems and records.get("expect") == "known")
    if args.items is not None:
        problems = items_probe(args.items)
        found += problems
        knew = knew and not problems
    for problem in found:
        sys.stdout.write(f"{problem}\n")
    if not knew:
        sys.stdout.write(f"{TWO_STEPS}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
