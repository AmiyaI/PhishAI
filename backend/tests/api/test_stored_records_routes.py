"""Stored records written by a newer release, through the real app on moto
(phishai.domain.stored, docs/architecture.md, Stored records): every route reads them,
nothing this release does not know reaches a response, and its writes keep every field it
does not know."""

import json
import random
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    PROGRESSION_SK,
    DynamoRepository,
    _key,
    answer_log_sort_key,
    pool_page_sort_key,
    pool_pk,
)
from phishai.domain.persisted import read_json
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from tests.api.harness import USER, Api, build_api
from tests.api.test_progression_routes import ROUND, SCENARIOS, _answer, _item_ids, _start, _truth
from tests.conftest import TABLE
from tests.pool_templates import demo_template
from tests.stored_records import with_unknown_fields

SECRET = "secretFuture"


@pytest.fixture
def seeded_api(dynamodb: DynamoDBClient) -> Api:
    """The app over the 15 demo scenarios as the practice pool."""
    api = build_api(dynamodb)
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    for scenario in SCENARIOS.values():
        item = pool_item(scenario, demo_template(scenario), ItemUse.PRACTICE)
        repo.add_pool_item(ItemUse.PRACTICE, scenario, item)
    return api


def _state_item(api: Api) -> dict[str, Any]:
    return dict(
        api.dynamodb.get_item(TableName=TABLE, Key=_key(f"USER#{USER}", PROGRESSION_SK))["Item"]
    )


def _rewrite_state(api: Api, change: Any) -> None:
    """Store the learner as a newer release would: `change` maps this release's stored
    document to the newer one."""
    item = _state_item(api)
    state = read_json(ln.LearnerState, item["state"]["S"])
    item["state"] = {"S": json.dumps(change(state))}
    api.dynamodb.put_item(TableName=TABLE, Item=item)


def _newer_everywhere(state: ln.LearnerState) -> dict[str, Any]:
    return with_unknown_fields(state, random.Random(7), prefix=SECRET)[1]


def _newer_pool_pages(api: Api) -> None:
    """Every descriptor of the practice pool's first page gets a field this release lacks."""
    key = _key(pool_pk(ItemUse.PRACTICE), pool_page_sort_key(0))
    page = api.dynamodb.get_item(TableName=TABLE, Key=key)["Item"]
    for entry in page["items"]["L"]:
        entry["M"][f"{SECRET}Quality"] = {"M": {"reviewed": {"BOOL": True}}}
    api.dynamodb.put_item(TableName=TABLE, Item=page)


def _secret_names(value: Any) -> set[str]:
    """Every key, at any depth, that a newer release's field carries (SECRET...)."""
    if isinstance(value, dict):
        return {k for k in value if k.startswith(SECRET)} | {
            n for v in value.values() for n in _secret_names(v)
        }
    if isinstance(value, list):
        return {n for v in value for n in _secret_names(v)}
    return set()


def _no_secret(response: Any) -> Any:
    assert SECRET not in json.dumps(response.body), response.body
    return response


def test_no_field_a_newer_release_stored_reaches_any_response_and_writes_keep_them(
    seeded_api: Api,
) -> None:
    api = seeded_api
    items = _item_ids(_start(api))
    for item_id in items[:3]:
        assert _answer(api, item_id, _truth(item_id)).status == 200
    newer: dict[str, Any] = {}

    def keep(state: ln.LearnerState) -> dict[str, Any]:
        newer.update(_newer_everywhere(state))
        return newer

    _rewrite_state(api, keep)
    _newer_pool_pages(api)
    injected = _secret_names(newer)
    assert len(injected) > 50
    for operation in ("getProgression", "getCurrentRound", "getFixIts", "listReviewItems"):
        assert _no_secret(api.call(operation)).status == 200
    # This release's writes over the newer records: every response clean, nothing lost.
    for item_id in items[3:]:
        wrong = "legitimate" if _truth(item_id) == "phishing" else "phishing"
        assert _no_secret(_answer(api, item_id, wrong)).status == 200
    assert _no_secret(api.call("completeRound", roundId=ROUND)).status == 200
    assert _no_secret(api.call("getLearnerRecords")).status == 200
    assert _no_secret(api.call("getProgression")).status == 200
    stored = json.loads(_state_item(api)["state"]["S"])
    closed = api.dynamodb.get_item(TableName=TABLE, Key=_key(f"USER#{USER}", f"ROUND#{ROUND}"))
    record = json.loads(closed["Item"]["record"]["S"])
    # Every field the newer release stored is still stored, by name: in the learner, or,
    # for what was on the open round, in the closed record that continues it.
    # The one object replaced whole by design: the day ledger, when the learner's day
    # changes (here its first, at completion), starts afresh (docs/architecture.md).
    assert newer["ledger"]["day"] != stored["ledger"]["day"]
    replaced = _secret_names({k: v for k, v in newer["ledger"].items() if k != "day"})
    assert injected - replaced - _secret_names(stored) - _secret_names(record) == set()
    assert _secret_names(record)
    log = api.dynamodb.get_item(TableName=TABLE, Key=_key(f"USER#{USER}", answer_log_sort_key(0)))
    assert log["Item"]["entries"]["L"]
