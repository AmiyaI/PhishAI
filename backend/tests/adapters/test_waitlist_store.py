"""The waitlist in the single table, against moto: one entry per address, a count that
caps the list, and the same outcome for a listed address whatever the caller knows."""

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
from phishai.domain.waitlist import RETENTION, JoinOutcome, WaitlistEntry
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
    result = repo.add_waitlist_entry(_entry(), max_entries=10, now=NOW)
    assert (result.outcome, result.count) == (JoinOutcome.ADDED, 1)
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
    repo.add_waitlist_entry(_entry(source=None), max_entries=10, now=NOW)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert "source" not in item


def test_the_same_address_twice_is_a_no_op(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.add_waitlist_entry(_entry(), max_entries=10, now=NOW)
    first = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    later = NOW + timedelta(hours=3)
    again = repo.add_waitlist_entry(_entry(source="email", at=later), max_entries=10, now=later)
    assert (again.outcome, again.count) == (JoinOutcome.ALREADY_LISTED, 1)
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) == first
    assert _count(dynamodb) == 1


def test_the_count_caps_the_list_for_new_and_listed_addresses(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    assert repo.add_waitlist_entry(_entry("a@example.com"), 2, NOW).outcome is JoinOutcome.ADDED
    assert repo.add_waitlist_entry(_entry("b@example.com"), 2, NOW).outcome is JoinOutcome.ADDED
    full_new = repo.add_waitlist_entry(_entry("c@example.com"), 2, NOW)
    full_listed = repo.add_waitlist_entry(_entry("a@example.com"), 2, NOW)
    assert (full_new.outcome, full_new.count) == (JoinOutcome.FULL, 2)
    assert (full_listed.outcome, full_listed.count) == (JoinOutcome.FULL, 2)
    assert _item(dynamodb, waitlist_entry_sort_key("c@example.com")) is None
    assert _count(dynamodb) == 2


def test_a_lowered_maximum_is_full_at_once(repo: DynamoRepository) -> None:
    for name in ("a", "b", "c"):
        repo.add_waitlist_entry(_entry(f"{name}@example.com"), 5, NOW)
    assert repo.add_waitlist_entry(_entry("a@example.com"), 2, NOW).outcome is JoinOutcome.FULL
    assert repo.add_waitlist_entry(_entry("d@example.com"), 2, NOW).outcome is JoinOutcome.FULL


def test_an_expired_entry_that_ttl_has_not_deleted_is_replaced(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    long_ago = NOW - RETENTION - timedelta(days=1)
    repo.add_waitlist_entry(_entry(at=long_ago), 10, long_ago)
    again = repo.add_waitlist_entry(_entry(source=None), 10, NOW)
    assert again.outcome is JoinOutcome.ADDED
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert item["joinedAt"] == {"S": "2026-11-25T09:00:00Z"}
    assert "source" not in item
    # The count counts entries added, so the cap also bounds how often addresses churn.
    assert _count(dynamodb) == 2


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
            repo.add_waitlist_entry(_entry(), 10, NOW)
        stub.assert_no_pending_responses()


def test_contention_that_clears_is_retried(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("TransactionConflict", "None"))
        stub.add_response("transact_write_items", {})
        stub.add_response("get_item", {"Item": {"count": {"N": "7"}}})
        result = repo.add_waitlist_entry(_entry(), 10, NOW)
        stub.assert_no_pending_responses()
    assert (result.outcome, result.count) == (JoinOutcome.ADDED, 7)


def test_other_storage_errors_propagate(repo: DynamoRepository, dynamodb: DynamoDBClient) -> None:
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", service_error_code="AccessDeniedException")
        with pytest.raises(ClientError):
            repo.add_waitlist_entry(_entry(), 10, NOW)
