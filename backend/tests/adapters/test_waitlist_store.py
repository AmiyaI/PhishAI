"""The waitlist in the single table, against moto: one entry per address that keeps its
first join, a count of admitted joins that caps the list, and the same count and
operations for a listed address, a new one and a join that stores nothing."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    QUOTA_CONFLICT_RETRIES,
    TTL_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_DISCARDED_SK,
    WAITLIST_PK,
    DynamoRepository,
    waitlist_entry_sort_key,
)
from phishai.domain.errors import ServiceBusyError
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy
from phishai.domain.waitlist import (
    RETENTION,
    ConsentVersion,
    JoinOutcome,
    SignupMode,
    WaitlistEntry,
)
from phishai.quota_gate import QuotaGate
from phishai.waitlist_service import WAITLIST_COUNT_UNREADABLE, JoinRequest, WaitlistService
from tests.conftest import NETWORK_KEY, TABLE

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
START_OF_DAY = datetime(2026, 11, 25, tzinfo=UTC)
REVISION = re.compile(r"^[0-9a-f]{32}$")
ROOMY_QUOTAS = QuotaPolicy({kind: QuotaLimits(per_user=50, global_=50) for kind in QuotaKind})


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
    """The day, not the time: an entry cannot be matched to one request's second in the
    API's access log. It expires RETENTION after the start of that day."""
    result = repo.admit_waitlist_join(_entry(), 10, store=True)
    assert (result.admitted, result.count) == (True, 1)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    revision = item.pop("revision")
    assert REVISION.match(revision["S"])
    assert item == {
        "pk": {"S": "WAITLIST"},
        "sk": {"S": "ENTRY#ada@example.com"},
        "joinedOn": {"S": "2026-11-25"},
        "consentVersion": {"S": "2026-11-25"},
        "source": {"S": "ads"},
        TTL_ATTRIBUTE: {"N": str(int((START_OF_DAY + RETENTION).timestamp()))},
    }
    assert _count(dynamodb) == 1


def test_an_entry_without_a_source_stores_an_empty_one_that_a_repeat_cannot_fill(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.admit_waitlist_join(_entry(source=None), 10, store=True)
    repo.admit_waitlist_join(_entry(source="ads"), 10, store=True)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert item["source"] == {"S": ""}


def test_a_repeat_keeps_the_first_join_and_its_expiry_and_only_replaces_the_revision(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Anyone can send any address, so a repeat must not extend how long someone else's
    address is kept, nor replace the record of what was agreed to and when."""
    repo.admit_waitlist_join(_entry(), 10, store=True)
    first = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert first is not None
    later = NOW + timedelta(days=200)
    again = WaitlistEntry(
        email="ada@example.com", joined_at=later, consent_version="2027-01-01", source="email"
    )
    result = repo.admit_waitlist_join(again, 10, store=True)
    assert (result.admitted, result.count) == (True, 2)
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert item.pop("revision") != first.pop("revision")
    assert item == first


def test_every_admitted_write_gets_a_new_revision_even_within_one_second(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    seen = set()
    for n in range(5):
        repo.admit_waitlist_join(_entry(at=NOW + timedelta(milliseconds=100 * n)), 10, store=True)
        item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
        assert item is not None
        seen.add(item["revision"]["S"])
    assert len(seen) == 5


def test_a_join_that_stores_nothing_is_counted_and_writes_no_entry(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    result = repo.admit_waitlist_join(_entry(), 10, store=False)
    assert (result.admitted, result.count) == (True, 1)
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) is None
    discarded = _item(dynamodb, WAITLIST_DISCARDED_SK)
    assert discarded is not None
    assert "ada@example.com" not in str(discarded)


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


def test_a_repeat_does_not_revive_an_expired_entry_ttl_has_not_deleted_yet(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """A repeat never moves the expiry, so a join in the days between an entry's expiry
    and TTL deleting it does not renew it (the update cannot tell, and a second path for
    expired entries would answer at another speed for them). After TTL deletes the entry
    a join starts a new one. Counted like every admitted join."""
    long_ago = NOW - RETENTION - timedelta(days=1)
    repo.admit_waitlist_join(_entry(at=long_ago), 10, store=True)
    before = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert before is not None
    assert repo.admit_waitlist_join(_entry(source=None), 10, store=True).admitted
    item = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert item is not None
    assert (item["joinedOn"], item[TTL_ATTRIBUTE]) == (before["joinedOn"], before[TTL_ATTRIBUTE])
    assert _count(dynamodb) == 2
    dynamodb.delete_item(
        TableName=TABLE,
        Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": waitlist_entry_sort_key("ada@example.com")}},
    )
    repo.admit_waitlist_join(_entry(), 10, store=True)
    fresh = _item(dynamodb, waitlist_entry_sort_key("ada@example.com"))
    assert fresh is not None
    assert fresh["joinedOn"] == {"S": "2026-11-25"}


def test_the_count_item_holds_only_the_count_and_nothing_can_close_the_list(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Review round three: no closed flag and no version (they served only the owner's
    reset, which raced joins and is gone). Admission depends on the count and the cap
    alone, so a leftover `closed` attribute changes nothing."""
    repo.admit_waitlist_join(_entry("a@example.com"), 10, store=True)
    repo.admit_waitlist_join(_entry("b@example.com"), 10, store=False)
    item = _item(dynamodb, WAITLIST_COUNT_SK)
    assert item is not None
    assert set(item) == {"pk", "sk", "count"}
    assert item["count"] == {"N": "2"}
    dynamodb.update_item(
        TableName=TABLE,
        Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": WAITLIST_COUNT_SK}},
        UpdateExpression="SET #closed = :yes",
        ExpressionAttributeNames={"#closed": "closed"},
        ExpressionAttributeValues={":yes": {"BOOL": True}},
    )
    assert repo.admit_waitlist_join(_entry("c@example.com"), 10, store=True).admitted
    assert _count(dynamodb) == 3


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


# Review round four (Codex): the transaction committed, then the read of the count that
# follows it failed, and the join was answered as a failure although its entry was stored.
# The read is for monitoring only: the transaction already decided the join.

COUNT_READ_FAILURES = [
    ClientError({"Error": {"Code": "InternalServerError", "Message": "x"}}, "GetItem"),
    ClientError(
        {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "x"}}, "GetItem"
    ),
    ReadTimeoutError(endpoint_url="https://dynamodb.us-east-1.amazonaws.com"),
    EndpointConnectionError(endpoint_url="https://dynamodb.us-east-1.amazonaws.com"),
]


def fail_count_reads(
    monkeypatch: pytest.MonkeyPatch, dynamodb: DynamoDBClient, error: Exception
) -> list[str]:
    """Every read of the count item raises `error`; other reads are untouched. Returns the
    list of failed reads, so a test can show the read was attempted."""
    real = dynamodb.get_item
    failed: list[str] = []

    def get_item(**kwargs: Any) -> Any:
        if kwargs["Key"] == {"pk": {"S": WAITLIST_PK}, "sk": {"S": WAITLIST_COUNT_SK}}:
            failed.append(type(error).__name__)
            raise error
        return real(**kwargs)

    monkeypatch.setattr(dynamodb, "get_item", get_item)
    return failed


@pytest.mark.parametrize("error", COUNT_READ_FAILURES, ids=lambda e: type(e).__name__)
def test_a_committed_join_stays_admitted_when_the_count_cannot_be_read(
    repo: DynamoRepository,
    dynamodb: DynamoDBClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    failed = fail_count_reads(monkeypatch, dynamodb, error)
    result = repo.admit_waitlist_join(_entry(), 10, store=True)
    assert (result.admitted, result.count) == (True, None)
    assert failed == [type(error).__name__]
    monkeypatch.undo()
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) is not None
    assert _count(dynamodb) == 1


@pytest.mark.parametrize("error", COUNT_READ_FAILURES, ids=lambda e: type(e).__name__)
def test_a_refused_join_stays_refused_when_the_count_cannot_be_read(
    repo: DynamoRepository,
    dynamodb: DynamoDBClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    repo.admit_waitlist_join(_entry("first@example.com"), 1, store=True)
    fail_count_reads(monkeypatch, dynamodb, error)
    result = repo.admit_waitlist_join(_entry(), 1, store=True)
    assert (result.admitted, result.count) == (False, None)
    monkeypatch.undo()
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) is None
    assert _count(dynamodb) == 1


def test_the_service_answers_a_committed_join_as_admitted_and_logs_the_unread_count(
    repo: DynamoRepository,
    dynamodb: DynamoDBClient,
    monkeypatch: pytest.MonkeyPatch,
    log_records: list[str],
) -> None:
    """Codex's reproduction at the service level, with the real store: the transaction
    commits, the count read fails, and the join is still admitted. The failure is logged
    with the record the near capacity alarm counts, with no address."""
    service = WaitlistService(
        store=repo,
        quota=QuotaGate(repo, ROOMY_QUOTAS, lambda: NOW),
        clock=lambda: NOW,
        mode=SignupMode.WAITLIST,
        max_entries=10,
        network_key=NETWORK_KEY,
    )
    fail_count_reads(monkeypatch, dynamodb, COUNT_READ_FAILURES[0])
    request = JoinRequest(
        email="ada@example.com",
        consent_version=ConsentVersion.V2026_11_25,
        source=None,
        honeypot="",
    )
    assert service.join(request, "198.51.100.23") is JoinOutcome.ADMITTED
    monkeypatch.undo()
    assert _item(dynamodb, waitlist_entry_sort_key("ada@example.com")) is not None
    assert _count(dynamodb) == 1
    assert len([r for r in log_records if r.startswith(WAITLIST_COUNT_UNREADABLE)]) == 1
    assert not any("ada@example.com" in r for r in log_records)
