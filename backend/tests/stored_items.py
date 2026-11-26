"""The raw-items probe: can this release read, and safely rewrite, what another release's
journey stored? (docs/architecture.md, Stored records, The raw-items probe.)

api/compatibility/stored-items.json holds every DynamoDB item a release's deterministic
journey (tests/stored_items_journey.py) left in the table, each attribute as DynamoDB
stores it (its typed value: S, N, M, L, SS, BOOL, NULL, B in base64). The release gate
loads that file into moto and hands it to the code of the release a rollback returns to:
this module's `read_back`, from that release's own tree. So the reader is always the
rollback target's own code, its adapter and services, never the candidate's idea of them.
It checks, item by item and attribute by attribute:

1. Every document (a model stored as JSON text, a map, a list of either) is read through
   this release's stored-model boundary and written back exactly as stored: no field
   lost, changed, retyped or added. This is what this release's adapter would write on
   its next rewrite of that item.
2. Every item is read through the adapter's own read paths: the learner, the served sets,
   the answer and module event logs, closed rounds, attempts, the profile, generated
   scenarios, quota counters, the pool (index, pages, records, parked descriptors), and
   the waitlist (the function's count, and the owner script's export and count).
3. The journey's read-only views are computed for its learners as the API computes them:
   progression, practice, fix-its, every page of the records export, reviews, the open
   round and the profile's progress.
4. A read-modify-write of each kind of document through the adapter's own write paths (a
   learner's state, the profile, the pool index's reservations, a waitlist entry) leaves
   the raw table unchanged except for what that operation legitimately changes.

Any failure names the item (its key) and the attribute that broke. Items under a key this
release never reads (a brand-new item type) are not its concern and are left alone.

Imports only the standard library, boto3, moto and phishai: the gate runs it in the
release's runtime environment plus its `probe` dependency group (moto), with no pytest.
`read_back(fixture)` is the stable entry point the gate calls
(.github/scripts/compat_probe.py); keep its name and argument.
"""

import base64
import contextlib
import importlib.util
import json
import os
import sys
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import boto3
from moto import mock_aws
from pydantic import BaseModel

from phishai.adapters import dynamodb as adapter
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain import persisted
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.profile import LearnerProfile, to_progress
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import Reservation, live_reservations
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy
from phishai.domain.waitlist import WaitlistEntry
from phishai.ports import LearnerWrite
from phishai.progression_service import ProgressionService
from phishai.quota_gate import QuotaGate

type Json = Any
type RawItem = dict[str, Any]

TABLE = "phishai-stored-items"
REGION = "us-east-1"
EXPECT = "readable"
# What the probe's own writes name, so they never collide with what the journey stored.
PROBE_ID = "stored-items-probe"
_SHOWN = 3  # lines of an error shown per problem
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


# The fixture's encoding: DynamoDB's own typed JSON, binary in base64, sets sorted.


def encode_value(value: Mapping[str, Any]) -> Json:
    ((kind, inner),) = value.items()
    match kind:
        case "B":
            return {"B": base64.b64encode(bytes(inner)).decode("ascii")}
        case "BS":
            return {"BS": sorted(base64.b64encode(bytes(v)).decode("ascii") for v in inner)}
        case "SS" | "NS":
            return {kind: sorted(inner)}
        case "M":
            return {"M": {k: encode_value(v) for k, v in sorted(inner.items())}}
        case "L":
            return {"L": [encode_value(v) for v in inner]}
        case _:
            return {kind: inner}


def decode_value(value: Mapping[str, Any]) -> Any:
    ((kind, inner),) = value.items()
    match kind:
        case "B":
            return {"B": base64.b64decode(inner)}
        case "BS":
            return {"BS": [base64.b64decode(v) for v in inner]}
        case "M":
            return {"M": {k: decode_value(v) for k, v in inner.items()}}
        case "L":
            return {"L": [decode_value(v) for v in inner]}
        case _:
            return {kind: inner}


def encode_item(item: Mapping[str, Any]) -> Json:
    return {name: encode_value(value) for name, value in sorted(item.items())}


def decode_item(item: Mapping[str, Any]) -> RawItem:
    return {name: decode_value(value) for name, value in item.items()}


def key_of(item: Mapping[str, Any]) -> tuple[str, str]:
    return item[adapter.PARTITION_KEY]["S"], item[adapter.SORT_KEY]["S"]


def scan(client: Any) -> list[RawItem]:
    """Every item of the table, in key order."""
    items: list[RawItem] = []
    kwargs: dict[str, Any] = {"TableName": TABLE}
    while True:
        page = client.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return sorted(items, key=key_of)
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def create_table(client: Any, name: str = TABLE) -> None:
    client.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": adapter.PARTITION_KEY, "AttributeType": "S"},
            {"AttributeName": adapter.SORT_KEY, "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": adapter.PARTITION_KEY, "KeyType": "HASH"},
            {"AttributeName": adapter.SORT_KEY, "KeyType": "RANGE"},
        ],
    )


@contextlib.contextmanager
def isolated_table() -> Iterator[Any]:
    """A moto DynamoDB table, with credentials that can reach nothing real."""
    names = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE")
    saved = {n: os.environ.get(n) for n in (*names, "AWS_DEFAULT_REGION")}
    os.environ.pop("AWS_SESSION_TOKEN", None)
    os.environ.pop("AWS_PROFILE", None)
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_DEFAULT_REGION"] = REGION
    try:
        with mock_aws():
            client = boto3.client("dynamodb", region_name=REGION)
            create_table(client)
            yield client
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


# Where this release keeps model documents, as its adapter writes them.


@dataclass(frozen=True)
class Layout:
    """An attribute that holds model documents: on which items (a sort key prefix, or the
    exact key), how (JSON text, a map, a list of either, a set of JSON texts), which model,
    and whether this release writes the map without its nulls (persisted.storage_document's
    exclude_none, as the adapter's _json does)."""

    partition: str  # "USER#" or "POOL#": a prefix of the partition key
    sort: str  # an exact sort key, or a prefix ending in "#"
    attribute: str
    encoding: str  # "json", "map", "json-list", "map-list", "json-set", "json-in-text"
    model: type[BaseModel]
    exclude_none: bool = False

    def holds(self, pk: str, sk: str) -> bool:
        if not pk.startswith(self.partition):
            return False
        return sk.startswith(self.sort) if self.sort.endswith("#") else sk == self.sort


LAYOUT: tuple[Layout, ...] = (
    Layout("USER#", adapter.PROGRESSION_SK, "state", "json", ln.LearnerState),
    Layout("USER#", adapter.ROUND_PREFIX, "record", "json", ln.ClosedRecord),
    Layout("USER#", adapter.ANSWERS_PREFIX, "entries", "json-list", AnswerEntry),
    Layout("USER#", adapter.MODULE_EVENTS_PREFIX, "entries", "json-list", ModuleEvent),
    Layout("USER#", "ATTEMPT#", "attempt", "map", Attempt, exclude_none=True),
    Layout("USER#", "PROFILE", "profile", "map", LearnerProfile, exclude_none=True),
    Layout("USER#", "SCENARIO#", "scenario", "map", Scenario, exclude_none=True),
    Layout("POOL#", adapter.POOL_INDEX_SK, "pending", "json-in-text", Reservation),
    Layout("POOL#", "INDEX#", "items", "map-list", PoolItem),
    Layout("POOL#", "ITEM#", "scenario", "map", Scenario, exclude_none=True),
    Layout("POOL#", "ITEM#", "item", "map", PoolItem),
    Layout("POOL#", adapter.POOL_PARKED_SK, "items", "json-set", PoolItem),
)


@dataclass(frozen=True)
class Document:
    """One stored model document: where it is, its model, and its stored form (the JSON
    text, or the map's typed value)."""

    pk: str
    sk: str
    attribute: str
    position: str  # "" for the attribute itself, "[n]" in a list, "{text}" in a set
    layout: Layout
    stored: Any

    @property
    def where(self) -> str:
        return f"{self.pk} {self.sk} {self.attribute}{self.position}"


def documents(items: Sequence[Mapping[str, Any]]) -> Iterator[Document]:
    """Every model document in the items, as this release lays them out. A malformed
    attribute (another encoding than this release's) is yielded as found; reading it is
    what fails."""
    for item in items:
        pk, sk = key_of(item)
        for layout in LAYOUT:
            if not layout.holds(pk, sk) or layout.attribute not in item:
                continue
            value = item[layout.attribute]
            match layout.encoding:
                case "map-list" if "L" in value:
                    for n, inner in enumerate(value["L"]):
                        yield Document(pk, sk, layout.attribute, f"[{n}]", layout, inner)
                case "json-list" if "L" in value:
                    for n, inner in enumerate(value["L"]):
                        yield Document(pk, sk, layout.attribute, f"[{n}]", layout, inner)
                case "json-set" if "SS" in value:
                    for n, text in enumerate(sorted(value["SS"])):
                        yield Document(pk, sk, layout.attribute, f"{{{n}}}", layout, {"S": text})
                case _:
                    yield Document(pk, sk, layout.attribute, "", layout, value)


def read(document: Document) -> Any:
    """The document read as this release's adapter reads it: a model, or (pending) a tuple
    of them."""
    layout, stored = document.layout, document.stored
    if layout.encoding in {"json", "json-list", "json-set"}:
        return persisted.read_json(layout.model, _text(stored))
    if layout.encoding == "json-in-text":
        return persisted.read_json_list(layout.model, _text(stored))
    return persisted.read_document(layout.model, _map(stored))


def rewritten(document: Document, model: Any) -> Any:
    """What this release writes for the document it read, in the same stored form. A null
    it writes for a field it declares as defaulting to null, where the stored document
    leaves the field out, is left out here too: to this release absent and null are one
    value (its maps are written without nulls, and the backfill removes a cleared
    `rejected`), so that is no change. Any other default it adds is one: a field the
    stored document lacks reads as its default, which may not be what the writer meant."""
    layout = document.layout
    if layout.encoding in {"json", "json-list", "json-set", "json-in-text"}:
        text = (
            persisted.storage_json_list(model)
            if layout.encoding == "json-in-text"
            else persisted.storage_json(model)
        )
        written = json.loads(text)
        _without_default_nulls(model, json.loads(_text(document.stored)), written)
        return {"S": json.dumps(written)}
    written = persisted.storage_document(model, exclude_none=layout.exclude_none)
    _without_default_nulls(model, _map(document.stored), written)
    return adapter._serializer.serialize(adapter._dynamo(written))


def _without_default_nulls(value: object, stored: Any, written: Any) -> None:
    if isinstance(value, BaseModel) and isinstance(stored, dict) and isinstance(written, dict):
        for name, info in type(value).model_fields.items():
            alias = info.alias or name
            if alias not in written or info.exclude:
                continue
            if alias not in stored:
                if written[alias] is None and not info.is_required() and info.default is None:
                    del written[alias]
                continue
            _without_default_nulls(getattr(value, name), stored[alias], written[alias])
    elif isinstance(value, Mapping) and isinstance(stored, dict) and isinstance(written, dict):
        for key, inner in value.items():
            text = str(getattr(key, "value", key))
            if text in stored and text in written:
                _without_default_nulls(inner, stored[text], written[text])
    elif isinstance(value, tuple | list) and isinstance(stored, list) and isinstance(written, list):
        for inner, s, w in zip(value, stored, written, strict=False):
            _without_default_nulls(inner, s, w)


def _text(value: Mapping[str, Any]) -> str:
    if set(value) != {"S"}:
        raise TypeError(f"stored as {_kind(value)}, this release stores JSON text (S)")
    text: str = value["S"]
    return text


def _map(value: Mapping[str, Any]) -> dict[str, Any]:
    if set(value) != {"M"}:
        raise TypeError(f"stored as {_kind(value)}, this release stores a map (M)")
    document: dict[str, Any] = adapter._number(adapter._deserializer.deserialize(dict(value)))  # type: ignore[arg-type]
    return document


def _kind(value: Mapping[str, Any]) -> str:
    return ", ".join(sorted(value)) or "nothing"


def models_in(value: object) -> Iterator[BaseModel]:
    """Each model object inside a value read from a document, at any depth."""
    if isinstance(value, BaseModel):
        yield value
        for name, field in type(value).model_fields.items():
            if not field.exclude:
                yield from models_in(getattr(value, name))
    elif isinstance(value, Mapping):
        for inner in value.values():
            yield from models_in(inner)
    elif isinstance(value, tuple | list | frozenset | set):
        for inner in value:
            yield from models_in(inner)


# Comparing stored values exactly: JSON text by its parsed value (key order means
# nothing), a number by its value (DynamoDB keeps one number for 1.0 and 1), every type
# kept apart (1 is not 1.0 in JSON text, a list is not a set).


def differences(stored: Any, written: Any, at: str = "") -> list[str]:
    """Paths at which two typed DynamoDB values (or JSON values) differ."""
    if isinstance(stored, Mapping) and isinstance(written, Mapping):
        if _typed(stored) and _typed(written):
            return _typed_differences(stored, written, at)
        return [
            p
            for key in sorted(set(stored) | set(written))
            for p in (
                [f"{at}/{key}: {'lost' if key not in written else 'added'}"]
                if key not in stored or key not in written
                else differences(stored[key], written[key], f"{at}/{key}")
            )
        ]
    if isinstance(stored, list) and isinstance(written, list):
        if len(stored) != len(written):
            return [f"{at or '/'}: {len(stored)} entries stored, {len(written)} written"]
        return [
            p
            for n, (s, w) in enumerate(zip(stored, written, strict=True))
            for p in differences(s, w, f"{at}/{n}")
        ]
    if type(stored) is not type(written) or stored != written:
        return [f"{at or '/'}: {_short(stored)} stored, {_short(written)} written"]
    return []


_TYPES = frozenset({"S", "N", "B", "SS", "NS", "BS", "M", "L", "NULL", "BOOL"})


def _typed(value: Mapping[str, Any]) -> bool:
    return len(value) == 1 and next(iter(value)) in _TYPES


def _typed_differences(  # noqa: PLR0911 (one return per DynamoDB type)
    stored: Mapping[str, Any], written: Mapping[str, Any], at: str
) -> list[str]:
    (kind,), (other,) = stored.keys(), written.keys()
    if kind != other:
        return [f"{at or '/'}: stored as {kind}, written as {other}"]
    s, w = stored[kind], written[kind]
    match kind:
        case "S" if s[:1] in "{[" and w[:1] in "{[":
            try:
                return differences(json.loads(s), json.loads(w), at)
            except ValueError:
                pass
        case "N":
            return [] if Decimal(s) == Decimal(w) else [f"{at or '/'}: {s} stored, {w} written"]
        case "NS":
            return (
                []
                if {Decimal(v) for v in s} == {Decimal(v) for v in w}
                else [f"{at or '/'}: set changed"]
            )
        case "SS" | "BS":
            return [] if set(s) == set(w) else [f"{at or '/'}: set changed"]
        case "M":
            return [
                p
                for key in sorted(set(s) | set(w))
                for p in (
                    [f"{at}/{key}: {'lost' if key not in w else 'added'}"]
                    if key not in s or key not in w
                    else _typed_differences(s[key], w[key], f"{at}/{key}")
                )
            ]
        case "L":
            if len(s) != len(w):
                return [f"{at or '/'}: {len(s)} entries stored, {len(w)} written"]
            return [
                p
                for n, (a, b) in enumerate(zip(s, w, strict=True))
                for p in _typed_differences(a, b, f"{at}/{n}")
            ]
    return [] if s == w else [f"{at or '/'}: {_short(s)} stored, {_short(w)} written"]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _error(error: BaseException) -> str:
    lines = [line for line in str(error).strip().splitlines() if line.strip()]
    shown = "; ".join(line.strip() for line in lines[:_SHOWN])
    return f"{type(error).__name__}: {shown}" if shown else type(error).__name__


def _where_failed(error: BaseException) -> str:
    """The innermost frame of ours that raised: which read path broke."""
    frames = [f for f in traceback.extract_tb(error.__traceback__) if "/phishai/" in f.filename]
    return f" (in {Path(frames[-1].filename).name}:{frames[-1].name})" if frames else ""


class Problems:
    """What failed, one line each, naming the item and attribute."""

    def __init__(self) -> None:
        self.found: list[str] = []

    def check(self, what: str, run: Callable[[], object]) -> Any:
        try:
            return run()
        except Exception as error:  # noqa: BLE001 - any refusal is the finding
            self.found.append(f"{what}: {_error(error)}{_where_failed(error)}")
            return None

    def add(self, line: str) -> None:
        self.found.append(line)


# 1. Every document, read and written back as stored.


def _document_rewrites(items: Sequence[RawItem], problems: Problems) -> None:
    for document in documents(items):
        model = problems.check(f"{document.where}: refused", partial(read, document))
        if model is None:
            continue
        written = problems.check(
            f"{document.where}: read but not writable", partial(rewritten, document, model)
        )
        if written is None:
            continue
        if changed := differences(document.stored, written):
            shown = "; ".join(changed[:_SHOWN]) + (
                f" and {len(changed) - _SHOWN} more" if len(changed) > _SHOWN else ""
            )
            problems.add(f"{document.where}: not written back as stored: {shown}")


# 2. Every item through the adapter's read paths.


@dataclass(frozen=True)
class Stored:
    """The fixture's items by key, and what the journey says about them."""

    items: tuple[RawItem, ...]
    now: datetime
    viewers: tuple[str, ...]

    def keys(self, pk_prefix: str, sk_prefix: str = "") -> list[tuple[str, str]]:
        return [
            (pk, sk)
            for pk, sk in (key_of(i) for i in self.items)
            if pk.startswith(pk_prefix) and sk.startswith(sk_prefix)
        ]

    def users(self) -> list[str]:
        return sorted(
            {
                pk.removeprefix("USER#")
                for pk, sk in self.keys("USER#")
                if not pk.startswith("USER#waitlist:")
            }
        )

    def item(self, pk: str, sk: str) -> RawItem | None:
        return next((i for i in self.items if key_of(i) == (pk, sk)), None)


def _reads(repo: DynamoRepository, client: Any, stored: Stored, problems: Problems) -> None:
    for user in stored.users():
        at = f"USER#{user}"
        if stored.item(at, adapter.PROGRESSION_SK) is not None:
            state = problems.check(
                f"{at} {adapter.PROGRESSION_SK} state: get_learner",
                partial(repo.get_learner, user),
            )
            if state is not None:
                _learner_reads(repo, user, state, stored, problems)
        for _, sk in stored.keys(f"{at}", adapter.ROUND_PREFIX):
            round_id = sk.removeprefix(adapter.ROUND_PREFIX)
            problems.check(
                f"{at} {sk} record: get_closed_round",
                partial(_found_by, repo.get_closed_round, user, round_id),
            )
        for _, sk in stored.keys(at, "ATTEMPT#"):
            problems.check(
                f"{at} {sk} attempt: get_attempt",
                partial(_found_by, repo.get_attempt, user, sk.removeprefix("ATTEMPT#")),
            )
        if stored.item(at, "PROFILE") is not None:
            problems.check(
                f"{at} PROFILE profile: get_profile",
                partial(_progress, repo, user),
            )
        for _, sk in stored.keys(at, "SCENARIO#"):
            problems.check(
                f"{at} {sk} scenario: get_scenario",
                partial(_found_by, repo.get_scenario, user, sk.removeprefix("SCENARIO#")),
            )
    _quota_reads(repo, stored, problems)
    _pool_reads(repo, stored, problems)
    _waitlist_reads(repo, client, stored, problems)


def _found_by(read: Callable[..., object], *key: Any) -> object:
    return _found(read(*key))


def _progress(repo: DynamoRepository, user: str) -> object:
    return to_progress(repo.get_profile(user))


def _found(value: object) -> object:
    if value is None:
        raise LookupError("not found by this release")
    return value


def _learner_reads(
    repo: DynamoRepository, user: str, state: ln.LearnerState, stored: Stored, problems: Problems
) -> None:
    at = f"USER#{user}"
    problems.check(
        f"{at} {adapter.SERVED_PREFIX}*: get_served",
        lambda: repo.get_served(user, state.served_count),
    )
    answers = problems.check(
        f"{at} {adapter.ANSWERS_PREFIX}* entries: get_answer_log",
        lambda: repo.get_answer_log(user, 0, state.answer_log_count),
    )
    events = problems.check(
        f"{at} {adapter.MODULE_EVENTS_PREFIX}* entries: get_module_events",
        lambda: repo.get_module_events(user, 0, state.module_event_count),
    )
    if user in stored.viewers:
        # The journey's learners are whole: their logs hold exactly what their state counts.
        if answers is not None and len(answers) != state.answer_log_count:
            problems.add(
                f"{at} {adapter.ANSWERS_PREFIX}* entries: {len(answers)} read,"
                f" the state counts {state.answer_log_count}"
            )
        if events is not None and len(events) != state.module_event_count:
            problems.add(
                f"{at} {adapter.MODULE_EVENTS_PREFIX}* entries: {len(events)} read,"
                f" the state counts {state.module_event_count}"
            )


def _quota_reads(repo: DynamoRepository, stored: Stored, problems: Problems) -> None:
    kinds = {k.value: k for k in QuotaKind}
    for pk, sk in stored.keys("USER#", "QUOTA#"):
        kind, _, day = sk.removeprefix("QUOTA#").partition("#")
        if kind not in kinds:
            continue  # a kind this release never counts, so never reads
        user = pk.removeprefix("USER#")
        problems.check(
            f"{pk} {sk} count: quota_counts",
            partial(repo.quota_counts, user, kinds[kind], day),
        )


def _pool_reads(repo: DynamoRepository, stored: Stored, problems: Problems) -> None:
    for use in ItemUse:
        pk = adapter.pool_pk(use)
        index = stored.item(pk, adapter.POOL_INDEX_SK)
        if index is None:
            continue
        snapshot = problems.check(
            f"{pk} {adapter.POOL_INDEX_SK} (and its pages): get_pool",
            partial(repo.get_pool, use),
        )
        if snapshot is not None:
            parked = stored.item(pk, adapter.POOL_PARKED_SK) or {}
            listed = len(parked.get("items", {}).get("SS", []))
            if len(snapshot.items) < snapshot.count:
                problems.add(
                    f"{pk} INDEX#*: {snapshot.count - len(snapshot.items)} of"
                    f" {snapshot.count} indexed descriptors left out of what is read"
                )
            if len(snapshot.items) > snapshot.count + listed:
                problems.add(
                    f"{pk}: more descriptors read than the index counts and the parked list holds"
                )
        for _, sk in stored.keys(pk, "ITEM#"):
            problems.check(
                f"{pk} {sk} scenario, item: get_pool_entry",
                partial(_found_by, repo.get_pool_entry, use, sk.removeprefix("ITEM#")),
            )


def _waitlist_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "phishai_waitlist_script", SCRIPTS / "waitlist.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("scripts/waitlist.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _waitlist_reads(
    repo: DynamoRepository, client: Any, stored: Stored, problems: Problems
) -> None:
    pk = adapter.WAITLIST_PK
    if not stored.keys(pk):
        return
    script = _waitlist_script()
    count = problems.check(
        f"{pk} {adapter.WAITLIST_COUNT_SK} count: the function's count", repo._count_after
    )
    if stored.item(pk, adapter.WAITLIST_COUNT_SK) is not None and count is None:
        problems.add(f"{pk} {adapter.WAITLIST_COUNT_SK} count: not read")
    problems.check(
        f"{pk} {adapter.WAITLIST_COUNT_SK} count: the owner script's count",
        lambda: script.stored_count(client, TABLE),
    )
    exported = problems.check(
        f"{pk} ENTRY#*: the owner script's export",
        lambda: list(script.entries(client, TABLE, stored.now)),
    )
    if exported is not None:
        found = {f"ENTRY#{e.email}" for e in exported}
        for _, sk in stored.keys(pk, "ENTRY#"):
            item = stored.item(pk, sk) or {}
            expires = int(item.get(adapter.TTL_ATTRIBUTE, {}).get("N", "0"))
            if expires > stored.now.timestamp() and sk not in found:
                problems.add(f"{pk} {sk}: kept, but not in the owner script's export")


# 3. The journey's read-only views, as the API computes them.


class _Unused:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"a read-only view called {name}")


class _NoAudio:
    url_ttl_seconds = 60

    def exists(self, owner: str, scenario_id: str) -> bool:
        return False

    def synthesize(self, owner: str, scenario_id: str, text: str) -> None:
        raise AssertionError("a read-only view rendered audio")

    def presign(self, owner: str, scenario_id: str) -> str:
        raise AssertionError("a read-only view signed a link")


def _service(repo: DynamoRepository, now: datetime) -> ProgressionService:
    every = QuotaPolicy({k: QuotaLimits(per_user=1, global_=1) for k in QuotaKind})
    return ProgressionService(
        store=repo,
        generator=_Unused(),
        quota=QuotaGate(repo, every, lambda: now),  # reads the counters, never counts
        clock=lambda: now,
        rng=Random(0),
        new_id=lambda: PROBE_ID,
        sleep=lambda _: None,
        audio=_NoAudio(),
        filler_daily_quota=1,
    )


def _dumped(view: object) -> object:
    """A view as a response carries it: serialized, as the API serializes it."""
    if isinstance(view, BaseModel):
        return view.model_dump(mode="json", by_alias=True)
    if isinstance(view, list):
        return [_dumped(v) for v in view]
    return view


def _views(repo: DynamoRepository, stored: Stored, problems: Problems) -> None:
    service = _service(repo, stored.now)
    for user in stored.viewers:
        at = f"USER#{user}"
        views: dict[str, Callable[[], object]] = {
            "getProgression": partial(service.progression, user),
            "practice": partial(service.practice, user),
            "getFixIts": partial(service.fix_its, user),
            "listReviewItems": partial(service.reviews, user),
            "getLearnerRecords (every page)": partial(_every_record_page, service, user),
            "getCurrentRound": partial(_open_round, service, user),
            "getProgress": partial(_progress, repo, user),
        }
        for name, view in views.items():
            problems.check(f"{at}: the view {name}", partial(_dumped_view, view))


def _dumped_view(view: Callable[[], object]) -> object:
    return _dumped(view())


def _every_record_page(service: ProgressionService, user: str) -> list[object]:
    pages: list[object] = []
    cursor: str | None = None
    for _ in range(10_000):
        page = service.records(user, cursor)
        pages.append(_dumped(page))
        cursor = page.next_cursor
        if cursor is None:
            return pages
    raise RuntimeError("the records export never ended")


def _open_round(service: ProgressionService, user: str) -> object:
    try:
        return service.current_round(user)
    except ln.RoundNotOpenError:
        return None


# 4. Read-modify-writes through the adapter's write paths.


@dataclass(frozen=True)
class Allowed:
    """What one read-modify-write may change on an item: attributes, and fields at the top
    of a JSON document attribute (its own version)."""

    attributes: frozenset[str] = frozenset()
    fields: Mapping[str, frozenset[str]] | None = None
    check: Callable[[RawItem, RawItem], list[str]] | None = None


@dataclass(frozen=True)
class _Rewrite:
    """One read-modify-write: what it is, how it runs, what it may change (by item key)
    and the items it may create."""

    what: str
    run: Callable[[], object]
    allowed: Mapping[tuple[str, str], Allowed]
    created: frozenset[tuple[str, str]] = frozenset()


def _planned_rewrites(repo: DynamoRepository, stored: Stored) -> Iterator[_Rewrite]:
    version = frozenset({"version"})
    for user in stored.users():
        at = f"USER#{user}"
        if stored.item(at, adapter.PROGRESSION_SK) is not None:
            yield _Rewrite(
                f"{at} {adapter.PROGRESSION_SK}: rewrite through save_learner",
                partial(_rewrite_learner, repo, user),
                {(at, adapter.PROGRESSION_SK): Allowed(version, {"state": version})},
            )
        if stored.item(at, "PROFILE") is not None:
            yield _Rewrite(
                f"{at} PROFILE: rewrite through save_attempt",
                partial(_rewrite_profile, repo, user, stored.now),
                {(at, "PROFILE"): Allowed(version, {"profile": version})},
                frozenset({(at, f"ATTEMPT#{PROBE_ID}")}),
            )
    for use in ItemUse:
        pk = adapter.pool_pk(use)
        if stored.item(pk, adapter.POOL_INDEX_SK) is not None:
            yield _Rewrite(
                f"{pk} {adapter.POOL_INDEX_SK} pending: reserve_fill then release_fill",
                partial(_rewrite_reservations, repo, use, stored.now),
                {
                    (pk, adapter.POOL_INDEX_SK): Allowed(
                        frozenset({"rev", "pending"}), check=_reservations_kept(stored.now)
                    )
                },
            )
    for pk, sk in stored.keys(adapter.WAITLIST_PK, "ENTRY#")[:1]:
        yield _Rewrite(
            f"{pk} {sk}: a repeat join through admit_waitlist_join",
            partial(_rewrite_waitlist, repo, sk.removeprefix("ENTRY#"), stored.now),
            {
                (pk, sk): Allowed(frozenset({adapter.WAITLIST_REVISION_ATTRIBUTE})),
                (pk, adapter.WAITLIST_COUNT_SK): Allowed(
                    frozenset({adapter.WAITLIST_COUNT_ATTRIBUTE})
                ),
            },
        )


def _rewrites(repo: DynamoRepository, client: Any, stored: Stored, problems: Problems) -> None:
    before = {key_of(i): i for i in scan(client)}
    allowed: dict[tuple[str, str], Allowed] = {}
    created: set[tuple[str, str]] = set()
    for rewrite in _planned_rewrites(repo, stored):
        if problems.check(rewrite.what, rewrite.run) is not None:
            allowed |= rewrite.allowed
            created |= rewrite.created
    after = {key_of(i): i for i in scan(client)}
    for key in sorted(before.keys() | after.keys()):
        where = f"{key[0]} {key[1]}"
        if key not in after:
            problems.add(f"{where}: deleted by this release's read-modify-write")
        elif key not in before and key not in created:
            problems.add(f"{where}: created by this release's read-modify-write")
        elif key in before:
            changes = _item_changes(before[key], after[key], allowed.get(key, Allowed()))
            problems.found += [f"{where} {line}" for line in changes]


def _item_changes(before: RawItem, after: RawItem, allowed: Allowed) -> list[str]:
    found: list[str] = []
    for name in sorted(before.keys() | after.keys()):
        if name in allowed.attributes:
            continue
        if name not in after:
            found.append(f"{name}: removed by a rewrite")
            continue
        if name not in before:
            found.append(f"{name}: added by a rewrite")
            continue
        ignored = (allowed.fields or {}).get(name)
        if ignored is not None and set(before[name]) == set(after[name]) == {"S"}:
            old = {k: v for k, v in json.loads(before[name]["S"]).items() if k not in ignored}
            new = {k: v for k, v in json.loads(after[name]["S"]).items() if k not in ignored}
            changed = differences(old, new)
        elif ignored is not None and set(before[name]) == set(after[name]) == {"M"}:
            old_map = {k: v for k, v in before[name]["M"].items() if k not in ignored}
            new_map = {k: v for k, v in after[name]["M"].items() if k not in ignored}
            changed = _typed_differences({"M": old_map}, {"M": new_map}, "")
        else:
            changed = _typed_differences(before[name], after[name], "")
        found += [f"{name}: changed by a rewrite: {line}" for line in changed[:_SHOWN]]
    if allowed.check is not None:
        found += allowed.check(before, after)
    return found


def _rewrite_learner(repo: DynamoRepository, user: str) -> bool:
    state = repo.get_learner(user)
    repo.save_learner(
        user,
        LearnerWrite(
            state=state.model_copy(update={"version": state.version + 1}),
            expected_version=state.version,
            answers_from=state.answer_log_count,
            events_from=state.module_event_count,
        ),
    )
    return True


def _rewrite_profile(repo: DynamoRepository, user: str, now: datetime) -> bool:
    profile = repo.get_profile(user)
    attempt = Attempt(
        scenario_id=PROBE_ID,
        type=ScenarioType.EMAIL,
        verdict=Verdict.PHISHING,
        correct=True,
        attempted_at=now,
    )
    repo.save_attempt(
        user, attempt, profile.model_copy(update={"version": profile.version + 1}), profile.version
    )
    return True


def _rewrite_reservations(repo: DynamoRepository, use: ItemUse, now: datetime) -> bool:
    snapshot = repo.get_pool(use)
    probe = Reservation(
        template_id=PROBE_ID,
        verdict=Verdict.PHISHING,
        channel=ScenarioType.EMAIL,
        tier=1,
        token=PROBE_ID,
        expires_at=now + timedelta(minutes=1),
    )
    if not repo.reserve_fill(use, probe, snapshot.revision, now):
        raise RuntimeError("the probe's reservation was refused")
    repo.release_fill(use, PROBE_ID, now)
    return True


def _reservations_kept(now: datetime) -> Callable[[RawItem, RawItem], list[str]]:
    """The index after reserving and releasing one fill: the revision moved on, and its
    reservations are those it held that were still live, each written back as stored
    (a lapsed one is dropped, as every write of the index drops it)."""

    def check(before: RawItem, after: RawItem) -> list[str]:
        stored = json.loads(before.get("pending", {}).get("S", "[]"))
        kept = json.loads(after["pending"]["S"])
        held = persisted.read_json_list(Reservation, json.dumps(stored))
        live = {r.token for r in live_reservations(held, now)}
        expected = [d for d, r in zip(stored, held, strict=True) if r.token in live]
        return [
            f"pending: changed by a rewrite: {line}"
            for line in differences(expected, kept)[:_SHOWN]
        ]

    return check


def _rewrite_waitlist(repo: DynamoRepository, email: str, now: datetime) -> bool:
    entry = WaitlistEntry(email=email, joined_at=now, consent_version="probe", source=None)
    admission = repo.admit_waitlist_join(entry, max_entries=2**31, store=True)
    if not admission.admitted:
        raise RuntimeError("the repeat join was not admitted")
    return True


# The entry point.


def read_back(fixture: Mapping[str, Any]) -> list[str]:
    """Every problem this release has reading, and safely rewriting, the items of a
    stored-items fixture; empty when it has none."""
    if fixture.get("expect") != EXPECT:
        return [f'the stored-items file must say "expect": "{EXPECT}"']
    items = tuple(decode_item(i) for i in fixture["items"])
    stored = Stored(
        items=items,
        now=datetime.fromisoformat(fixture["now"]).astimezone(UTC),
        viewers=tuple(fixture.get("viewers", ())),
    )
    problems = Problems()
    with isolated_table() as client:
        for item in items:
            client.put_item(TableName=TABLE, Item=item)
        repo = DynamoRepository(client, TABLE, sleep=lambda _: None)
        _document_rewrites(items, problems)
        _reads(repo, client, stored, problems)
        _views(repo, stored, problems)
        _rewrites(repo, client, stored, problems)
    return problems.found


def main(argv: Sequence[str]) -> int:
    """python -m tests.stored_items FIXTURE: print each problem; exit 1 when any."""
    found = read_back(json.loads(Path(argv[0]).read_text()))
    for line in found:
        sys.stdout.write(f"{line}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
