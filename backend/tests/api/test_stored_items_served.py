"""Every learner of the committed stored-items file, served through every read endpoint.

The file (api/compatibility/stored-items.json) holds what the release's journey stores,
including a learner served spaced revisits. The probe reads those items with service views
and never validates a response; this does it over HTTP: each response must match the
OpenAPI contract (`Api.call` checks it), so a stored-only field that leaks into a response
model (the records export once carried `revisit`, which its contract schema forbids) fails
here, whichever release writes the field."""

import json
from pathlib import Path
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from tests import stored_items as si
from tests.api.harness import Api, build_api
from tests.conftest import TABLE

ITEMS = Path(__file__).resolve().parents[3] / "api" / "compatibility" / "stored-items.json"
READS = ("getProgression", "getFixIts", "listReviewItems", "getProgress")


@pytest.fixture
def served(dynamodb: DynamoDBClient) -> tuple[Api, list[str]]:
    fixture: dict[str, Any] = json.loads(ITEMS.read_text())
    for item in fixture["items"]:
        dynamodb.put_item(TableName=TABLE, Item=si.decode_item(item))
    api = build_api(dynamodb)
    api.clock[0] = api.clock[0].__class__.fromisoformat(fixture["now"])
    return api, list(fixture["viewers"])


def test_every_stored_learner_is_served_by_every_read_endpoint_as_the_contract_says(
    served: tuple[Api, list[str]],
) -> None:
    api, viewers = served
    assert len(viewers) >= 3
    answers = 0
    for user in viewers:
        for operation in READS:
            response = api.call(operation, user=user)
            assert response.status in {200, 404}, (user, operation, response.status)
        cursor: str | None = None
        while True:
            query = {} if cursor is None else {"cursor": cursor}
            response = api.call("getLearnerRecords", user=user, query=query)
            assert response.status == 200, (user, response.body)
            answers += len(response.body["answers"])
            cursor = response.body.get("nextCursor")
            if cursor is None:
                break
        current = api.call("getCurrentRound", user=user)
        assert current.status in {200, 404}
    assert answers > 20
