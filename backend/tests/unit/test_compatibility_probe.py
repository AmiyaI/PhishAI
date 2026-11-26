"""The records the release gate probes the release a rollback returns to with
(api/compatibility/, docs/architecture.md, Stored records), and the probe itself
(.github/scripts/compat_probe.py), with real pydantic models.

- stored-shapes.json: every shape this release can store, generated from the stored
  models (tests/stored_shapes.py). The release before must know every field and value in
  it: a new stored field, enum value or model changes this file, and the gate then holds
  the change back from `main` until the release before it knows it (two steps).
- progression-1.7.0.json: a learner's play as contract 1.7.0 stores it.
- future-records.json: every tolerant stored model with fields no release knows at every
  depth, also under declared fields' Python names, and the fields of the three changes
  that showed the need. The release before must keep them.

All three are built here; run with UPDATE_FIXTURES=1 to rewrite them after a deliberate
change to a stored model.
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

from phishai.domain import persisted
from phishai.domain.models import IndicatorCategory, Scenario, ScenarioType
from phishai.domain.persisted import read_json, storage_document, storage_json
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.rounds import ServedItem
from tests.stored_records import (
    sample_records,
    tolerant_models,
    with_python_names,
    with_unknown_fields,
)
from tests.stored_shapes import (
    branch_of,
    enum_positions,
    enum_values,
    full_instance,
    instances,
    is_set,
    stored_fields,
    stored_shapes,
    union_branches,
    values_in,
    writable_models,
)
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other

REPO_ROOT = Path(__file__).resolve().parents[3]
GATES = REPO_ROOT / "api" / "release-gates.json"
PROBE = REPO_ROOT / ".github" / "scripts" / "compat_probe.py"
SRC = REPO_ROOT / "backend" / "src"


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
            " release a rollback returns to read each with its own models, knowing every"
            " field, and write it back unchanged (.github/scripts/compat_probe.py). Built and"
            " checked by backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1"
            " rewrites it)."
        ),
        "contract": "1.7.0",
        "expect": "known",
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
    model = getattr(importlib.import_module(module), name)
    assert isinstance(model, type)
    assert issubclass(model, BaseModel)
    return model


def test_the_records_are_what_this_contract_stores() -> None:
    """Each record reads under today's models and writes back identically: the JSON the
    DynamoDB adapter stores, so the probe tests what 1.7.0 writes."""
    for record in _records():
        model = _model(record["model"])
        stored = record["stored"]
        assert json.loads(storage_json(read_json(model, json.dumps(stored)))) == stored


STORED: tuple[type[BaseModel], ...] = (
    ln.LearnerState,
    ln.OpenRound,
    ln.RecordedAnswer,
    ln.ClosedRecord,
)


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
            if field.exclude:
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
    assert {f.name for f in files} == {
        "progression-1.7.0.json",
        "stored-shapes.json",
        "future-records.json",
    }
    for records in files:
        ran = _probe(records, SRC)
        assert (ran.returncode, ran.stdout) == (0, ""), records.name


# Stored shapes: everything this release can store, generated from its models.


def _shapes_path() -> Path:
    return _probe_dir() / "stored-shapes.json"


def _shapes_built() -> dict[str, Any]:
    return {
        "description": (
            "Every shape this release can store, generated from its stored models"
            " (backend/tests/stored_shapes.py): every model the table stores, at every depth,"
            " with every field set, with only what it requires, and with every other value of"
            " every enum, literal or union field; what this release reads but does not write"
            " yet (step one of a two-step change) is left out. The release gate"
            " tolerant-readers-before-new-stored-fields has the release a rollback returns to"
            " read each, knowing every field and value, and write it back unchanged"
            " (.github/scripts/compat_probe.py). Built and checked by"
            " backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1 rewrites it)."
        ),
        "expect": "known",
        "records": [
            {
                "model": f"{shape.model.__module__}:{shape.model.__qualname__}",
                "what": shape.what,
                "stored": json.loads(storage_json(shape.instance)),
            }
            for shape in stored_shapes()
        ],
    }


def test_the_stored_shapes_are_what_this_release_stores() -> None:
    """Stale when a stored model changed. Regenerate with UPDATE_FIXTURES=1, and mind the
    two-step rule: the release gate holds the change back from main until the release
    before it knows every field and value the new file holds."""
    built = _shapes_built()
    if os.environ.get("UPDATE_FIXTURES"):
        _shapes_path().write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(_shapes_path().read_text()) == built, (
        "What this release stores changed: regenerate api/compatibility/stored-shapes.json"
        " (UPDATE_FIXTURES=1). A new stored field, enum value or model ships in two releases"
        " (docs/architecture.md, Stored records, Two-step changes): the release gate holds"
        " this change back from main until the release before it knows what it stores."
    )


def _shape_instances() -> list[tuple[str, BaseModel]]:
    records = json.loads(_shapes_path().read_text())["records"]
    return [(r["what"], read_json(_model(r["model"]), json.dumps(r["stored"]))) for r in records]


def test_the_stored_shapes_hold_every_model_with_every_field_set() -> None:
    """For every model this release can write, a record of it with every field it stores
    holding a value (optional ones present, collections not empty)."""
    full = {type(m): m for what, m in _shape_instances() if what == "every field set"}
    assert set(full) == set(writable_models())
    assert len(full) == len(persisted.persisted_models())
    unset = [
        f"{model.__name__}.{name}"
        for model, instance in full.items()
        for name in stored_fields(model)
        if not is_set(getattr(instance, name))
    ]
    assert not unset, unset


def test_the_stored_shapes_hold_every_value_of_every_stored_enum_where_it_is_stored() -> None:
    held: dict[tuple[type[BaseModel], str], set[object]] = {}
    for _, record in _shape_instances():
        for instance in instances(record):
            for name in enum_positions(type(instance)):
                held.setdefault((type(instance), name), set()).update(
                    values_in(getattr(instance, name))
                )
    missing: list[str] = []
    for model in writable_models():
        for name, kinds in enum_positions(model).items():
            for kind in kinds:
                values: set[object] = (
                    set(enum_values(kind)) if isinstance(kind, type) else set(kind)
                )
                if lost := values - held.get((model, name), set()):
                    missing.append(f"{model.__name__}.{name}: {sorted(map(str, lost))}")
    assert not missing, "\n".join(missing)


def test_the_stored_shapes_hold_every_branch_of_every_union() -> None:
    held: dict[tuple[type[BaseModel], str], set[object]] = {}
    for _, record in _shape_instances():
        for instance in instances(record):
            for name, branches in union_branches(type(instance)).items():
                held.setdefault((type(instance), name), set()).add(
                    branch_of(getattr(instance, name), branches)
                )
    missing = [
        f"{model.__name__}.{name}: {branch}"
        for model in writable_models()
        for name, branches in union_branches(model).items()
        for branch in branches
        if branch not in held.get((model, name), set())
    ]
    assert not missing, missing


def _write(tmp_path: Path, records: list[dict[str, Any]], expect: str) -> Path:
    path = tmp_path / "records.json"
    path.write_text(json.dumps({"expect": expect, "records": records}))
    return path


def _shape(model: type[BaseModel]) -> dict[str, Any]:
    return {
        "model": f"{model.__module__}:{model.__qualname__}",
        "what": "every field set",
        "stored": json.loads(storage_json(full_instance(model))),
    }


@pytest.mark.parametrize(
    ("model", "field", "finding"),
    [
        # Reviewer B1: a field added to the strict scenario in one step.
        (Scenario, "structure", "refused (ValidationError"),
        # A field added to a tolerant model in one step: kept, but not known.
        (PoolItem, "revisit", "does not know /revisit"),
        (ln.LearnerState, "streakFreezes", "does not know /streakFreezes"),
    ],
    ids=["strict scenario", "tolerant pool item", "tolerant learner"],
)
def test_the_probe_holds_back_a_field_added_in_one_step(
    tmp_path: Path, model: type[BaseModel], field: str, finding: str
) -> None:
    """What a change in one step looks like to the release before it: the change's stored
    shapes carry a field that release does not declare. This release, probed as that
    release, fails, and says why."""
    record = _shape(model)
    record["stored"][field] = "new"
    ran = _probe(_write(tmp_path, [record], "known"), SRC)
    assert ran.returncode == 1
    assert finding in ran.stdout
    assert "ships in two releases" in ran.stdout
    kept = _probe(_write(tmp_path, [record], "kept"), SRC)
    assert (kept.returncode == 0) is (model is not Scenario)


def test_the_probe_holds_back_an_enum_value_added_in_one_step(tmp_path: Path) -> None:
    record = _shape(PoolItem)
    record["stored"]["channel"] = "sms"
    ran = _probe(_write(tmp_path, [record], "known"), SRC)
    assert ran.returncode == 1
    assert "refused (ValidationError" in ran.stdout
    assert "ships in two releases" in ran.stdout


def test_the_probe_holds_back_a_model_added_in_one_step(tmp_path: Path) -> None:
    record = {"model": "phishai.domain.progression.learner:Revisit", "what": "", "stored": {}}
    ran = _probe(_write(tmp_path, [record], "known"), SRC)
    assert ran.returncode == 1
    assert "no such model" in ran.stdout


def test_a_records_file_must_say_what_it_expects(tmp_path: Path) -> None:
    path = tmp_path / "records.json"
    path.write_text(json.dumps({"records": [_shape(PoolItem)]}))
    ran = _probe(path, SRC)
    assert ran.returncode == 1
    assert '"expect" is one of known, kept' in ran.stdout


# Future records: every tolerant stored model with fields no release knows, at every depth,
# and the three kinds of field later releases add (docs/architecture.md, Stored records).

FUTURE_SEED = 20261126
# Fields of the three changes that showed the need, as such a release might store them:
# module scores (1.7.0) are in progression-1.7.0.json; spaced revisits mark a served item;
# content quality records a review on its pool descriptor.
_REVISIT = {"revisit": {"of": "round-1", "dueOn": "2026-12-01", "interval": 7}}
_QUALITY = {
    "structure": {"beats": ["pretext", "ask", "deadline"], "version": 2},
    "reviewed": {"by": "rubric-3", "at": "2026-11-25T10:00:00Z", "passed": True},
}


def _future_built() -> dict[str, Any]:
    rng = random.Random(FUTURE_SEED)
    records: list[tuple[BaseModel, dict[str, Any], str]] = []
    for root in persisted.TOLERANT:
        full = full_instance(root)
        _, future = with_unknown_fields(full, rng)
        records.append((full, future, "every field set, unknown fields on every model object"))
        records.append(
            (full, with_python_names(full), "unknown fields under declared fields' Python names")
        )
    state = next(r for r in sample_records() if isinstance(r, ln.LearnerState) and r.open_round)
    revisits = storage_document(state)
    for served in revisits["openRound"]["round"]["items"][:2]:
        served.update(_REVISIT)
    records.append((state, revisits, "spaced revisits: served items marked as revisits"))
    pool = item("pool-quality", categories=(IndicatorCategory.CODE_REQUEST,))
    records.append((pool, storage_document(pool) | _QUALITY, "content quality: a reviewed item"))
    return {
        "description": (
            "Stored records as a release after this one might write them: every tolerant"
            " stored model (all but the scenario and the legacy profile, which stay strict"
            " until the release that moves the content-rules pin), with every field set and"
            " fields no release knows on every model object at every depth, also under the"
            " Python names of declared fields, and the fields of spaced revisits and content"
            " quality. The release gate tolerant-readers-before-new-stored-fields has the"
            " release a rollback returns to read each and write it back whole, adding"
            " nothing (.github/scripts/compat_probe.py). Built and checked by"
            " backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1 rewrites it)."
        ),
        "expect": "kept",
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
    held: set[type[BaseModel]] = set()
    for record in records:
        model = _model(record["model"])
        parsed = read_json(model, json.dumps(record["stored"]))
        assert storage_document(parsed) == record["stored"]
        held |= {type(i) for i in instances(parsed) if i.__pydantic_extra__}
    assert held == set(tolerant_models())


_STAND_IN = """from pydantic import BaseModel, ConfigDict


class LearnerState(BaseModel):
    model_config = ConfigDict(extra="{extra}")
    version: int = 0
"""


@pytest.mark.parametrize(
    ("extra", "expect", "finding"),
    [
        ("forbid", "kept", "refused (ValidationError: "),  # 1.6.0's models
        ("ignore", "kept", "not written back whole: /totalXp"),  # reads, then drops the rest
        ("allow", "kept", None),  # keeps what it does not know
        ("allow", "known", "does not know /totalXp"),  # keeps it, but does not know it
    ],
)
def test_the_probe_tells_a_model_that_keeps_records_from_one_that_loses_them(
    tmp_path: Path, extra: str, expect: str, finding: str | None
) -> None:
    (tmp_path / "stand_in.py").write_text(_STAND_IN.format(extra=extra))
    learner = next(r for r in _records() if r["model"].endswith(":LearnerState"))
    stored = {**learner, "model": "stand_in:LearnerState"}
    ran = _probe(_write(tmp_path, [stored], expect), tmp_path, SRC)
    if finding is None:
        assert (ran.returncode, ran.stdout) == (0, "")
    else:
        assert ran.returncode == 1
        assert finding in ran.stdout


_DUPLICATING = """from pydantic import BaseModel, ConfigDict, Field, model_serializer


class History(BaseModel):
    model_config = ConfigDict(extra="allow", serialize_by_alias=True)
    harder_correct: int = Field(0, alias="harderCorrect")

    @model_serializer(mode="wrap")
    def _both(self, handler):
        return handler(self) | {"harder_correct": self.harder_correct}
"""


def test_the_probe_finds_a_field_written_back_twice(tmp_path: Path) -> None:
    """Reviewer S4: a release that adds a key beside the ones it was given (a field under
    its Python name too) is caught, not only one that drops a key."""
    (tmp_path / "dup.py").write_text(_DUPLICATING)
    record = {"model": "dup:History", "what": "", "stored": {"harderCorrect": 1, "x": 1}}
    ran = _probe(_write(tmp_path, [record], "kept"), tmp_path)
    assert ran.returncode == 1
    assert "written back with fields it was not given" in ran.stdout
