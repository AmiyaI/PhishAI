"""No answer of POST /v1/waitlist says anything about whether an address is listed, and a
filled hidden field is answered exactly like a real request, through the real app and moto.

The reviews of the first version found that at one free slot a listed address left the
slot free and a new one took it, so the next answer (202 or 409) told whether the probed
address had been listed; and that a filled hidden field skipped the limits and the cap
(202 where a real request got 409 or 429). The property tests below run seeded request
sequences near the cap in worlds that differ only in which addresses are listed, or in
which requests fill the hidden field, and require the very same answers.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from random import Random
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


@dataclass(frozen=True, slots=True)
class Join:
    address: int  # an index into POOL
    network: int  # an index into NETWORKS
    honeypot: bool


def _answer(response: ApiResponse) -> tuple[int, Any, list[tuple[str, str]]]:
    return response.status, response.body, sorted(response.headers.items())


def _wipe(dynamodb: DynamoDBClient) -> None:
    for item in dynamodb.scan(TableName=TABLE)["Items"]:
        dynamodb.delete_item(TableName=TABLE, Key={"pk": item["pk"], "sk": item["sk"]})


def _seed(dynamodb: DynamoDBClient, count: int, listed: Sequence[str]) -> None:
    """The list as earlier joins left it: `count` admitted joins and these entries."""
    if count:
        dynamodb.put_item(
            TableName=TABLE,
            Item={
                "pk": {"S": WAITLIST_PK},
                "sk": {"S": WAITLIST_COUNT_SK},
                "count": {"N": str(count)},
            },
        )
    expires = int((NOW + timedelta(days=200)).timestamp())
    for address in listed:
        dynamodb.put_item(
            TableName=TABLE,
            Item={
                "pk": {"S": WAITLIST_PK},
                "sk": {"S": waitlist_entry_sort_key(address)},
                "joinedAt": {"S": "2026-06-01T08:00:00Z"},
                "consentVersion": {"S": "2026-11-25"},
                TTL_ATTRIBUTE: {"N": str(expires)},
            },
        )


def _run(
    api: Api,
    joins: Sequence[Join],
    *,
    count: int,
    listed: Sequence[str] = (),
    addresses: Sequence[str] = POOL,
    honeypots: Sequence[bool] | None = None,
) -> list[tuple[int, Any, list[tuple[str, str]]]]:
    _wipe(api.dynamodb)
    _seed(api.dynamodb, count, listed)
    answers = []
    for n, join in enumerate(joins):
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


def _cases() -> Iterator[tuple[int, list[Join], list[str]]]:
    """Seeded, so a failure reproduces: a starting count near the cap, a sequence of joins
    over a small pool of addresses (so repeats are common), and which of them are listed."""
    rng = Random(20261125)
    for _ in range(30):
        count = rng.randint(max(0, WAITLIST_MAX_ENTRIES - 3), WAITLIST_MAX_ENTRIES)
        joins = [
            Join(rng.randrange(len(POOL)), rng.randrange(len(NETWORKS)), rng.random() < 0.25)
            for _ in range(rng.randint(1, WAITLIST_GLOBAL_QUOTA + 2))
        ]
        listed = [a for a in POOL if rng.random() < 0.5][: max(0, count)]
        yield count, joins, listed


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb)


def test_no_sequence_of_answers_depends_on_which_addresses_are_listed(api: Api) -> None:
    for count, joins, listed in _cases():
        with_listed = _run(api, joins, count=count, listed=listed)
        none_listed = _run(api, joins, count=count)
        # Every request for an address no one has ever sent: nothing can be listed.
        fresh = [f"fresh{n}@example.org" for n in range(len(joins))]
        all_new = _run(api, joins, count=count, addresses=fresh)
        assert with_listed == none_listed == all_new, (count, joins, listed)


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
    for count, joins, listed in _cases():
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


@contextmanager
def _calls(dynamodb: DynamoDBClient) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(model: Any, **_: Any) -> None:
        seen.append(model.name)

    dynamodb.meta.events.register("before-call.dynamodb", record)
    try:
        yield seen
    finally:
        dynamodb.meta.events.unregister("before-call.dynamodb", record)


@pytest.mark.parametrize("count", [0, WAITLIST_MAX_ENTRIES - 1, WAITLIST_MAX_ENTRIES])
def test_new_listed_and_caught_requests_make_the_same_storage_calls(api: Api, count: int) -> None:
    """No timing path of its own: the same DynamoDB operations, in the same order, for a
    new address, a listed one and a filled hidden field, below, at and past the cap."""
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
    assert shapes[0] == ["TransactWriteItems", "TransactWriteItems", "GetItem"]
