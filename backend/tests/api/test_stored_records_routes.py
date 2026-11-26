"""Stored records written by a newer release, through the real app on moto
(phishai.domain.stored, docs/architecture.md, Stored records): every route reads them,
nothing this release does not know reaches a response, its writes keep it, and a learner a
newer release marked beyond this one is refused on every write (a 503 it logs) while reads
still answer."""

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
from phishai.api.app import STORED_RECORD_TOO_NEW
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.stored import READER_LEVEL, storage_json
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
    state = ln.LearnerState.model_validate_json(item["state"]["S"])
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
    _rewrite_state(api, _newer_everywhere)
    _newer_pool_pages(api)
    for operation in ("getProgression", "getCurrentRound", "getFixIts", "listReviewItems"):
        assert _no_secret(api.call(operation)).status == 200
    # This release's writes over the newer records: every response clean, nothing lost.
    for item_id in items[3:]:
        wrong = "legitimate" if _truth(item_id) == "phishing" else "phishing"
        assert _no_secret(_answer(api, item_id, wrong)).status == 200
    assert _no_secret(api.call("completeRound", roundId=ROUND)).status == 200
    assert _no_secret(api.call("getLearnerRecords")).status == 200
    assert _no_secret(api.call("getProgression")).status == 200
    stored = _state_item(api)["state"]["S"]
    assert SECRET in stored  # the learner's own unknown fields, still there
    closed = api.dynamodb.get_item(TableName=TABLE, Key=_key(f"USER#{USER}", f"ROUND#{ROUND}"))
    assert SECRET in closed["Item"]["record"]["S"]  # carried into the closed round
    log = api.dynamodb.get_item(TableName=TABLE, Key=_key(f"USER#{USER}", answer_log_sort_key(0)))
    assert log["Item"]["entries"]["L"]


def test_a_learner_a_newer_release_marked_is_refused_on_writes_and_shown_on_reads(
    seeded_api: Api, log_records: list[str]
) -> None:
    api = seeded_api
    items = _item_ids(_start(api))
    assert _answer(api, items[0], _truth(items[0])).status == 200
    _rewrite_state(
        api,
        lambda s: json.loads(storage_json(s)) | {"minReader": READER_LEVEL + 1, "revisits": {}},
    )
    before = _state_item(api)
    refused = api.call(
        "answerRoundItem", json_body={"verdict": _truth(items[1])}, roundId=ROUND, itemId=items[1]
    )
    assert refused.status == 503
    assert refused.body["code"] == "service_unavailable"
    assert refused.headers["Retry-After"] == "60"
    assert any(STORED_RECORD_TOO_NEW in r and "'record_kind': 'learner'" in r for r in log_records)
    assert api.call("completeRound", roundId=ROUND).status == 503
    assert _start(api).status == 200  # a retried start of the open round writes nothing
    assert _state_item(api) == before  # nothing written
    # Reads write nothing, so they still answer with what this release knows.
    assert api.call("getProgression").status == 200
    assert api.call("getCurrentRound").status == 200
    assert api.call("getLearnerRecords").status == 200
