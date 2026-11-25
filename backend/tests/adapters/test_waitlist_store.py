"""The waitlist in the single table, against moto: one entry per address, a count of
admitted joins that caps the list, and the same count and calls for a listed address, a
new one and a join that stores nothing."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    QUOTA_CONFLICT_RETRIES,
    TTL_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_PK,
    DynamoRepository,
    waitlist_entry_sort_key,
)
from phishai.domain.errors import ServiceBusyError
from phishai.domain.waitlist import RETENTION, WaitlistEntry
from tests.conftest import TABLE

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _entry(
    email: str = "ada@example.com", source: str | None = "ads", at: datetime = NOW
) -> WaitlistEntry:
    return WaitlistEntry(email=email, joined_at=at, consent_version="2026-11-25", source=source)


def _item(dynamodb: DynamoDBClient, sk: str) -> dict[str, Any] | None:
    item: dict[str, Any] | None = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": sk}}
    ).get("Item")
    return item


def _count(dynamodb: DynamoDBClient) -> int:
    item = _item(dynamodb, WAITLIST_COUNT_SK)
    return int(item["count"]["N"]) if item else 0


def test_an_entry_stores_exactly_the_minimum(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    result = repo.admit_waitlist_join(_entry(), 10, store=True)
    assert (result.admitted, result.count) == (True, 1)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item == {
        "pk": {"S": "WAITLIST"},
        "sk": {"S": "ENTRY#ada@example.com"},
        "joinedAt": {"S": "2026-11-25T09:00:00Z"},
        "consentVersion": {"S": "2026-11-25"},
        "source": {"S": "ads"},
        TTL_ATTRIBUTE: {"N": str(int((NOW + RETENTION).timestamp()))},
    }
    assert _count(dynamodb) == 1


def test_an_entry_without_a_source_stores_none(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.admit_waitlist_join(_entry(source=None), 10, store=True)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert "source" not in item


def test_the_same_address_again_is_rewritten_and_counted_like_a_new_one(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.admit_waitlist_join(_entry(), 10, store=True)
    later = NOW + timedelta(hours=3)
    again = repo.admit_waitlist_join(_entry(source=None, at=later), 10, store=True)
    assert (again.admitted, again.count) == (True, 2)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert item["joinedAt"] == {"S": "2026-11-25T12:00:00Z"}
    assert "source" not in item
    assert item[TTL_ATTRIBUTE] == {"N": str(int((later + RETENTION).timestamp()))}


def test_a_join_that_stores_nothing_is_counted_and_writes_no_entry(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    result = repo.admit_waitlist_join(_entry(), 10, store=False)
    assert (result.admitted, result.count) == (True, 1)
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) is None


def test_the_count_caps_admitted_joins_whatever_is_listed(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    assert repo.admit_waitlist_join(_entry("a@example.com"), 2, store=True).admitted
    assert repo.admit_waitlist_join(_entry("a@example.com"), 2, store=True).admitted
    for email, store in (("c@example.com", True), ("a@example.com", True), ("d@x.com", False)):
        refused = repo.admit_waitlist_join(_entry(email), 2, store=store)
        assert (refused.admitted, refused.count) == (False, 2)
    assert _item(dynamodb, waitlist_entry_sort_key("c@example.com")) is None
    assert _count(dynamodb) == 2


def test_a_lowered_maximum_is_full_at_once(repo: DynamoRepository) -> None:
    for name in ("a", "b", "c"):
        repo.admit_waitlist_join(_entry(f"{name}@example.com"), 5, store=True)
    assert not repo.admit_waitlist_join(_entry("a@example.com"), 2, store=True).admitted
    assert not repo.admit_waitlist_join(_entry("d@example.com"), 2, store=True).admitted


def test_an_expired_entry_that_ttl_has_not_deleted_is_rewritten(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    long_ago = NOW - RETENTION - timedelta(days=1)
    repo.admit_waitlist_join(_entry(at=long_ago), 10, store=True)
    assert repo.admit_waitlist_join(_entry(source=None), 10, store=True).admitted
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert item["joinedAt"] == {"S": "2026-11-25T09:00:00Z"}
    assert "source" not in item
    assert _count(dynamodb) == 2


def test_every_change_to_the_count_moves_its_version(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """The owner's maintenance writes the count only if its version is unchanged
    (scripts/waitlist.py), so every join must move it."""
    repo.admit_waitlist_join(_entry("a@example.com"), 10, store=True)
    repo.admit_waitlist_join(_entry("b@example.com"), 10, store=False)
    item = _item(dynamodb, WAITLIST_COUNT_SK)
    assert item is not None
    assert (item["count"], item["version"]) == ({"N": "2"}, {"N": "2"})


def _canceled(*reasons: str) -> dict[str, Any]:
    return {
        "service_error_code": "TransactionCanceledException",
        "http_status_code": 400,
        "modeled_fields": {"CancellationReasons": [{"Code": r} for r in reasons]},
    }


@pytest.mark.parametrize("reason", ["TransactionConflict", "ThrottlingError"])
def test_contention_that_outlasts_the_retries_is_busy(
    repo: DynamoRepository, dynamodb: DynamoDBClient, reason: str
) -> None:
    with Stubber(dynamodb) as stub:
        for _ in range(QUOTA_CONFLICT_RETRIES):
            stub.add_client_error("transact_write_items", **_canceled("None", reason))
        with pytest.raises(ServiceBusyError):
            repo.admit_waitlist_join(_entry(), 10, store=True)
        stub.assert_no_pending_responses()


def test_contention_that_clears_is_retried(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("TransactionConflict", "None"))
        stub.add_response("transact_write_items", {})
        stub.add_response("get_item", {"Item": {"count": {"N": "7"}}})
        result = repo.admit_waitlist_join(_entry(), 10, store=True)
        stub.assert_no_pending_responses()
    assert (result.admitted, result.count) == (True, 7)


def test_other_storage_errors_propagate(repo: DynamoRepository, dynamodb: DynamoDBClient) -> None:
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", service_error_code="AccessDeniedException")
        with pytest.raises(ClientError):
            repo.admit_waitlist_join(_entry(), 10, store=True)
