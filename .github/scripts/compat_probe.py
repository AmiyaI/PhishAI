"""The compatibility probe: do one release's stored models read another's records and write
them back whole?

Run by `release_gates.py` with the Python environment and source of the release under test
(a commit's own `backend/`, its locked dependencies installed), against stored records
written by later releases (api/compatibility/: records as a release stores them, and
future-records.json, every stored model with fields no release knows at every depth). Each
record names its model (`module:Class`) and holds the JSON the DynamoDB adapter stores. A
record passes when the model reads it (`model_validate_json`) and writes it back as the
adapter writes it (`model_dump_json` in the storage context, STORAGE_CONTEXT below, the one
dump that carries the fields a release does not know: phishai.domain.stored) with every
field it holds, at every depth, unchanged. One that is refused, or written back without a
field or with a field changed, fails: rolling back to that release would refuse the
learner, or drop what the later release recorded.

Usage: python -I compat_probe.py [--src DIR]... RECORDS.json [RECORDS.json]...

Prints one line per failing record and exits 1 when any fails. Standard library only (the
models come from the release under test).
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

_SHOWN = 5  # paths named per failing record
# phishai.domain.stored.STORAGE_CONTEXT, a stable name. A release from before it ignores
# the context, and its models (which forbid unknown fields) fail here as they should.
STORAGE_CONTEXT = {"phishai.storage": True}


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


def _first_line(error: BaseException) -> str:
    text = str(error).strip().splitlines()
    return f"{type(error).__name__}: {text[0]}" if text else type(error).__name__


def probe(records: dict[str, object], source: str = "") -> list[str]:
    found: list[str] = []
    entries = records.get("records")
    where = f"{source}: " if source else ""
    if not isinstance(entries, list) or not entries:
        return [f"{where}the records file holds no records"]
    for n, record in enumerate(entries):
        model = str(record["model"])
        name = f"{where}record {n} ({model}, {record.get('what', '')})"
        module, _, attribute = model.partition(":")
        try:
            cls = getattr(importlib.import_module(module), attribute)
        except (ImportError, AttributeError) as error:
            found.append(f"{name}: no such model ({_first_line(error)})")
            continue
        try:
            parsed = cls.model_validate_json(json.dumps(record["stored"]))
            written = json.loads(parsed.model_dump_json(context=STORAGE_CONTEXT))
        except Exception as error:  # any refusal is the finding
            found.append(f"{name}: refused ({_first_line(error)})")
            continue
        missing = lost(record["stored"], written)
        if missing:
            more = f" and {len(missing) - _SHOWN} more" if len(missing) > _SHOWN else ""
            found.append(f"{name}: not written back whole: {', '.join(missing[:_SHOWN])}{more}")
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--src", action="append", default=[], type=Path, help="put first on the import path")
    parser.add_argument("records", type=Path, nargs="+")
    args = parser.parse_args(argv)
    for src in reversed(args.src):
        sys.path.insert(0, str(src))
    named = len(args.records) > 1
    found = [p for path in args.records for p in probe(json.loads(path.read_text()), path.name if named else "")]
    for problem in found:
        sys.stdout.write(f"{problem}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
