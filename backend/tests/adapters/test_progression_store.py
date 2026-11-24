"""The progression store on moto: learner state, served sets, closed rounds and the pool."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    POOL_PAGE,
    POOL_WRITE_RETRIES,
    SERVED_PAGE,
    TTL_ATTRIBUTE,
    DynamoRepository,
    pool_page_sort_key,
    pool_pk,
    round_sort_key,
)
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import pool_item
from phishai.ports import LearnerWrite, PoolEntry, ProfileVersionConflictError
from tests.adapters.test_dynamodb import _canceled
from tests.conftest import TABLE

USER = "8d1f6a2e-0000-4000-8000-000000000001"
OTHER = "8d1f6a2e-0000-4000-8000-000000000002"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
SCENARIOS = load_demo_pool()


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _descriptor(n: int, *, template: str | None = None) -> PoolItem:
    return PoolItem(
        id=f"item-{n:06d}",
        template_id=template or f"tpl-{n:06d}",
        channel=ScenarioType.EMAIL,
        answer=Verdict.PHISHING,
        tier=1,
    )


def _saved_round(repo: DynamoRepository) -> tuple[ln.LearnerState, ln.ClosedRecord]:
    items = [_descriptor(n) for n in range(8)]
    state, _ = ln.start(
        ln.LearnerState(), ln.serve(items, set(), set()), round_id="round-1", now=NOW
    )
    state = state.model_copy(update={"version": 1})
    repo.save_learner(USER, LearnerWrite(state=state, expected_version=0, served=tuple(items)))
    closed_state, record = ln.close_open_round(state, NOW + timedelta(minutes=1))
    assert record is not None
    return closed_state.model_copy(update={"version": 2}), record


def test_a_missing_learner_is_a_new_learner(repo: DynamoRepository) -> None:
    assert repo.get_learner(USER) == ln.LearnerState()
    assert repo.get_served(USER, 0).ids == frozenset()


def test_state_round_trips_with_float_ratings_and_is_per_user(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=1,
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
        ),
    )
    assert repo.get_learner(USER) == state
    assert repo.get_learner(OTHER) == ln.LearnerState()
    assert repo.get_closed_round(USER, "round-1") == record
    assert repo.get_closed_round(OTHER, "round-1") is None
    assert repo.get_served(USER, 8).ids == {f"item-{n:06d}" for n in range(8)}
    assert repo.get_served(OTHER, 8).ids == frozenset()


def test_closed_rounds_carry_their_expiry(repo: DynamoRepository, dynamodb: DynamoDBClient) -> None:
    state, record = _saved_round(repo)
    expires = NOW + timedelta(days=30)
    repo.save_learner(
        USER,
        LearnerWrite(state=state, expected_version=1, closed=record, closed_expires_at=expires),
    )
    stored = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER}"}, "sk": {"S": round_sort_key("round-1")}}
    )["Item"]
    assert int(stored[TTL_ATTRIBUTE]["N"]) == int(expires.timestamp())
    with pytest.raises(ValueError, match="expiry"):
        repo.save_learner(USER, LearnerWrite(state=state, expected_version=1, closed=record))


def test_a_stale_version_writes_nothing(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(USER, LearnerWrite(state=state, expected_version=0))
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(
            USER,
            LearnerWrite(state=state, expected_version=5, closed=record, closed_expires_at=NOW),
        )
    assert repo.get_closed_round(USER, "round-1") is None
    assert repo.get_learner(USER).version == 1


def test_a_closed_round_is_stored_once(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    write = LearnerWrite(
        state=state, expected_version=1, closed=record, closed_expires_at=NOW + timedelta(days=1)
    )
    repo.save_learner(USER, write)
    again = LearnerWrite(
        state=state.model_copy(update={"version": 3}),
        expected_version=2,
        closed=record,
        closed_expires_at=NOW + timedelta(days=1),
    )
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(USER, again)
    assert repo.get_learner(USER).version == 2


def test_served_sets_span_pages_and_keep_each_id_once(repo: DynamoRepository) -> None:
    first = tuple(_descriptor(n, template="tpl-shared" if n % 2 else None) for n in range(5))
    start = SERVED_PAGE - 2  # the round straddles two pages
    state = ln.LearnerState(version=1, served_count=start + 5)
    repo.save_learner(
        USER, LearnerWrite(state=state, expected_version=0, served=first, served_from=start)
    )
    served = repo.get_served(USER, start + 5)
    assert served.ids == {i.id for i in first}
    assert "tpl-shared" in served.templates
    # Re-adding the same ids (an idempotent retry of the set update) changes nothing.
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state.model_copy(update={"version": 2}),
            expected_version=1,
            served=first,
            served_from=start,
        ),
    )
    assert repo.get_served(USER, start + 5) == served


@pytest.mark.parametrize(
    "reason", ["TransactionConflict", "ThrottlingError", "ConditionalCheckFailed"]
)
def test_contention_on_any_item_is_a_retryable_conflict(
    dynamodb: DynamoDBClient, reason: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("None", reason))
        with pytest.raises(ProfileVersionConflictError):
            repo.save_learner(
                USER,
                LearnerWrite(
                    state=ln.LearnerState(version=1), expected_version=0, served=(_descriptor(1),)
                ),
            )


def test_other_cancellations_propagate(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("ValidationError"))
        with pytest.raises(Exception, match="TransactionCanceled"):
            repo.save_learner(
                USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0)
            )
        stub.add_client_error("transact_write_items", service_error_code="InternalServerError")
        with pytest.raises(Exception, match="InternalServerError"):
            repo.save_learner(
                USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0)
            )


def test_the_pool_starts_empty_and_keeps_items_in_order(repo: DynamoRepository) -> None:
    assert repo.get_pool(ItemUse.PRACTICE) == []
    added = []
    for scenario in SCENARIOS[:6]:
        descriptor = pool_item(scenario, f"tpl-{scenario.id}", ItemUse.PRACTICE)
        repo.add_pool_item(ItemUse.PRACTICE, scenario, descriptor)
        added.append(descriptor)
    assert repo.get_pool(ItemUse.PRACTICE) == added
    assert repo.get_pool(ItemUse.ASSESSMENT) == []
    assert repo.get_pool_entry(ItemUse.PRACTICE, SCENARIOS[0].id) == PoolEntry(
        SCENARIOS[0], added[0]
    )
    assert repo.get_pool_entry(ItemUse.ASSESSMENT, SCENARIOS[0].id) is None


def test_a_descriptor_must_describe_its_own_scenario(repo: DynamoRepository) -> None:
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    with pytest.raises(ValueError, match="describes"):
        repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[1], descriptor)
    with pytest.raises(ValueError, match="describes"):
        repo.add_pool_item(ItemUse.ASSESSMENT, SCENARIOS[0], descriptor)


def test_the_same_scenario_is_never_added_twice(repo: DynamoRepository) -> None:
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    with pytest.raises(Exception, match="TransactionCanceled"):
        repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    assert repo.get_pool(ItemUse.PRACTICE) == [descriptor]


def test_pool_pages_roll_over_at_the_page_size(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Seed a full first page directly, then add through the adapter: it lands on page 1."""
    full = [_descriptor(n) for n in range(POOL_PAGE)]
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(ItemUse.PRACTICE)},
            "sk": {"S": pool_page_sort_key(0)},
            "items": {
                "L": [
                    {"M": {k: _attr(v) for k, v in d.model_dump(mode="json").items()}} for d in full
                ]
            },
        },
    )
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(ItemUse.PRACTICE)},
            "sk": {"S": "INDEX"},
            "count": {"N": str(POOL_PAGE)},
        },
    )
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    pool = repo.get_pool(ItemUse.PRACTICE)
    assert len(pool) == POOL_PAGE + 1
    assert pool[-1] == descriptor
    page1 = dynamodb.get_item(
        TableName=TABLE,
        Key={"pk": {"S": pool_pk(ItemUse.PRACTICE)}, "sk": {"S": pool_page_sort_key(1)}},
    )["Item"]
    assert len(page1["items"]["L"]) == 1


def _attr(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        return {"S": value}
    if isinstance(value, int):
        return {"N": str(value)}
    return {"L": [_attr(v) for v in value]}


def test_a_full_page_of_the_largest_descriptors_fits_in_a_dynamodb_item() -> None:
    largest = PoolItem(
        id="x" * 64,
        template_id="tpl-" + "f" * 24,
        channel=ScenarioType.EMAIL,
        answer=Verdict.LEGITIMATE,
        tier=3,
        categories=tuple(IndicatorCategory),
        use=ItemUse.ASSESSMENT,
    )
    size = len(json.dumps([largest.model_dump(mode="json")] * POOL_PAGE).encode())
    assert size < 400_000


def test_pool_adds_retry_a_concurrent_add_then_give_up_busy(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    empty_meta: dict[str, Any] = {}
    with Stubber(dynamodb) as stub:
        stub.add_response("get_item", empty_meta)
        stub.add_client_error(
            "transact_write_items", **_canceled("None", "ConditionalCheckFailed", "None")
        )
        stub.add_response("get_item", empty_meta)
        stub.add_response("transact_write_items", {})
        repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
        stub.assert_no_pending_responses()
    with Stubber(dynamodb) as stub:
        for _ in range(POOL_WRITE_RETRIES):
            stub.add_response("get_item", empty_meta)
            stub.add_client_error(
                "transact_write_items", **_canceled("None", "TransactionConflict", "None")
            )
        with pytest.raises(ServiceBusyError):
            repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    with Stubber(dynamodb) as stub:
        stub.add_response("get_item", empty_meta)
        stub.add_client_error(
            "transact_write_items", **_canceled("None", "ValidationError", "None")
        )
        with pytest.raises(Exception, match="TransactionCanceled"):
            repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
