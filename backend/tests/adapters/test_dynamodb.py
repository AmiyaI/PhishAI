from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    GLOBAL_PK,
    QUOTA_CONFLICT_RETRIES,
    TTL_ATTRIBUTE,
    DynamoRepository,
    audio_claim_sort_key,
    quota_sort_key,
)
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import BUSY_RETRY_AFTER_SECONDS, ServiceBusyError
from phishai.domain.grading import Attempt
from phishai.domain.models import Verdict
from phishai.domain.profile import LearnerProfile, apply_attempt
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope
from phishai.ports import AttemptAlreadyRecordedError, ProfileVersionConflictError, QuotaCounts
from tests.conftest import TABLE

POOL = load_demo_pool()
SCENARIO = next(s for s in POOL if s.id == "demo-email-01")
USER_ID = "8d1f6a2e-0000-4000-8000-000000000001"
OTHER_USER = "8d1f6a2e-0000-4000-8000-000000000002"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
DAY = "2026-11-23"
EXPIRES = 1_795_651_200
LIMITS = QuotaLimits(per_user=2, global_=3)


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _attempt(verdict: Verdict = Verdict.PHISHING) -> Attempt:
    return Attempt(
        scenario_id=SCENARIO.id,
        type=SCENARIO.type,
        verdict=verdict,
        correct=verdict is SCENARIO.answer,
        attempted_at=NOW,
    )


def _item(dynamodb: DynamoDBClient, pk: str, sk: str) -> dict[str, Any] | None:
    item: dict[str, Any] | None = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": pk}, "sk": {"S": sk}}
    ).get("Item")
    return item


def _count(dynamodb: DynamoDBClient, pk: str, kind: QuotaKind = QuotaKind.MODEL) -> int:
    item = _item(dynamodb, pk, quota_sort_key(kind, DAY))
    return int(item["count"]["N"]) if item else 0


def _canceled(*reasons: str) -> dict[str, Any]:
    return {
        "service_error_code": "TransactionCanceledException",
        "http_status_code": 400,
        "modeled_fields": {"CancellationReasons": [{"Code": r} for r in reasons]},
    }


def test_user_scenarios_are_isolated_per_user_and_carry_their_expiry(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    expires_at = NOW + timedelta(days=90)
    repo.put_scenario(USER_ID, SCENARIO, expires_at)
    stored = repo.get_scenario(USER_ID, SCENARIO.id)
    assert stored is not None
    assert stored.scenario == SCENARIO
    assert stored.expires_at == expires_at
    assert repo.get_scenario(OTHER_USER, SCENARIO.id) is None
    item = _item(dynamodb, f"USER#{USER_ID}", f"SCENARIO#{SCENARIO.id}")
    assert item is not None
    assert item[TTL_ATTRIBUTE] == {"N": str(int(expires_at.timestamp()))}


def test_every_read_is_strongly_consistent(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """A submit or audio request right after generate must see the scenario it just wrote."""
    reads: list[dict[str, Any]] = []
    dynamodb.meta.events.register(
        "provide-client-params.dynamodb.GetItem", lambda params, **_: reads.append(params)
    )
    repo.put_scenario(USER_ID, SCENARIO, NOW)
    repo.get_scenario(USER_ID, SCENARIO.id)
    repo.get_attempt(USER_ID, SCENARIO.id)
    repo.get_profile(USER_ID)
    assert len(reads) == 3
    assert all(r.get("ConsistentRead") is True for r in reads), reads


def test_put_scenario_never_overwrites(repo: DynamoRepository) -> None:
    repo.put_scenario(USER_ID, SCENARIO, NOW)
    with pytest.raises(ClientError, match="ConditionalCheckFailed"):
        repo.put_scenario(USER_ID, SCENARIO, NOW)


def test_missing_profile_is_a_fresh_profile(repo: DynamoRepository) -> None:
    assert repo.get_profile(USER_ID) == LearnerProfile()


def test_save_attempt_writes_attempt_and_profile_together_without_expiry(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)
    assert repo.get_attempt(USER_ID, SCENARIO.id) == _attempt()
    assert repo.get_profile(USER_ID) == profile
    assert repo.get_attempt(OTHER_USER, SCENARIO.id) is None
    assert repo.get_profile(OTHER_USER) == LearnerProfile()
    for sk in (f"ATTEMPT#{SCENARIO.id}", "PROFILE"):  # attempts and progress are kept
        item = _item(dynamodb, f"USER#{USER_ID}", sk)
        assert item is not None
        assert TTL_ATTRIBUTE not in item


def test_second_attempt_for_same_scenario_is_rejected(repo: DynamoRepository) -> None:
    first = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    repo.save_attempt(USER_ID, _attempt(), first, expected_version=0)
    second = apply_attempt(first, SCENARIO, correct=False, attempted_at=NOW)
    with pytest.raises(AttemptAlreadyRecordedError):
        repo.save_attempt(USER_ID, _attempt(Verdict.LEGITIMATE), second, expected_version=1)
    assert repo.get_profile(USER_ID) == first
    assert repo.get_attempt(USER_ID, SCENARIO.id) == _attempt()


def test_stale_profile_version_is_rejected(repo: DynamoRepository) -> None:
    other = next(s for s in POOL if s.id == "demo-email-02")
    first = apply_attempt(LearnerProfile(), other, correct=True, attempted_at=NOW)
    repo.save_attempt(
        USER_ID,
        Attempt(
            scenario_id=other.id,
            type=other.type,
            verdict=Verdict.PHISHING,
            correct=True,
            attempted_at=NOW,
        ),
        first,
        expected_version=0,
    )
    stale = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with pytest.raises(ProfileVersionConflictError):
        repo.save_attempt(USER_ID, _attempt(), stale, expected_version=0)
    assert repo.get_attempt(USER_ID, SCENARIO.id) is None


# Reasons DynamoDB gives for canceling a transaction that changed nothing and may succeed
# when retried: another transaction in flight, or throughput while the table scales.
CONTENTION = ("TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded")


@pytest.mark.parametrize(
    "reasons",
    [
        ("None", "TransactionConflict"),
        ("TransactionConflict", "None"),
        ("ThrottlingError", "None"),
        ("None", "ProvisionedThroughputExceeded"),
    ],
)
def test_a_concurrent_transaction_on_the_same_items_is_a_retryable_conflict(
    dynamodb: DynamoDBClient, reasons: tuple[str, str]
) -> None:
    repo = DynamoRepository(dynamodb, TABLE)
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled(*reasons))
        with pytest.raises(ProfileVersionConflictError):
            repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)


def test_save_attempt_propagates_other_cancellations(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE)
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("ValidationError", "None"))
        with pytest.raises(ClientError):
            repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)


def test_save_attempt_propagates_unexpected_errors(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, "missing-table")
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with pytest.raises(ClientError):
        repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)


# Quota


def test_quota_counts_the_learner_and_everyone_per_kind_and_day(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    results = [repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES) for _ in range(3)]
    assert results == [None, None, QuotaScope.USER]
    assert _count(dynamodb, f"USER#{USER_ID}") == 2
    assert _count(dynamodb, GLOBAL_PK) == 2
    # Kinds and days have separate counters.
    assert repo.consume_quota(USER_ID, QuotaKind.AUDIO, DAY, LIMITS, EXPIRES) is None
    assert repo.consume_quota(USER_ID, QuotaKind.MODEL, "2026-11-24", LIMITS, EXPIRES) is None
    for pk in (f"USER#{USER_ID}", GLOBAL_PK):
        item = _item(dynamodb, pk, "QUOTA#model#2026-11-23")
        assert item is not None
        assert item[TTL_ATTRIBUTE] == {"N": str(EXPIRES)}


def test_quota_counts_read_what_was_counted_without_counting(repo: DynamoRepository) -> None:
    assert repo.quota_counts(USER_ID, QuotaKind.POOL, DAY) == QuotaCounts(user=0, global_=0)
    repo.consume_quota(USER_ID, QuotaKind.POOL, DAY, LIMITS, EXPIRES)
    repo.consume_quota(OTHER_USER, QuotaKind.POOL, DAY, LIMITS, EXPIRES)
    assert repo.quota_counts(USER_ID, QuotaKind.POOL, DAY) == QuotaCounts(user=1, global_=2)
    assert repo.quota_counts(USER_ID, QuotaKind.POOL, DAY) == QuotaCounts(user=1, global_=2)
    assert repo.quota_counts(USER_ID, QuotaKind.MODEL, DAY) == QuotaCounts(user=0, global_=0)


def test_global_refusal_increments_neither_counter_however_often_it_repeats(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)
    repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)
    assert repo.consume_quota(OTHER_USER, QuotaKind.MODEL, DAY, LIMITS, EXPIRES) is None
    for _ in range(5):  # OTHER_USER is under their own limit; the global counter is full
        refused = repo.consume_quota(OTHER_USER, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)
        assert refused is QuotaScope.GLOBAL
    assert _count(dynamodb, f"USER#{OTHER_USER}") == 1
    assert _count(dynamodb, GLOBAL_PK) == 3


def test_user_refusal_does_not_touch_the_global_counter(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    limits = QuotaLimits(per_user=1, global_=100)
    repo.consume_quota(USER_ID, QuotaKind.AUDIO, DAY, limits, EXPIRES)
    for _ in range(3):
        assert repo.consume_quota(USER_ID, QuotaKind.AUDIO, DAY, limits, EXPIRES) is QuotaScope.USER
    assert _count(dynamodb, GLOBAL_PK, QuotaKind.AUDIO) == 1


def test_quota_fails_closed_when_the_table_is_unreachable(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, "missing-table")
    with pytest.raises(ClientError, match="ResourceNotFound"):
        repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)


def test_quota_retries_contention_then_counts(dynamodb: DynamoDBClient) -> None:
    sleeps: list[float] = []
    repo = DynamoRepository(dynamodb, TABLE, sleep=sleeps.append)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("None", "TransactionConflict"))
        stub.add_client_error("transact_write_items", **_canceled("ThrottlingError", "None"))
        stub.add_client_error(
            "transact_write_items", **_canceled("None", "ProvisionedThroughputExceeded")
        )
        stub.add_response("transact_write_items", {})
        assert repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES) is None
        stub.assert_no_pending_responses()
    assert len(sleeps) == 3
    assert all(0 <= s <= 0.2 for s in sleeps)


@pytest.mark.parametrize("reason", CONTENTION)
def test_quota_refuses_with_a_retryable_busy_error_when_contention_persists(
    dynamodb: DynamoDBClient, reason: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        for _ in range(QUOTA_CONFLICT_RETRIES):
            stub.add_client_error("transact_write_items", **_canceled("None", reason))
        with pytest.raises(ServiceBusyError) as raised:
            repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)
        stub.assert_no_pending_responses()
    assert raised.value.retry_after_seconds == BUSY_RETRY_AFTER_SECONDS


@pytest.mark.parametrize(
    "error",
    [
        _canceled("ValidationError", "None"),
        _canceled("None"),
        {"service_error_code": "ResourceNotFoundException", "http_status_code": 400},
    ],
    ids=["other-reason", "unexpected-shape", "other-error"],
)
def test_quota_propagates_anything_that_is_not_a_refusal(
    dynamodb: DynamoDBClient, error: dict[str, Any]
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **error)
        with pytest.raises(ClientError):
            repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)


# The SDK already retried these throttling errors (standard retry mode) before raising.
THROTTLED = ("ProvisionedThroughputExceededException", "ThrottlingException")


@pytest.mark.parametrize("code", THROTTLED)
def test_quota_throttled_past_the_sdk_retries_is_a_busy_error(
    dynamodb: DynamoDBClient, code: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", service_error_code=code, http_status_code=400)
        with pytest.raises(ServiceBusyError):
            repo.consume_quota(USER_ID, QuotaKind.MODEL, DAY, LIMITS, EXPIRES)


@pytest.mark.parametrize("code", THROTTLED)
def test_attempt_throttled_past_the_sdk_retries_is_a_busy_error(
    dynamodb: DynamoDBClient, code: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE)
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", service_error_code=code, http_status_code=400)
        with pytest.raises(ServiceBusyError):
            repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)


CLAIM_LIFETIME = timedelta(seconds=30)


def _claim(repo: DynamoRepository, token: str, now: datetime = NOW, user: str = USER_ID) -> bool:
    return repo.claim_audio(user, SCENARIO.id, token, now, now + CLAIM_LIFETIME)


def test_audio_claim_has_one_winner_and_carries_the_ttl(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    assert _claim(repo, "a") is True
    assert _claim(repo, "b", NOW + timedelta(seconds=5)) is False
    item = _item(dynamodb, f"USER#{USER_ID}", audio_claim_sort_key(SCENARIO.id))
    assert item is not None
    assert item["claimedBy"] == {"S": "a"}
    assert item[TTL_ATTRIBUTE] == {"N": str(int((NOW + CLAIM_LIFETIME).timestamp()))}


def test_audio_claims_are_per_user_and_per_scenario(repo: DynamoRepository) -> None:
    assert _claim(repo, "a") is True
    assert _claim(repo, "b", user=OTHER_USER) is True
    assert repo.claim_audio(USER_ID, "another-scenario", "c", NOW, NOW + CLAIM_LIFETIME) is True


def test_an_expired_audio_claim_can_be_taken_over_even_before_ttl_deletes_it(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    assert _claim(repo, "crashed") is True
    assert _claim(repo, "b", NOW + CLAIM_LIFETIME) is True  # expiry reached
    item = _item(dynamodb, f"USER#{USER_ID}", audio_claim_sort_key(SCENARIO.id))
    assert item is not None
    assert item["claimedBy"] == {"S": "b"}


def test_releasing_a_claim_frees_it_for_the_next_request(repo: DynamoRepository) -> None:
    assert _claim(repo, "a") is True
    repo.release_audio_claim(USER_ID, SCENARIO.id, "a", NOW)
    assert _claim(repo, "b", NOW) is True


def test_a_stale_owner_cannot_release_a_claim_someone_else_took_over(
    repo: DynamoRepository,
) -> None:
    assert _claim(repo, "slow") is True
    later = NOW + CLAIM_LIFETIME
    assert _claim(repo, "new", later) is True
    repo.release_audio_claim(USER_ID, SCENARIO.id, "slow", later)  # no error, no effect
    assert _claim(repo, "third", later) is False


def test_releasing_a_claim_that_does_not_exist_is_a_noop(repo: DynamoRepository) -> None:
    repo.release_audio_claim(USER_ID, SCENARIO.id, "a", NOW)


def test_audio_claim_throttled_past_the_sdk_retries_is_a_busy_error(
    dynamodb: DynamoDBClient,
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error(
            "update_item", service_error_code="ThrottlingException", http_status_code=400
        )
        with pytest.raises(ServiceBusyError):
            _claim(repo, "a")


def test_audio_claim_propagates_other_storage_errors(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error(
            "update_item", service_error_code="InternalServerError", http_status_code=500
        )
        with pytest.raises(ClientError):
            _claim(repo, "a")
