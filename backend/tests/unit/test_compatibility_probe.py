"""The records the release gate probes a compatibility release with (api/compatibility/):
they are exactly what this contract stores, they set every field of the four stored models,
and the probe (.github/scripts/compat_probe.py) tells a model that keeps them from one that
refuses or drops them, with real pydantic models. The records are built here by the domain
itself; run with UPDATE_FIXTURES=1 to rewrite them after a deliberate change to a stored
model (a new field then fails test_the_records_are_what_this_contract_stores until then).
"""

import importlib
import json
import os
import random
import subprocess
import sys
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from phishai.domain.models import IndicatorCategory, ScenarioType
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.rounds import ServedItem
from phishai.domain.stored import READER_LEVEL, StoredRecord, storage_document
from tests.stored_records import (
    instances,
    persisted_roots,
    pin_closure_models,
    sample_records,
    tolerant_models,
    with_unknown_fields,
)
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other

REPO_ROOT = Path(__file__).resolve().parents[3]
GATES = REPO_ROOT / "api" / "release-gates.json"
PROBE = REPO_ROOT / ".github" / "scripts" / "compat_probe.py"
SRC = REPO_ROOT / "backend" / "src"
STORED: tuple[type[BaseModel], ...] = (
    ln.LearnerState,
    ln.OpenRound,
    ln.RecordedAnswer,
    ln.ClosedRecord,
)


def _probe_dir() -> Path:
    (gate,) = [g for g in json.loads(GATES.read_text())["gates"] if g["fromContract"] == "1.7.0"]
    return REPO_ROOT / str(gate["probe"])


def _records_path() -> Path:
    """The records 1.7.0 stores, one of the files the gate's probe reads."""
    return _probe_dir() / "progression-1.7.0.json"


def _future_path() -> Path:
    """Every stored model with fields no release knows, at every depth."""
    return _probe_dir() / "future-records.json"


def _records() -> list[dict[str, Any]]:
    return list(json.loads(_records_path().read_text())["records"])


def _round_items(prefix: str) -> list[PoolItem]:
    return [
        item(
            f"{prefix}{n}",
            answer=LEGITIMATE if n < 4 else PHISHING,
            channel=list(ScenarioType)[n % 3],
            tier=1 + n % 3,
            categories=() if n < 4 else (IndicatorCategory.LOOKALIKE_DOMAIN,),
        )
        for n in range(8)
    ]


def _play(
    state: ln.LearnerState,
    served: Sequence[ServedItem],
    at: datetime,
    wrong: Collection[str] = (),
    count: int | None = None,
) -> tuple[ln.LearnerState, datetime]:
    assert state.open_round is not None
    for s in served[:count]:
        at += timedelta(seconds=20)
        verdict = other(s.item.answer) if s.item.id in wrong else s.item.answer
        state, _ = ln.answer(
            state, round_id=state.open_round.round.id, item_id=s.item.id, verdict=verdict, now=at
        )
    return state, at


def _built() -> dict[str, Any]:
    """A learner's play under 1.7.0, stored at four moments: a round with corrections
    (one mistake corrected on the second try) closed; a review tried; the next day the
    fix-it's check open with one answer; then another round with corrections open."""
    state = ln.with_time_zone(ln.LearnerState(), "America/New_York", T0)
    first = _round_items("a")
    served = ln.serve(first, set(), set())
    state, _ = ln.start(state, served, round_id="round-1", now=T0, corrections=True)
    state, at = _play(state, served, T0, wrong={"a4"})
    for attempt, verdict in ((1, other(first[4].answer)), (2, first[4].answer)):
        state, _ = ln.correct(
            state,
            round_id="round-1",
            item_id="a4",
            verdict=verdict,
            attempt=attempt,
            now=at + timedelta(seconds=5 * attempt),
        )
    state, closed_round = ln.close_open_round(state, at + timedelta(seconds=20))
    state, _ = ln.review(state, first[4], other(first[4].answer), at + timedelta(hours=1), 1)
    fix_it = state.fix_its[0]
    similar = item("c-sim", answer=fix_it.kind, channel=fix_it.module)
    contrast = item("c-con", answer=other(fix_it.kind), channel=fix_it.module)
    check = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=similar.id, contrast_id=contrast.id)
    at = T0 + timedelta(days=1, hours=2)
    served = ln.serve([contrast, similar], {i.id for i in first}, set())
    state, _ = ln.start(state, served, round_id="round-2", now=at, check=check)
    state, at = _play(state, served, at, count=1)
    in_check = state.drained()[0]
    state, at = _play(state, served[1:], at)
    state, closed_check = ln.close_open_round(state, at + timedelta(seconds=5))
    served = ln.serve(_round_items("b"), {i.id for i in first}, set())
    at += timedelta(minutes=5)
    state, _ = ln.start(state, served, round_id="round-3", now=at, corrections=True)
    state, _ = _play(state, served, at, wrong={"b5"}, count=6)
    in_round = state.model_copy(update={"modules_migrated": True}).drained()[0]
    assert closed_round is not None
    assert closed_check is not None
    module = ln.__name__
    stored: list[tuple[BaseModel, str]] = [
        (in_round, "a round with corrections open, partly answered"),
        (in_check, "a fix-it check open, one answer given"),
        (closed_round, "a closed round with a correction phase"),
        (closed_check, "a closed fix-it check"),
    ]
    return {
        "description": (
            "Stored progression records as contract 1.7.0 writes them (LearnerState, with its"
            " OpenRound and RecordedAnswer; ClosedRecord), each the JSON the DynamoDB adapter"
            " stores. The release gate tolerant-readers-before-new-stored-fields has the"
            " release a rollback returns to read each with its own models and write it back"
            " whole (.github/scripts/compat_probe.py). Built and checked by"
            " backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1 rewrites it)."
        ),
        "contract": "1.7.0",
        "records": [
            {
                "model": f"{module}:{type(model).__name__}",
                "what": what,
                "stored": json.loads(model.model_dump_json()),
            }
            for model, what in stored
        ],
    }


def test_the_records_are_built_by_this_contract() -> None:
    built = _built()
    if os.environ.get("UPDATE_FIXTURES"):
        _records_path().write_text(json.dumps(built, indent=2) + "\n")
    assert json.loads(_records_path().read_text()) == built


def _model(path: str) -> type[BaseModel]:
    module, _, name = path.partition(":")
    assert module == ln.__name__
    model = getattr(ln, name)
    assert isinstance(model, type)
    assert issubclass(model, BaseModel)
    return model


def test_the_records_are_what_this_contract_stores() -> None:
    """Each record reads under today's models and writes back identically: the JSON the
    DynamoDB adapter stores (model_dump_json), so the probe tests what 1.7.0 writes."""
    for record in _records():
        model = _model(record["model"])
        stored = record["stored"]
        assert json.loads(model.model_validate_json(json.dumps(stored)).model_dump_json()) == stored


def _instances(record: dict[str, Any]) -> dict[type[BaseModel], list[dict[str, Any]]]:
    stored = record["stored"]
    found: dict[type[BaseModel], list[dict[str, Any]]] = {m: [] for m in STORED}
    model = _model(record["model"])
    found[model].append(stored)
    rounds = [stored["openRound"]] if model is ln.LearnerState and stored["openRound"] else []
    found[ln.OpenRound] += rounds
    for holder in [*rounds, *([stored] if model is ln.ClosedRecord else [])]:
        found[ln.RecordedAnswer] += holder["answers"].values()
    return found


def test_the_records_set_every_field_of_the_four_stored_models() -> None:
    """A field left null or empty in every record would not test that a release keeps it,
    so each field of each stored model holds a value in at least one record."""
    instances: dict[type[BaseModel], list[dict[str, Any]]] = {m: [] for m in STORED}
    for record in _records():
        for model, found in _instances(record).items():
            instances[model] += found
    for model in STORED:
        assert instances[model], model.__name__
        for name, field in model.model_fields.items():
            # The marker (phishai.domain.stored) is a later field, left out at 0, which
            # 1.7.0 never writes; future-records.json sets it.
            if field.exclude or name in StoredRecord.model_fields:
                continue
            key = field.alias or name
            assert any(i.get(key) not in (None, {}, []) for i in instances[model]), (
                f"{model.__name__}.{name}"
            )


def _probe(records: Path, *src: Path) -> subprocess.CompletedProcess[str]:
    paths = [a for s in src for a in ("--src", str(s))]
    return subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", str(PROBE), *paths, str(records)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_this_release_passes_its_own_probe() -> None:
    """Every records file the gate probes, as the gate runs it on the release a rollback
    returns to: so this release, once on main, is one a later release can roll back to."""
    files = sorted(_probe_dir().glob("*.json"))
    assert {f.name for f in files} == {"progression-1.7.0.json", "future-records.json"}
    for records in files:
        ran = _probe(records, SRC)
        assert (ran.returncode, ran.stdout) == (0, ""), records.name


# Future records: every stored model with fields no release knows, at every depth, and the
# three kinds of field later releases add (docs/architecture.md, Stored records).

FUTURE_SEED = 20261126
# Fields of the three changes that showed the need, as such a release might store them:
# module scores (1.7.0) are in progression-1.7.0.json; spaced revisits mark a served item;
# content quality records a scenario's structure and review on its pool descriptor, and a
# held item carries the marker, so a release that cannot judge the review never serves it.
_REVISIT = {"revisit": {"of": "round-1", "dueOn": "2026-12-01", "interval": 7}}
_QUALITY = {
    "structure": {"beats": ["pretext", "ask", "deadline"], "version": 2},
    "reviewed": {"by": "rubric-3", "at": "2026-11-25T10:00:00Z", "passed": True},
}


def _cover(records: Sequence[BaseModel]) -> list[BaseModel]:
    """The fewest sample records (greedily) that between them hold every tolerant model."""
    wanted = set(tolerant_models())
    chosen: list[BaseModel] = []
    while wanted:
        best = max(records, key=lambda r: len(wanted & {type(i) for i in instances(r)}))
        held = {type(i) for i in instances(best)}
        assert wanted & held, sorted(m.__name__ for m in wanted)
        chosen.append(best)
        wanted -= held
    return chosen


def _future_built() -> dict[str, Any]:
    rng = random.Random(FUTURE_SEED)
    records: list[tuple[BaseModel, dict[str, Any], str]] = []
    for record in _cover(sample_records()):
        _, future = with_unknown_fields(record, rng)
        records.append((record, future, "unknown fields on every model object"))
    state = next(r for r in sample_records() if isinstance(r, ln.LearnerState) and r.open_round)
    revisits = storage_document(state)
    for served in revisits["openRound"]["round"]["items"][:2]:
        served.update(_REVISIT)
    records.append((state, revisits, "spaced revisits: served items marked as revisits"))
    pool = item("pool-quality", categories=(IndicatorCategory.CODE_REQUEST,))
    records.append((pool, storage_document(pool) | _QUALITY, "content quality: a reviewed item"))
    held = storage_document(pool) | _QUALITY | {"minReader": READER_LEVEL + 1}
    records.append((pool, held, "content quality: an item held by a rule this release lacks"))
    return {
        "description": (
            "Stored records as a release after this one might write them: every stored model"
            " the DynamoDB adapter persists (except the scenario and the legacy profile, which"
            " stay strict until the release that moves the content-rules pin), with fields no"
            " release knows on every model object at every depth, and the fields of spaced"
            " revisits and content quality. The release gate"
            " tolerant-readers-before-new-stored-fields has the release a rollback returns to"
            " read each and write it back whole (.github/scripts/compat_probe.py). Built and"
            " checked by backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1"
            " rewrites it)."
        ),
        "records": [
            {
                "model": f"{type(model).__module__}:{type(model).__name__}",
                "what": what,
                "stored": future,
            }
            for model, future, what in records
        ],
    }


def test_the_future_records_are_built_by_this_release() -> None:
    built = _future_built()
    if os.environ.get("UPDATE_FIXTURES"):
        _future_path().write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(_future_path().read_text()) == built


def test_the_future_records_hold_every_tolerant_model_with_unknown_fields() -> None:
    records = json.loads(_future_path().read_text())["records"]
    models = {r["model"] for r in records}
    assert models == {f"{m.__module__}:{m.__name__}" for m in persisted_roots()} - {
        f"{m.__module__}:{m.__name__}" for m in pin_closure_models()
    }
    held: set[type[BaseModel]] = set()
    for record in records:
        module, _, name = record["model"].partition(":")
        model = getattr(importlib.import_module(module), name)
        parsed = model.model_validate(record["stored"])
        assert storage_document(parsed) == record["stored"]
        held |= {type(i) for i in instances(parsed) if i.__pydantic_extra__}
    assert held == set(tolerant_models())


_STAND_IN = """from pydantic import BaseModel, ConfigDict


class LearnerState(BaseModel):
    model_config = ConfigDict(extra="{extra}")
    version: int = 0
"""


@pytest.mark.parametrize(
    ("extra", "finding"),
    [
        ("forbid", "refused (ValidationError: "),  # 1.6.0's models
        ("ignore", "not written back whole: /totalXp"),  # reads, then drops the rest
        ("allow", None),  # keeps what it does not know
    ],
)
def test_the_probe_tells_a_model_that_keeps_records_from_one_that_loses_them(
    tmp_path: Path, extra: str, finding: str | None
) -> None:
    (tmp_path / "stand_in.py").write_text(_STAND_IN.format(extra=extra))
    learner = next(r for r in _records() if r["model"].endswith(":LearnerState"))
    records = tmp_path / "records.json"
    stored = {**learner, "model": "stand_in:LearnerState"}
    records.write_text(json.dumps({"records": [stored]}))
    ran = _probe(records, tmp_path, SRC)
    if finding is None:
        assert (ran.returncode, ran.stdout) == (0, "")
    else:
        assert ran.returncode == 1
        assert finding in ran.stdout
