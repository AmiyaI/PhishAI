"""No answer of POST /v1/waitlist says anything about whether an address is listed, and a
filled hidden field is answered exactly like a real request, through the real app and moto.

The reviews of the first version found that at one free slot a listed address left the
slot free and a new one took it, so the next answer (202 or 409) told whether the probed
address had been listed; and that a filled hidden field skipped the limits and the cap
(202 where a real request got 409 or 429). The second round found the same signal across
the owner's maintenance: a recount set the count to the addresses stored, so after it the
next answer again told whether a probed address had been listed. The property tests below
run seeded sequences of requests and of every maintenance operation of
scripts/waitlist.py (and TTL) near the cap, in worlds that differ only in which addresses
are listed, or in which requests fill the hidden field, and require the very same answers.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

import importlib.util
import io
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    TTL_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_PK,
    waitlist_entry_sort_key,
)
from tests.api.harness import (
    NOW,
    WAITLIST_GLOBAL_QUOTA,
    WAITLIST_MAX_ENTRIES,
    Api,
    ApiResponse,
    build_api,
)
from tests.conftest import TABLE

POOL = [f"pool{n}@example.com" for n in range(4)]
NETWORKS = ["198.51.100.10", "198.51.100.11", "203.0.113.12", "2001:db8:aa::1"]
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "waitlist.py"
# Every maintenance operation of scripts/waitlist.py, and DynamoDB TTL. `count` and
# `export` only read; the rest change what is stored or whether joins are admitted.
MAINTENANCE = ("count", "export", "delete", "purge", "ttl", "close", "reopen", "reset")


@dataclass(frozen=True, slots=True)
class Join:
    address: int  # an index into POOL
    network: int  # an index into NETWORKS
    honeypot: bool


@dataclass(frozen=True, slots=True)
class Maintain:
    operation: str  # one of MAINTENANCE
    address: int = 0  # for delete, an index into POOL


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("waitlist_script_privacy", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OPERATOR = _load_script()


def _answer(response: ApiResponse) -> tuple[int, Any, list[tuple[str, str]]]:
    return response.status, response.body, sorted(response.headers.items())


def _wipe(dynamodb: DynamoDBClient) -> None:
    for item in dynamodb.scan(TableName=TABLE)["Items"]:
        dynamodb.delete_item(TableName=TABLE, Key={"pk": item["pk"], "sk": item["sk"]})


def _seed(
    dynamodb: DynamoDBClient, count: int, listed: Sequence[str], expired: Sequence[str] = ()
) -> None:
    """The list as earlier joins left it: `count` admitted joins and these entries, those
    in `expired` past their expiry but not yet deleted by TTL."""
    if count:
        dynamodb.put_item(
            TableName=TABLE,
            Item={
                "pk": {"S": WAITLIST_PK},
                "sk": {"S": WAITLIST_COUNT_SK},
                "count": {"N": str(count)},
            },
        )
    for n, address in enumerate(listed):
        days = -2 if address in expired else 200
        dynamodb.put_item(
            TableName=TABLE,
            Item={
                "pk": {"S": WAITLIST_PK},
                "sk": {"S": waitlist_entry_sort_key(address)},
                "joinedOn": {"S": "2026-06-01"},
                "consentVersion": {"S": "2026-11-25"},
                "source": {"S": ""},
                "revision": {"S": f"{n:032x}"},
                TTL_ATTRIBUTE: {"N": str(int((NOW + timedelta(days=days)).timestamp()))},
            },
        )


def _maintain(dynamodb: DynamoDBClient, step: Maintain, exports: list[Any]) -> None:
    """One maintenance operation, as the owner runs it. Its own output (which only the
    owner sees, and which may well say whether an address was listed) is discarded: only
    the public answers after it are compared."""
    if step.operation == "count":
        OPERATOR.stored_count(dynamodb, TABLE)
    elif step.operation == "export":
        out = io.StringIO()
        OPERATOR.export_csv(list(OPERATOR.entries(dynamodb, TABLE, NOW)), out)
        out.seek(0)
        exports.append(OPERATOR.read_export(out))
    elif step.operation == "delete":
        OPERATOR.delete(dynamodb, TABLE, POOL[step.address])
    elif step.operation == "purge" and exports:
        OPERATOR.purge(dynamodb, TABLE, exports.pop(0))
    elif step.operation == "ttl":
        kept = {e.email for e in OPERATOR.entries(dynamodb, TABLE, NOW)}
        for item in dynamodb.scan(TableName=TABLE)["Items"]:
            sk = item["sk"]["S"]
            if sk.startswith("ENTRY#") and sk.removeprefix("ENTRY#") not in kept:
                dynamodb.delete_item(TableName=TABLE, Key={"pk": item["pk"], "sk": item["sk"]})
    elif step.operation in {"close", "reopen"}:
        OPERATOR.set_closed(dynamodb, TABLE, closed=step.operation == "close")
    elif step.operation == "reset":
        with suppress(OPERATOR.ListOpenError):
            OPERATOR.reset(dynamodb, TABLE)


def _run(
    api: Api,
    joins: Sequence[Join | Maintain],
    *,
    count: int,
    listed: Sequence[str] = (),
    expired: Sequence[str] = (),
    addresses: Sequence[str] = POOL,
    honeypots: Sequence[bool] | None = None,
) -> list[tuple[int, Any, list[tuple[str, str]]]]:
    _wipe(api.dynamodb)
    _seed(api.dynamodb, count, listed, expired)
    answers = []
    exports: list[Any] = []
    for n, join in enumerate(joins):
        if isinstance(join, Maintain):
            _maintain(api.dynamodb, join, exports)
            continue
        honeypot = join.honeypot if honeypots is None else honeypots[n]
        body: dict[str, object] = {
            "email": addresses[join.address] if addresses is POOL else addresses[n],
            "consentVersion": "2026-11-25",
        }
        if honeypot:
            body["website"] = "https://spam.example"
        response = api.call(
            "joinWaitlist", user=None, json_body=body, source_ip=NETWORKS[join.network]
        )
        answers.append(_answer(response))
    return answers


def _cases(
    *, maintenance: bool = False
) -> Iterator[tuple[int, list[Join | Maintain], list[str], list[str]]]:
    """Seeded, so a failure reproduces: a starting count near the cap, a sequence of joins
    over a small pool of addresses (so repeats are common), with maintenance operations
    in between when asked, and which addresses are listed (some of them past their expiry,
    not yet deleted by TTL)."""
    rng = Random(20261125 + maintenance)
    for _ in range(30):
        count = rng.randint(max(0, WAITLIST_MAX_ENTRIES - 3), WAITLIST_MAX_ENTRIES)
        steps: list[Join | Maintain] = []
        for _ in range(rng.randint(1, WAITLIST_GLOBAL_QUOTA + 2)):
            while maintenance and rng.random() < 0.5:
                steps.append(Maintain(rng.choice(MAINTENANCE), rng.randrange(len(POOL))))
            steps.append(
                Join(rng.randrange(len(POOL)), rng.randrange(len(NETWORKS)), rng.random() < 0.25)
            )
        listed = [a for a in POOL if rng.random() < 0.5][: max(0, count)]
        expired = [a for a in listed if rng.random() < 0.3]
        yield count, steps, listed, expired


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb)


def test_no_sequence_of_answers_depends_on_which_addresses_are_listed(api: Api) -> None:
    for count, joins, listed, expired in _cases():
        with_listed = _run(api, joins, count=count, listed=listed, expired=expired)
        none_listed = _run(api, joins, count=count)
        # Every request for an address no one has ever sent: nothing can be listed.
        fresh = [f"fresh{n}@example.org" for n in range(len(joins))]
        all_new = _run(api, joins, count=count, addresses=fresh)
        assert with_listed == none_listed == all_new, (count, joins, listed)


def test_no_sequence_of_answers_depends_on_what_is_listed_across_maintenance(api: Api) -> None:
    """The same, with every maintenance operation (and TTL) between the requests: none of
    them may let a later answer depend on which addresses were listed."""
    for count, steps, listed, expired in _cases(maintenance=True):
        with_listed = _run(api, steps, count=count, listed=listed, expired=expired)
        none_listed = _run(api, steps, count=count)
        assert with_listed == none_listed, (count, steps, listed, expired)


@pytest.mark.parametrize("operation", MAINTENANCE)
def test_the_probe_across_one_maintenance_operation_learns_nothing(
    api: Api, operation: str
) -> None:
    """Codex's round two reproduction, for every operation: cap 4, three entries, join a
    target, the owner runs maintenance, join a fresh address. Across a recount the second
    answer was 202 when the target had been listed and 409 when not."""
    others = POOL[1:]
    probe: list[Join | Maintain] = [Join(0, 0, False), Maintain(operation, 0), Join(1, 1, False)]
    target_listed = _run(api, probe, count=WAITLIST_MAX_ENTRIES - 1, listed=[POOL[0], *others[:2]])
    target_unlisted = _run(api, probe, count=WAITLIST_MAX_ENTRIES - 1, listed=others)
    assert target_listed == target_unlisted


def test_the_probe_at_one_free_slot_learns_nothing(api: Api) -> None:
    """The reviewers' sequence: with one slot left, probe an address, then send a fresh
    one. The second answer was 202 after a listed probe and 409 after a new one."""
    probe = [Join(0, 0, False), Join(1, 1, False)]
    listed = _run(api, probe, count=WAITLIST_MAX_ENTRIES - 1, listed=[POOL[0]])
    unlisted = _run(api, probe, count=WAITLIST_MAX_ENTRIES - 1)
    assert listed == unlisted
    assert [a[0] for a in listed] == [202, 409]


def test_a_filled_hidden_field_is_answered_exactly_like_a_real_request(api: Api) -> None:
    """Near the cap and past the daily limits alike: the same answers whichever requests
    fill the hidden field, so a program cannot tell it was caught or use the field to get
    around the limits."""
    rng = Random(7)
    for count, joins, listed, _ in _cases():
        real = _run(api, joins, count=count, listed=listed, honeypots=[False] * len(joins))
        flipped = [rng.random() < 0.5 for _ in joins]
        mixed = _run(api, joins, count=count, listed=listed, honeypots=flipped)
        caught = _run(api, joins, count=count, listed=listed, honeypots=[True] * len(joins))
        assert real == mixed == caught, (count, joins, listed, flipped)


def test_a_filled_hidden_field_stores_no_address(api: Api) -> None:
    _run(api, [Join(0, 0, True), Join(1, 1, True)], count=0)
    entries = api.dynamodb.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk AND begins_with(sk, :entry)",
        ExpressionAttributeValues={":pk": {"S": WAITLIST_PK}, ":entry": {"S": "ENTRY#"}},
    )["Items"]
    assert entries == []


def _shape(operation: str, params: dict[str, Any]) -> Any:
    """What a storage call does, without the values that name the address or are random
    (the key's sort key, the revision): the operation and, for a transaction, each item's
    operation class, partition, expressions and attribute names."""
    if operation == "TransactWriteItems":
        shape = []
        for item in params["TransactItems"]:
            (kind, body), *_ = item.items()
            shape.append(
                (
                    kind,
                    body["Key"]["pk"]["S"],
                    body.get("UpdateExpression"),
                    body.get("ConditionExpression"),
                    body.get("ExpressionAttributeNames"),
                    sorted(body.get("ExpressionAttributeValues", {})),
                )
            )
        return operation, shape
    return operation, params.get("Key"), params.get("ConsistentRead")


@contextmanager
def _calls(dynamodb: DynamoDBClient) -> Iterator[list[Any]]:
    seen: list[Any] = []

    def record(model: Any, params: dict[str, Any], **_: Any) -> None:
        seen.append(_shape(model.name, params))

    dynamodb.meta.events.register("provide-client-params.dynamodb", record)
    try:
        yield seen
    finally:
        dynamodb.meta.events.unregister("provide-client-params.dynamodb", record)


@pytest.mark.parametrize("count", [0, WAITLIST_MAX_ENTRIES - 1, WAITLIST_MAX_ENTRIES])
def test_new_listed_and_caught_requests_make_the_same_storage_operations_and_expressions(
    api: Api, count: int
) -> None:
    """No timing path of its own: the same DynamoDB operations in the same order, and in
    each transaction the same operation classes (an Update of the count, then an Update
    of the entry or the discarded item) with the same expressions, for a new address, a
    listed one and a filled hidden field, below, at and past the cap."""
    shapes = []
    for listed, honeypot in (([], False), ([POOL[0]], False), ([], True)):
        _wipe(api.dynamodb)
        _seed(api.dynamodb, count, listed)
        body: dict[str, object] = {"email": POOL[0], "consentVersion": "2026-11-25"}
        if honeypot:
            body["website"] = "filled"
        with _calls(api.dynamodb) as seen:
            api.call("joinWaitlist", user=None, json_body=body, source_ip=NETWORKS[0])
        shapes.append(seen)
    assert shapes[0] == shapes[1] == shapes[2]
    operations = [shape[0] for shape in shapes[0]]
    assert operations == ["TransactWriteItems", "TransactWriteItems", "GetItem"]
    admission = shapes[0][1][1]
    assert [(kind, pk) for kind, pk, *_ in admission] == [
        ("Update", "WAITLIST"),
        ("Update", "WAITLIST"),
    ]
