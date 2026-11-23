from datetime import UTC, datetime

import pytest
from botocore.exceptions import ClientError
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.domain.grading import Attempt
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.profile import LearnerProfile, apply_attempt
from phishai.ports import AttemptAlreadyRecordedError, ProfileVersionConflictError
from tests.conftest import TABLE

POOL = load_demo_pool()
SCENARIO = next(s for s in POOL if s.id == "demo-email-01")
USER_ID = "8d1f6a2e-0000-4000-8000-000000000001"
OTHER_USER = "8d1f6a2e-0000-4000-8000-000000000002"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE)


def _attempt(verdict: Verdict = Verdict.PHISHING) -> Attempt:
    return Attempt(
        scenario_id=SCENARIO.id,
        type=SCENARIO.type,
        verdict=verdict,
        correct=verdict is SCENARIO.answer,
        attempted_at=NOW,
    )


def test_demo_pool_round_trip(repo: DynamoRepository) -> None:
    for scenario in POOL:
        repo.put_demo(scenario)
    voice = repo.list_demo(ScenarioType.VOICE)
    assert sorted(s.id for s in voice) == [f"demo-voice-0{i}" for i in range(1, 6)]
    assert repo.get_demo("demo-web-04") == next(s for s in POOL if s.id == "demo-web-04")
    assert repo.get_demo("demo-web-99") is None


def test_demo_list_is_empty_before_seeding(repo: DynamoRepository) -> None:
    assert repo.list_demo(ScenarioType.EMAIL) == []


def test_demo_ids_and_delete(repo: DynamoRepository) -> None:
    repo.put_demo(SCENARIO)
    assert repo.demo_ids(ScenarioType.EMAIL) == {SCENARIO.id}
    repo.delete_demo(ScenarioType.EMAIL, SCENARIO.id)
    assert repo.demo_ids(ScenarioType.EMAIL) == set()


def test_user_scenarios_are_isolated_per_user(repo: DynamoRepository) -> None:
    repo.put_scenario(USER_ID, SCENARIO)
    assert repo.get_scenario(USER_ID, SCENARIO.id) == SCENARIO
    assert repo.get_scenario(OTHER_USER, SCENARIO.id) is None
    # A demo id is never readable through the user path.
    assert repo.get_demo(SCENARIO.id) is None


def test_put_scenario_never_overwrites(repo: DynamoRepository) -> None:
    repo.put_scenario(USER_ID, SCENARIO)
    with pytest.raises(ClientError, match="ConditionalCheckFailed"):
        repo.put_scenario(USER_ID, SCENARIO)


def test_missing_profile_is_a_fresh_profile(repo: DynamoRepository) -> None:
    assert repo.get_profile(USER_ID) == LearnerProfile()


def test_save_attempt_writes_attempt_and_profile_together(repo: DynamoRepository) -> None:
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)
    assert repo.get_attempt(USER_ID, SCENARIO.id) == _attempt()
    assert repo.get_profile(USER_ID) == profile
    assert repo.get_attempt(OTHER_USER, SCENARIO.id) is None
    assert repo.get_profile(OTHER_USER) == LearnerProfile()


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


def test_quota_allows_up_to_the_limit_per_day(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    results = [repo.consume_quota(USER_ID, "2026-11-23", 2, 1_764_000_000) for _ in range(3)]
    assert results == [True, True, False]
    assert repo.consume_quota(USER_ID, "2026-11-24", 2, 1_764_086_400)
    assert repo.consume_quota(OTHER_USER, "2026-11-23", 2, 1_764_000_000)
    item = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER_ID}"}, "sk": {"S": "QUOTA#2026-11-23"}}
    )["Item"]
    assert item["count"] == {"N": "2"}
    assert item["ttl"] == {"N": "1764000000"}


def test_quota_fails_closed_when_the_table_is_unreachable(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, "missing-table")
    with pytest.raises(ClientError, match="ResourceNotFound"):
        repo.consume_quota(USER_ID, "2026-11-23", 5, 1_764_000_000)


def test_save_attempt_propagates_unexpected_errors(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, "missing-table")
    profile = apply_attempt(LearnerProfile(), SCENARIO, correct=True, attempted_at=NOW)
    with pytest.raises(ClientError):
        repo.save_attempt(USER_ID, _attempt(), profile, expected_version=0)
