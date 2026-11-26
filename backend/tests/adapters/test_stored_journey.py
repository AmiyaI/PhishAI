"""A rollback, played on moto (docs/architecture.md, Stored records): a learner and the
pool are stored, a newer release then puts a unique field this release does not know on
every model object, at every depth, of every stored document, and an attribute on every
item; this release then carries on writing everything it writes (the learner's rounds,
reviews, fix-its, days and an expired round settled; logs; an attempt and the profile;
pool reservations reserved and released, parked items adopted, the backfill's judgement,
an audio claim taken over). Every one of those fields must still be stored afterwards,
except on the objects replaced whole by design, each named here.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient
from pydantic import BaseModel

from phishai.adapters.dynamodb import (
    DynamoRepository,
    _deserializer,
    _dynamo,
    _number,
    _serializer,
)
from phishai.domain.demo import load_demo_pool
from phishai.domain.grading import Attempt
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.persisted import read_document, read_json, read_json_list
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import Reservation, pool_item
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.ports import LearnerWrite
from tests.conftest import TABLE
from tests.stored_records import learner_steps, model_nodes

USER = "8d1f6a2e-0000-4000-8000-000000000002"
PRACTICE = ItemUse.PRACTICE
SCENARIOS = load_demo_pool()
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
TOKEN = "newerField"


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _scan(dynamodb: DynamoDBClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {"TableName": TABLE}
    while True:
        page = dynamodb.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


# Where documents live: item attribute to the model it holds and how it is stored. The
# scenario and the profile are strict (phishai.domain.persisted.STRICT): no newer field can
# be put in them, and the release gate holds back any change that would.
_JSON_TEXT: dict[str, type[BaseModel]] = {"state": ln.LearnerState, "record": ln.ClosedRecord}
_MAPS: dict[str, type[BaseModel]] = {"item": PoolItem, "attempt": Attempt}


@dataclass(frozen=True)
class Placed:
    name: str
    item: str
    kind: str
    path: str
    value: Any


class _Newer:
    """Puts a unique field on every model object of every document, and an attribute on
    every item, as a newer release might, and remembers where each went."""

    def __init__(self) -> None:
        self.placed: list[Placed] = []

    def _mark(self, model: BaseModel, document: dict[str, Any], where: str) -> dict[str, Any]:
        for path, (node_model, node) in _paths(model, document):
            name = f"{TOKEN}{len(self.placed)}"
            value = {"n": len(self.placed), "deep": [1.5, None, {"x": True}], "at": path}
            node[name] = value
            self.placed.append(Placed(name, where, type(node_model).__name__, path, value))
        return document

    def item(self, raw: dict[str, Any]) -> dict[str, Any]:
        where = f"{raw['pk']['S']} {raw['sk']['S']}"
        out = dict(raw)
        for attribute, value in raw.items():
            if attribute in _JSON_TEXT and "S" in value:
                model = read_json(_JSON_TEXT[attribute], value["S"])
                document = self._mark(model, json.loads(value["S"]), f"{where} {attribute}")
                out[attribute] = {"S": json.dumps(document)}
            elif attribute in _MAPS and "M" in value:
                out[attribute] = self._map(_MAPS[attribute], value, f"{where} {attribute}")
            elif attribute == "items" and "L" in value:  # an index page of descriptors
                out[attribute] = {
                    "L": [
                        self._map(PoolItem, v, f"{where} items[{n}]")
                        for n, v in enumerate(value["L"])
                    ]
                }
            elif attribute == "items" and "SS" in value:  # parked descriptors
                out[attribute] = {
                    "SS": [self._text(PoolItem, t, f"{where} parked") for t in value["SS"]]
                }
            elif attribute == "entries" and "L" in value:  # a log page
                log: type[BaseModel] = (
                    AnswerEntry if raw["sk"]["S"].startswith("ANSWERS#") else ModuleEvent
                )
                out[attribute] = {
                    "L": [{"S": self._text(log, v["S"], f"{where} entries")} for v in value["L"]]
                }
            elif attribute == "pending" and "S" in value:  # fill reservations
                reserved = read_json_list(Reservation, value["S"])
                documents = json.loads(value["S"])
                for n, (r, d) in enumerate(zip(reserved, documents, strict=True)):
                    self._mark(r, d, f"{where} pending[{n}:{r.token}]")
                out[attribute] = {"S": json.dumps(documents)}
        name = f"{TOKEN}{len(self.placed)}"
        n = len(self.placed)
        out[name] = {"M": {"level": {"N": str(n)}, "set": {"SS": ["a", where]}}}
        self.placed.append(Placed(name, where, "item", "/", {"level": n, "set": {"a", where}}))
        return out

    def _text(self, model: type[BaseModel], text: str, where: str) -> str:
        return json.dumps(self._mark(read_json(model, text), json.loads(text), where))

    def _map(self, model: type[BaseModel], value: Any, where: str) -> Any:
        document = _number(_deserializer.deserialize(value))
        marked = self._mark(read_document(model, document), document, where)
        return _serializer.serialize(_dynamo(marked))


def _paths(
    model: BaseModel, document: dict[str, Any]
) -> Iterator[tuple[str, tuple[BaseModel, dict[str, Any]]]]:
    for n, pair in enumerate(model_nodes(model, document)):
        yield f"#{n}", pair


def _markers(value: Any, found: dict[str, list[Any]]) -> None:
    """Every marker in a stored value, with its value, inside JSON text too."""
    if isinstance(value, str) and value[:1] in "{[":
        try:
            value = json.loads(value)
        except ValueError:
            return
    if isinstance(value, dict):
        for key, inner in value.items():
            if key.startswith(TOKEN):
                found.setdefault(key, []).append(inner)
            _markers(inner, found)
    elif isinstance(value, list | set | frozenset):
        for inner in value:
            _markers(inner, found)


def _stored_markers(dynamodb: DynamoDBClient) -> dict[str, list[Any]]:
    """Each marker the table holds, with every value it holds it under."""
    found: dict[str, list[Any]] = {}
    for raw in _scan(dynamodb):
        _markers({k: _number(_deserializer.deserialize(v)) for k, v in raw.items()}, found)
    return found


def _save(
    repo: DynamoRepository,
    before: ln.LearnerState,
    after: ln.LearnerState,
    closed: ln.ClosedRecord | None,
) -> ln.LearnerState:
    state, outbox = after.drained()
    state = state.model_copy(update={"version": before.version + 1})
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=before.version,
            closed=closed,
            closed_expires_at=NOW + timedelta(days=30) if closed else None,
            answers=outbox.answers,
            answers_from=before.answer_log_count,
            events=outbox.events,
            events_from=before.module_event_count,
        ),
    )
    return state


def _play(repo: DynamoRepository, steps: list[Any]) -> None:
    """Each step read from the table, applied, and written as the service writes it; a
    step that closes the open round stores its closed record (closed here at the round's
    expiry: what is checked is that the record continues the open round it read)."""
    for step in steps:
        before = repo.get_learner(USER)
        after = step.apply(before)
        closed = None
        if before.open_round is not None and after.open_round is None:
            closed = ln.close_open_round(before, before.open_round.round.expires_at)[1]
        _save(repo, before, after, closed)


def _revision(repo: DynamoRepository) -> int:
    return repo.get_pool(PRACTICE).revision


def _reservation(token: str, template: str) -> Reservation:
    return Reservation(
        template_id=template,
        verdict=Verdict.PHISHING,
        channel=ScenarioType.EMAIL,
        tier=1,
        token=token,
        expires_at=NOW + timedelta(minutes=5),
    )


def test_every_field_a_newer_release_stored_survives_this_releases_writes(
    repo: DynamoRepository, dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = learner_steps()
    split = next(n for n, s in enumerate(steps) if s.name == "start a round on day three") + 3
    # Phase one: what this release stored before the newer one ran.
    _play(repo, steps[:split])
    repo.save_attempt(
        USER,
        Attempt(
            scenario_id="s-1",
            type=ScenarioType.EMAIL,
            verdict=Verdict.PHISHING,
            correct=True,
            attempted_at=NOW,
        ),
        LearnerProfile(version=1),
        expected_version=0,
    )
    for n in range(3):
        scenario = SCENARIOS[n]
        repo.add_pool_item(PRACTICE, scenario, pool_item(scenario, f"tpl-{scenario.id}", PRACTICE))
    with monkeypatch.context() as patch:
        patch.setattr(repo, "_publish", lambda *_args: None)
        for n in (3, 4):
            scenario = SCENARIOS[n]
            item = pool_item(scenario, f"tpl-{scenario.id}", PRACTICE)
            repo.add_pool_item(PRACTICE, scenario, item.model_copy(update={"checked": None}))
    assert repo.reserve_fill(PRACTICE, _reservation("kept", "tpl-kept"), _revision(repo), NOW)
    assert repo.reserve_fill(
        PRACTICE, _reservation("released", "tpl-released"), _revision(repo), NOW
    )
    assert repo.claim_audio(USER, "s-1", "first", NOW, NOW + timedelta(seconds=30))

    # The newer release's fields, everywhere.
    newer = _Newer()
    for raw in _scan(dynamodb):
        dynamodb.put_item(TableName=TABLE, Item=newer.item(raw))
    assert len(newer.placed) > 150

    # Phase two: this release carries on.
    _play(repo, steps[split:])
    repo.save_attempt(
        USER,
        Attempt(
            scenario_id="s-2",
            type=ScenarioType.WEB,
            verdict=Verdict.LEGITIMATE,
            correct=False,
            attempted_at=NOW,
        ),
        LearnerProfile(version=2),
        expected_version=1,
    )
    repo.release_fill(PRACTICE, "released", NOW)
    assert repo.reserve_fill(PRACTICE, _reservation("later", "tpl-later"), _revision(repo), NOW)
    judged = repo.revalidate_pool(PRACTICE)  # judges every item and adopts the parked two
    assert (judged.checked, judged.adopted) == (5, 2)
    later = NOW + timedelta(minutes=1)
    assert repo.claim_audio(USER, "s-1", "second", later, later + timedelta(seconds=30))

    stored = _stored_markers(dynamodb)
    lost = [p for p in newer.placed if p.name not in stored]
    # Every marker still stored holds exactly the value the newer release wrote, wherever
    # it is (a descriptor's is also in the round that served it): never altered.
    altered = [
        f"{p.kind} {p.path} in {p.item}: {stored[p.name]}"
        for p in newer.placed
        if p.name in stored and any(v != p.value for v in stored[p.name])
    ]
    assert not altered, "\n".join(altered)

    # Replaced or removed whole by design: the learner's day ledger and the day marks of a
    # new day (the ledger of bonuses and limits starts afresh each day); a reservation
    # released; a parked listing, removed on adoption (the index takes the item record's
    # own descriptor, whose fields are checked like every other here).
    def designed(p: Placed) -> bool:
        return (
            (p.item.endswith(" state") and p.kind in {"DayLedger", "DayMark"})
            or ("pending[" in p.item and ":released]" in p.item)
            or p.item.endswith("PARKED parked")
        )

    unexpected = [p for p in lost if not designed(p)]
    assert not unexpected, "\n".join(f"{p.kind} {p.path} in {p.item}" for p in unexpected)
    kinds = sorted({(p.kind, p.item.rsplit(" ", 1)[-1]) for p in lost})
    assert len([p for p in lost if p.item.endswith("PARKED parked")]) == 2
    assert all(k in {"DayLedger", "DayMark", "Reservation", "PoolItem"} for k, _ in kinds), kinds
    assert len(newer.placed) - len(lost) > 150
