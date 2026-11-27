"""The records the release gate's round trip probes the release a rollback returns to with
(api/compatibility/, docs/architecture.md, Stored records), and the probe itself
(.github/scripts/compat_probe.py), with real pydantic models.

- progression-1.7.0.json: a learner's play as contract 1.7.0 stores it. The release
  before must know every field in it and write each record back unchanged.
- future-records.json: every tolerant stored model with every field set and fields no
  release knows at every depth, also under declared fields' Python names, and the fields
  of the three changes that showed the need. The release before must keep them.

Both are built here; run with UPDATE_FIXTURES=1 to rewrite them after a deliberate change
to a stored model. What the backend can store is detected by the stored-schema snapshot
(tests/unit/test_stored_schema.py), not by these records: they hold one value per field.
"""

import importlib
import importlib.util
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
from tests.stored_instances import full_instance, instances
from tests.stored_records import (
    sample_records,
    tolerant_models,
    with_python_names,
    with_unknown_fields,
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
    apart = {"stored-schema.json", "stored-items.json"}  # the snapshot, the raw items
    files = sorted(f for f in _probe_dir().glob("*.json") if f.name not in apart)
    assert {f.name for f in files} == {"progression-1.7.0.json", "future-records.json"}
    for records in files:
        ran = _probe(records, SRC)
        assert (ran.returncode, ran.stdout) == (0, ""), records.name
    # And the raw items, through this release's own raw-items reader (tests/stored_items.py).
    items = ["--items", str(_probe_dir() / "stored-items.json")]
    ran = subprocess.run(  # noqa: S603 - our own interpreter and script
        [
            sys.executable,
            "-I",
            str(PROBE),
            "--src",
            str(SRC),
            "--src",
            str(SRC.parent),
            *items,
            str(files[0]),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert (ran.returncode, ran.stdout) == (0, ""), ran.stderr[-2000:]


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
        # The round trip's own finding for a field the release before does not declare
        # (the stored-schema snapshot detects it first, tests/unit/test_stored_schema.py).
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
    """What a record with a field the release before does not declare looks like to the
    probe's "known" check: this release, probed as that release, fails, and says why."""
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


def _written_of(written: dict[str, Any], model: BaseModel, what: str) -> dict[str, Any]:
    """The `written` document of a root's first record: what this release writes of it. A
    root that becomes tolerant in a release is probed with this instead of with the unknown
    fields no release writes (.github/scripts/compat_probe.py, `newlyTolerant`)."""
    name = f"{type(model).__module__}:{type(model).__name__}"
    return {"written": written[name]} if what.startswith("every field set") else {}


def _future_built() -> dict[str, Any]:
    rng = random.Random(FUTURE_SEED)
    records: list[tuple[BaseModel, dict[str, Any], str]] = []
    written: dict[str, Any] = {}  # what this release itself writes of a root: every field set
    for root in persisted.TOLERANT:
        full = full_instance(root)
        _, future = with_unknown_fields(full, rng)
        records.append((full, future, "every field set, unknown fields on every model object"))
        written[f"{type(full).__module__}:{type(full).__name__}"] = storage_document(full)
        records.append(
            (full, with_python_names(full), "unknown fields under declared fields' Python names")
        )
    for strict in persisted.STRICT:  # no unknown fields to keep, but what this release writes
        full = full_instance(strict)
        document = storage_document(full)
        written[f"{type(full).__module__}:{type(full).__name__}"] = document
        records.append((full, document, "every field set, as this release writes it (strict)"))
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
                **_written_of(written, model, what),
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
        if "written" in record:  # what this release writes: known whole, no unknown fields
            again = read_json(model, json.dumps(record["written"]))
            assert storage_document(again) == record["written"]
            assert not any(i.__pydantic_extra__ for i in instances(again))
        held |= {type(i) for i in instances(parsed) if i.__pydantic_extra__}
    assert held == set(tolerant_models())


def test_every_stored_root_has_the_document_this_release_writes_of_it() -> None:
    """A root that becomes tolerant is probed with `written` (the gate requires it and finds
    it stale): one per registered root, tolerant or strict, every field set."""
    spec = importlib.util.spec_from_file_location("compat_probe_under_test", PROBE)
    assert spec is not None
    assert spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    records = json.loads(_future_path().read_text())["records"]
    held = [r for r in records if "written" in r]
    assert sorted(r["model"] for r in held) == sorted(
        f"{m.__module__}:{m.__qualname__}" for m in persisted.roots()
    )
    for record in held:
        parsed = read_json(_model(record["model"]), json.dumps(record["written"]))
        assert probe.unwritten(parsed, record["written"]) == [], record["model"]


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


def test_a_newly_tolerant_root_is_probed_with_what_this_release_writes(tmp_path: Path) -> None:
    """The release before reads the root strictly: it is asked for what this release writes
    (`written`), not for unknown fields this release never writes; a record with no
    `written` is skipped, and a written field the release before refuses still fails."""
    (tmp_path / "stand_in.py").write_text(_STAND_IN.format(extra="forbid"))
    learner = next(r for r in _records() if r["model"].endswith(":LearnerState"))
    synthetic = {
        **learner,
        "model": "stand_in:LearnerState",
        "stored": {"version": 1, "totalXp": 3},
    }
    allow = tmp_path / "allow.json"
    allow.write_text(json.dumps({"newlyTolerant": ["stand_in:LearnerState"]}))

    def run(*records: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        path = _write(tmp_path, list(records), "kept")
        return subprocess.run(  # noqa: S603 - our own interpreter and script
            [
                sys.executable,
                "-I",
                str(PROBE),
                "--src",
                str(tmp_path),
                "--allow",
                str(allow),
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    skipped = run(synthetic)
    assert (skipped.returncode, skipped.stdout) == (0, "")
    assert run({**synthetic, "written": {"version": 1}}).returncode == 0
    ran = run({**synthetic, "written": {"version": 1, "streakFreezes": 1}})
    assert ran.returncode == 1
    assert "refused (ValidationError" in ran.stdout
    # Not newly tolerant: the synthetic fields are probed, and the strict model refuses.
    allow.write_text(json.dumps({"newlyTolerant": []}))
    assert run(synthetic).returncode == 1


def test_the_probe_finds_a_field_written_back_twice(tmp_path: Path) -> None:
    """Reviewer S4: a release that adds a key beside the ones it was given (a field under
    its Python name too) is caught, not only one that drops a key."""
    (tmp_path / "dup.py").write_text(_DUPLICATING)
    record = {"model": "dup:History", "what": "", "stored": {"harderCorrect": 1, "x": 1}}
    ran = _probe(_write(tmp_path, [record], "kept"), tmp_path)
    assert ran.returncode == 1
    assert "written back with fields it was not given" in ran.stdout
