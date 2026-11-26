"""POST /v1/waitlist through the real app, moto DynamoDB and the contract validator.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

import json
from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    GLOBAL_PK,
    QUOTA_CONFLICT_RETRIES,
    WAITLIST_COUNT_SK,
    WAITLIST_PK,
    quota_sort_key,
    waitlist_entry_sort_key,
)
from phishai.domain.errors import BUSY_RETRY_AFTER_SECONDS
from phishai.domain.quota import QuotaKind, seconds_until_reset
from phishai.domain.waitlist import SignupMode, network_principal
from phishai.waitlist_service import WAITLIST_COUNT_UNREADABLE
from tests.adapters.test_waitlist_store import COUNT_READ_FAILURES, fail_count_reads
from tests.api.harness import (
    NOW,
    SOURCE_IP,
    WAITLIST_GLOBAL_QUOTA,
    WAITLIST_IP_QUOTA,
    WAITLIST_MAX_ENTRIES,
    Api,
    ApiResponse,
    build_api,
)
from tests.conftest import NETWORK_KEY, TABLE

MARKER = "SECRET-ADDRESS-6602"
ADDRESS = f"{MARKER.lower()}@example.com"


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb)


def _join(api: Api, email: str = ADDRESS, ip: str = SOURCE_IP, **extra: object) -> ApiResponse:
    body: dict[str, object] = {"email": email, "consentVersion": "2026-11-25", **extra}
    return api.call("joinWaitlist", user=None, json_body=body, source_ip=ip)


def _entries(api: Api) -> list[str]:
    found = api.dynamodb.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk AND begins_with(sk, :entry)",
        ExpressionAttributeValues={":pk": {"S": WAITLIST_PK}, ":entry": {"S": "ENTRY#"}},
    )["Items"]
    return sorted(i["sk"]["S"].removeprefix("ENTRY#") for i in found)


def _item(api: Api, pk: str, sk: str) -> dict[str, Any] | None:
    item: dict[str, Any] | None = api.dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": pk}, "sk": {"S": sk}}
    ).get("Item")
    return item


def test_joining_is_accepted_and_stored_normalised(api: Api) -> None:
    response = _join(api, email=f"  {ADDRESS.upper()} ", source="ads")
    assert response.status == 202
    assert response.body == {"status": "received"}
    assert _entries(api) == [ADDRESS]
    stored = _item(api, WAITLIST_PK, waitlist_entry_sort_key(ADDRESS))
    assert stored is not None
    assert set(stored) == {
        "pk",
        "sk",
        "joinedOn",
        "consentVersion",
        "source",
        "expiresAt",
        "revision",
    }


def test_a_listed_address_gets_exactly_the_same_answer(api: Api) -> None:
    """No enumeration: status, headers and body are the same for a new and a listed address."""
    first = _join(api)
    again = _join(api, ip="198.51.100.40")
    other = _join(api, email="someone-else@example.org", ip="198.51.100.41")
    assert first == again
    assert (other.status, other.body) == (first.status, first.body)
    assert sorted(other.headers) == sorted(first.headers)
    assert _entries(api) == [ADDRESS, "someone-else@example.org"]
    # The cap counts admitted joins, the repeat included (test_join_waitlist_privacy.py).
    count = _item(api, WAITLIST_PK, WAITLIST_COUNT_SK)
    assert count is not None
    assert count["count"] == {"N": "3"}


def test_a_filled_hidden_field_is_answered_alike_counted_alike_and_stored_nowhere(
    api: Api,
) -> None:
    response = _join(api, website="https://spam.example")
    assert (response.status, response.body) == (202, {"status": "received"})
    assert _entries(api) == []
    principal = network_principal(SOURCE_IP, NETWORK_KEY)
    counter = _item(api, f"USER#{principal}", quota_sort_key(QuotaKind.WAITLIST, "2026-11-23"))
    assert counter is not None
    assert counter["count"] == {"N": "1"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"email": ADDRESS},
        {"consentVersion": "2026-11-25"},
        {"email": ADDRESS, "consentVersion": "2025-01-01"},
        {"email": f"{MARKER}@@example.com", "consentVersion": "2026-11-25"},
        {"email": f"{MARKER}@example", "consentVersion": "2026-11-25"},
        {"email": f"{MARKER}ä@example.com", "consentVersion": "2026-11-25"},
        {"email": "x" * 250 + "@example.com", "consentVersion": "2026-11-25"},
        {"email": ADDRESS, "consentVersion": "2026-11-25", "source": MARKER},
        {"email": ADDRESS, "consentVersion": "2026-11-25", "website": "w" * 201},
        {"email": ADDRESS, "consentVersion": "2026-11-25", MARKER: True},
        {"email": 12345, "consentVersion": "2026-11-25"},
    ],
)
def test_invalid_requests_are_400_without_their_content(
    api: Api, body: dict[str, object], log_records: list[str]
) -> None:
    response = api.call("joinWaitlist", user=None, json_body=body)
    assert response.status == 400
    assert response.body["code"] == "validation_error"
    assert MARKER not in json.dumps(response.body)
    assert MARKER.lower() not in json.dumps(response.body)
    assert not any(MARKER in r or MARKER.lower() in r for r in log_records)
    assert _entries(api) == []


def test_the_network_limit_is_a_429_with_retry_after(api: Api) -> None:
    for n in range(WAITLIST_IP_QUOTA):
        assert _join(api, email=f"user{n}@example.com").status == 202
    refused = _join(api, email="late@example.com")
    assert refused.status == 429
    assert refused.body["quota"] == {"kind": "waitlist", "scope": "user"}
    assert refused.headers["Retry-After"] == str(seconds_until_reset(NOW))
    assert "late@example.com" not in _entries(api)
    # Another network still gets in.
    assert _join(api, email="late@example.com", ip="198.51.100.9").status == 202


def test_one_ipv6_customer_block_shares_one_limit(api: Api) -> None:
    """A /48 is one network: rotating through its /64s or /56s gets no more requests."""
    for n in range(WAITLIST_IP_QUOTA):
        assert _join(api, email=f"v6-{n}@example.com", ip=f"2001:db8:5:{n:x}00::1").status == 202
    refused = _join(api, email="v6-late@example.com", ip="2001:db8:5:ffff:abcd::1")
    assert refused.status == 429
    assert _join(api, email="v6-late@example.com", ip="2001:db8:6::1").status == 202


def test_the_global_limit_refuses_every_network(api: Api) -> None:
    for n in range(WAITLIST_GLOBAL_QUOTA):
        assert _join(api, email=f"g{n}@example.com", ip=f"198.51.100.{n + 1}").status in {202, 409}
    refused = _join(api, email="g-late@example.com", ip="198.51.100.200")
    assert refused.status == 429
    assert refused.body["quota"] == {"kind": "waitlist", "scope": "global"}
    day = quota_sort_key(QuotaKind.WAITLIST, NOW.date().isoformat())
    counter = _item(api, GLOBAL_PK, day)
    assert counter is not None
    assert counter["count"] == {"N": str(WAITLIST_GLOBAL_QUOTA)}


def test_a_full_list_is_409_for_new_and_listed_addresses_alike(
    api: Api, log_records: list[str]
) -> None:
    for n in range(WAITLIST_MAX_ENTRIES):
        assert _join(api, email=f"full{n}@example.com", ip=f"198.51.100.{n + 1}").status == 202
    new = _join(api, email="new@example.com", ip="198.51.100.50")
    listed = _join(api, email="full0@example.com", ip="198.51.100.51")
    assert new.status == listed.status == 409
    assert new.body["code"] == listed.body["code"] == "waitlist_full"
    assert new.body["detail"] == listed.body["detail"]
    assert len(_entries(api)) == WAITLIST_MAX_ENTRIES
    assert any(r.startswith("waitlist near capacity") for r in log_records)


def test_in_open_mode_there_is_no_waitlist(dynamodb: DynamoDBClient) -> None:
    api = build_api(dynamodb, signup_mode=SignupMode.OPEN)
    for body in ({"email": ADDRESS, "consentVersion": "2026-11-25"}, {}):
        response = api.call("joinWaitlist", user=None, json_body=body)
        assert response.status == 409
        assert response.body["code"] == "signup_open"
    assert _entries(api) == []


def test_a_token_is_not_needed_and_changes_nothing(api: Api) -> None:
    body = {"email": ADDRESS, "consentVersion": "2026-11-25"}
    response = api.call("joinWaitlist", json_body=body)  # the harness's signed in user
    assert response.status == 202
    assert _entries(api) == [ADDRESS]


def test_contended_counters_are_a_503_and_nothing_is_stored(api: Api) -> None:
    contended: dict[str, Any] = {
        "service_error_code": "TransactionCanceledException",
        "http_status_code": 400,
        "modeled_fields": {
            "CancellationReasons": [{"Code": "None"}, {"Code": "TransactionConflict"}]
        },
    }
    with Stubber(api.dynamodb) as stub:
        for _ in range(QUOTA_CONFLICT_RETRIES):
            stub.add_client_error("transact_write_items", **contended)
        response = _join(api)
        stub.assert_no_pending_responses()
    assert response.status == 503
    assert response.body["code"] == "service_unavailable"
    assert response.headers["Retry-After"] == str(BUSY_RETRY_AFTER_SECONDS)
    assert _entries(api) == []


def test_no_log_record_of_any_outcome_carries_the_address(api: Api, log_records: list[str]) -> None:
    _join(api)
    _join(api)
    _join(api, website="filled")
    for n in range(WAITLIST_IP_QUOTA):
        _join(api, email=f"{MARKER}-{n}@example.com".lower())
    assert log_records
    joined = "\n".join(log_records)
    assert MARKER.lower() not in joined
    assert MARKER not in joined
    assert "example.com" not in joined
    assert SOURCE_IP not in joined


def test_a_join_whose_count_read_fails_after_the_commit_is_still_a_202(
    api: Api, monkeypatch: pytest.MonkeyPatch, log_records: list[str]
) -> None:
    """Codex's reproduction through the real app (review round four): the admission
    transaction commits, then the count read fails. It was a 500 that the site turned into
    "Your address was not saved" while the address was stored and exported. The join is
    answered by the transaction, so it is the same 202 as any other."""
    fail_count_reads(monkeypatch, api.dynamodb, COUNT_READ_FAILURES[0])
    response = _join(api)
    monkeypatch.undo()
    assert response.status == 202
    assert response.body == {"status": "received"}
    assert _entries(api) == [ADDRESS]
    count = _item(api, WAITLIST_PK, WAITLIST_COUNT_SK)
    assert count is not None
    assert count["count"]["N"] == "1"
    assert any(r.startswith(WAITLIST_COUNT_UNREADABLE) for r in log_records)
    assert MARKER.lower() not in "\n".join(log_records)


def test_a_full_list_whose_count_read_fails_is_still_a_409(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(WAITLIST_MAX_ENTRIES):
        assert _join(api, email=f"a{n}@example.com", ip=f"198.51.100.{n}").status == 202
    fail_count_reads(monkeypatch, api.dynamodb, COUNT_READ_FAILURES[0])
    response = _join(api, ip="198.51.100.200")
    monkeypatch.undo()
    assert response.status == 409
    assert response.body["code"] == "waitlist_full"
    assert ADDRESS not in _entries(api)


def test_a_busy_admission_says_the_daily_limits_counted_it(api: Api) -> None:
    """The limits are consumed before the admission, so "Nothing was saved or counted",
    the generic busy detail, would be false here."""
    contended: Any = {
        "Error": {"Code": "TransactionCanceledException", "Message": "x"},
        "CancellationReasons": [{"Code": "None"}, {"Code": "TransactionConflict"}],
    }
    real = api.dynamodb.transact_write_items
    calls: list[int] = []

    def transact(**kwargs: Any) -> Any:
        # The quota counter's transaction goes through; the admission's are contended.
        if any("WAITLIST" in json.dumps(i) for i in kwargs["TransactItems"]):
            calls.append(1)
            raise ClientError(contended, "TransactWriteItems")
        return real(**kwargs)

    api.dynamodb.transact_write_items = transact  # type: ignore[method-assign]
    response = _join(api)
    assert response.status == 503
    assert response.body["code"] == "service_unavailable"
    assert "Nothing was saved or counted" not in response.body["detail"]
    assert "counted toward today" in response.body["detail"]
    assert "did not store" in response.body["detail"]
    assert len(calls) == QUOTA_CONFLICT_RETRIES
    assert _entries(api) == []
