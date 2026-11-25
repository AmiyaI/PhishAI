"""The pretext library as it was when dev's practice pool was seeded (#18, commit 053ed12).

dev's pool items were published before descriptors recorded the premise they were written
from (PoolItem.premise), so the backfill stamps each with its entry's fingerprint at that
commit (phishai.domain.progression.seeded.SEEDED_PREMISES) and the usual comparison
withdraws those whose entry changed since. This reads that commit's library from git
history, imports it in a separate interpreter (its own pretext model, untouched by today's)
and gives each entry's fields, so the test can recompute the pinned table: run this file to
print it.

It needs that commit in the local clone. CI checks out the full history (fetch-depth: 0); a
shallow clone fails with the command that fetches it (SeedCommitMissingError), never a skip.
"""

import io
import json
import subprocess
import sys
import tarfile
from dataclasses import MISSING
from dataclasses import fields as dataclass_fields
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

from phishai.domain.models import IndicatorCategory
from phishai.domain.pretext_model import (
    Ask,
    Channel,
    Family,
    Pretext,
    premise_fingerprint,
)
from phishai.domain.progression.seeded import SEED_COMMIT

_REPOSITORY = Path(__file__).resolve().parents[4]
# Run in the other interpreter with that commit's backend/src first on the path: each
# entry's dataclass fields, enums as their values and sets sorted, as JSON.
_DUMP = """
import json, sys
from dataclasses import fields
from enum import Enum
sys.path.insert(0, sys.argv[1])
from phishai.domain.pretext_library import PRETEXTS
def plain(v):
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, (frozenset, set)):
        return sorted(str(plain(x)) for x in v)
    if isinstance(v, (tuple, list)):
        return [plain(x) for x in v]
    return v
print(json.dumps({p.id: {f.name: plain(getattr(p, f.name)) for f in fields(p)} for p in PRETEXTS}))
"""


class SeedCommitMissingError(RuntimeError):
    """The local clone does not have SEED_COMMIT (a shallow clone)."""


def _require_seed_commit() -> None:
    present = subprocess.run(  # noqa: S603 (fixed arguments)
        ["git", "-C", str(_REPOSITORY), "cat-file", "-e", f"{SEED_COMMIT}^{{commit}}"],  # noqa: S607
        check=False,
        capture_output=True,
    )
    if present.returncode != 0:
        raise SeedCommitMissingError(
            f"commit {SEED_COMMIT} (the library dev's pool was seeded from) is not in this "
            "clone, which is probably shallow. Fetch the full history and run the test again: "
            "git fetch --unshallow (or git fetch origin " + SEED_COMMIT + ")"
        )


def seeded_entries() -> dict[str, dict[str, Any]]:
    """Every entry of the library at SEED_COMMIT, by id, with its fields."""
    _require_seed_commit()
    archive = subprocess.run(  # noqa: S603 (fixed arguments)
        ["git", "-C", str(_REPOSITORY), "archive", SEED_COMMIT, "backend/src"],  # noqa: S607
        check=True,
        capture_output=True,
    ).stdout
    with TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(tmp, filter="data")
        dumped = subprocess.run(  # noqa: S603 (this interpreter, a fixed script)
            [sys.executable, "-I", "-c", _DUMP, str(Path(tmp) / "backend" / "src")],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    entries: dict[str, dict[str, Any]] = json.loads(dumped)
    return entries


def _enum[E](kind: type[E], value: str) -> E | str:
    try:
        return kind(value)  # type: ignore[call-arg]
    except ValueError:
        return value  # a value today's vocabulary lost: never equal to today's entry


def seeded_premise(fields: dict[str, Any]) -> str:
    """The premise fingerprint of an entry as that commit defined it: its fields read as
    today's attributes, those it did not have yet at their defaults (premise_view leaves
    defaults out), and its purpose derived by today's rule from what it had."""
    defaults = {f.name: f.default for f in dataclass_fields(Pretext) if f.default is not MISSING}
    entry = SimpleNamespace(
        **{
            **defaults,
            **fields,
            "channel": _enum(Channel, fields["channel"]),
            "family": _enum(Family, fields["family"]),
            "ask": _enum(Ask, fields["ask"]),
            "red_flags": frozenset(_enum(IndicatorCategory, v) for v in fields["red_flags"]),
            "genuine_markers": tuple(fields["genuine_markers"]),
        },
    )
    entry.purpose = Pretext.purpose.fget(entry)  # type: ignore[attr-defined]
    return premise_fingerprint(entry)


def seeded_table() -> dict[str, str]:
    """SEEDED_PREMISES as that commit's library gives it: template id to fingerprint."""
    return {f"tpl-{i}": seeded_premise(f) for i, f in sorted(seeded_entries().items())}


if __name__ == "__main__":
    for template, fingerprint in seeded_table().items():
        sys.stdout.write(f'        "{template}": "{fingerprint}",\n')
