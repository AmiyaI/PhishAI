"""The records the release gate probes a compatibility release with (api/compatibility/):
they are exactly what this contract stores, they set every field of the four stored models,
and the probe (.github/scripts/compat_probe.py) tells a model that keeps them from one that
refuses or drops them, with real pydantic models. The records are built here by the domain
itself; run with UPDATE_FIXTURES=1 to rewrite them after a deliberate change to a stored
model (a new field then fails test_the_records_are_what_this_contract_stores until then).
"""

import json
import os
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
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.rounds import ServedItem
from tests.contract.openapi import CONTRACT_VERSION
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


def _records_path() -> Path:
    (gate,) = [g for g in json.loads(GATES.read_text())["gates"] if g["fromContract"] == "1.7.0"]
    return REPO_ROOT / str(gate["probe"])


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
    # 1.8.0: the third round's first item is a spaced revisit of round 1's last premise.
    revisit = first[7].model_copy(update={"id": "b-rev"})
    marks = {revisit.id: Revisit(last_seen_on=T0.date(), days_since_seen=21)}
    third = [revisit, *_round_items("b")[:7]]
    served = ln.serve(third, {i.id for i in first}, {i.template_id for i in first}, marks)
    at += timedelta(minutes=5)
    state, _ = ln.start(state, served, round_id="round-3", now=at, corrections=True)
    state, _ = _play(state, served, at, wrong={"b4"}, count=6)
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
            "Stored progression records as the contract writes them (LearnerState, with its"
            " OpenRound and RecordedAnswer; ClosedRecord), each the JSON the DynamoDB adapter"
            " stores: 1.7.0's, and since 1.8.0 a spaced revisit in an open round and a module"
            " record. The release gate compatibility-release-before-1.7.0 has the recorded"
            " compatibility release's own models read each and write it back whole"
            " (.github/scripts/compat_probe.py). Built and checked by"
            " backend/tests/unit/test_compatibility_probe.py (UPDATE_FIXTURES=1 rewrites it)."
        ),
        "contract": CONTRACT_VERSION,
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
            if field.exclude:
                continue
            key = field.alias or name
            assert any(i.get(key) not in (None, {}, []) for i in instances[model]), (
                f"{model.__name__}.{name}"
            )


def test_the_records_hold_a_spaced_revisit_where_one_is_stored() -> None:
    """1.8.0 stores a revisit in two places: on the open round's served item and in the
    module record's answer. A compatibility release must keep both."""
    (learner,) = [
        r["stored"]
        for r in _records()
        if r["model"].endswith(":LearnerState")
        and r["stored"]["openRound"]["round"]["id"] == "round-3"
    ]
    items = learner["openRound"]["round"]["items"]
    assert [i["revisit"] for i in items if i.get("revisit")] == [
        {"lastSeenOn": T0.date().isoformat(), "daysSinceSeen": 21}
    ]
    windows = [a for m in learner["modules"].values() for a in (*m["phishing"], *m["genuine"])]
    assert any(a["revisit"] for a in windows)


def _probe(records: Path, *src: Path) -> subprocess.CompletedProcess[str]:
    paths = [a for s in src for a in ("--src", str(s))]
    return subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", str(PROBE), *paths, str(records)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_this_release_passes_its_own_probe() -> None:
    ran = _probe(_records_path(), SRC)
    assert (ran.returncode, ran.stdout) == (0, "")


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
