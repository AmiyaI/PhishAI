"""DynamoDB single table repository. Key layout is documented in docs/architecture.md.

The function's role may only GetItem, PutItem and UpdateItem on the table; the
transactions below are authorized through those per item actions. Nothing here queries
or scans: the pool and the served sets are kept in pages whose keys are computed from a
count, so every read is a GetItem.
"""

import secrets
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from phishai.backoff import full_jitter
from phishai.domain.errors import ServiceBusyError
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope
from phishai.ports import (
    AttemptAlreadyRecordedError,
    LearnerWrite,
    PoolEntry,
    ProfileVersionConflictError,
    ServedSets,
    StoredScenario,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef, TransactWriteItemTypeDef

type Item = dict[str, AttributeValueTypeDef]

# The table's key attributes and TTL attribute (epoch seconds), shared with the
# infrastructure (infra/function-contract.json).
PARTITION_KEY = "pk"
SORT_KEY = "sk"
TTL_ATTRIBUTE = "expiresAt"
GLOBAL_PK = "GLOBAL"
# Concurrent paid calls all touch the global counter, and DynamoDB cancels a transaction
# that collides with another one in flight. Such a cancellation changed nothing, so the
# quota write is retried a few times before the request is refused (closed) as busy.
QUOTA_CONFLICT_RETRIES = 4
QUOTA_CONFLICT_BACKOFF_SECONDS = 0.025  # times 2^retry, with full jitter

# Pages. A pool index page holds POOL_PAGE descriptors (a few hundred bytes each at most,
# well inside the 400 KB item limit; tests/adapters pins the worst case) and a served page
# the ids and templates of SERVED_PAGE served items. Page n of either is keyed by n, so a
# reader computes every key from the count it holds.
POOL_PAGE = 500
SERVED_PAGE = 2000
POOL_WRITE_RETRIES = 4

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()
_CONDITION_FAILED = "ConditionalCheckFailed"
# The error code of a single conditional write (a transaction reports the shorter form).
_CONDITION_FAILED_EXCEPTION = "ConditionalCheckFailedException"
_CANCELED = "TransactionCanceledException"
# Cancellation reasons of a transaction that changed nothing and may succeed when retried:
# another transaction was in flight on an item, or the table was scaling.
_CONTENTION = frozenset({"TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded"})
# Errors of the whole request that the SDK already retried (standard retry mode).
_THROTTLED = frozenset({"ProvisionedThroughputExceededException", "ThrottlingException"})


def _user(user_id: str) -> str:
    return f"USER#{user_id}"


def quota_sort_key(kind: QuotaKind, day: str) -> str:
    return f"QUOTA#{kind.value}#{day}"


def audio_claim_sort_key(scenario_id: str) -> str:
    return f"AUDIOCLAIM#{scenario_id}"


def pool_pk(use: ItemUse) -> str:
    return f"POOL#{use.value}"


def served_sort_key(page: int) -> str:
    return f"SERVED#{page}"


def round_sort_key(round_id: str) -> str:
    return f"ROUND#{round_id}"


PROGRESSION_SK = "PROGRESSION"
POOL_INDEX_SK = "INDEX"


def pool_page_sort_key(page: int) -> str:
    return f"INDEX#{page}"


def pool_item_sort_key(item_id: str) -> str:
    return f"ITEM#{item_id}"


def _key(pk: str, sk: str) -> Item:
    return {PARTITION_KEY: {"S": pk}, SORT_KEY: {"S": sk}}


def _serialize(values: Mapping[str, Any]) -> Item:
    return {k: _serializer.serialize(v) for k, v in values.items()}


def _deserialize(item: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _deserializer.deserialize(v) for k, v in item.items()}


def _json(model: Scenario | Attempt | LearnerProfile) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_none=True)


def _error_code(error: ClientError) -> str:
    return error.response.get("Error", {}).get("Code", "")


def _cancellation_reasons(error: ClientError) -> list[str] | None:
    """Per item reason codes of a canceled transaction, or None for any other error.

    A transaction throttled as a whole (after the SDK's retries) is busy, never a defect.
    """
    code = _error_code(error)
    if code in _THROTTLED:
        raise ServiceBusyError from error
    if code != _CANCELED:
        return None
    return [r.get("Code", "") for r in error.response.get("CancellationReasons", [])]


class DynamoRepository:
    def __init__(
        self,
        client: DynamoDBClient,
        table_name: str,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._table = table_name
        self._sleep = sleep
        self._jitter = secrets.SystemRandom()

    def get_scenario(self, user_id: str, scenario_id: str) -> StoredScenario | None:
        # Consistent like every read here: a submit or audio request sent right after
        # generate must find the scenario, not a stale "not found".
        response = self._client.get_item(
            TableName=self._table,
            Key=_key(_user(user_id), f"SCENARIO#{scenario_id}"),
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        values = _deserialize(item)
        return StoredScenario(
            scenario=Scenario.model_validate(values["scenario"]),
            expires_at=datetime.fromtimestamp(int(values[TTL_ATTRIBUTE]), UTC),
        )

    def put_scenario(self, user_id: str, scenario: Scenario, expires_at: datetime) -> None:
        item = _key(_user(user_id), f"SCENARIO#{scenario.id}")
        item |= _serialize(
            {"scenario": _json(scenario), TTL_ATTRIBUTE: int(expires_at.timestamp())}
        )
        self._client.put_item(
            TableName=self._table, Item=item, ConditionExpression="attribute_not_exists(pk)"
        )

    def get_attempt(self, user_id: str, scenario_id: str) -> Attempt | None:
        response = self._client.get_item(
            TableName=self._table,
            Key=_key(_user(user_id), f"ATTEMPT#{scenario_id}"),
            ConsistentRead=True,
        )
        item = response.get("Item")
        return Attempt.model_validate(_deserialize(item)["attempt"]) if item else None

    def get_profile(self, user_id: str) -> LearnerProfile:
        response = self._client.get_item(
            TableName=self._table, Key=_key(_user(user_id), "PROFILE"), ConsistentRead=True
        )
        item = response.get("Item")
        return (
            LearnerProfile.model_validate(_deserialize(item)["profile"])
            if item
            else LearnerProfile()
        )

    def save_attempt(
        self, user_id: str, attempt: Attempt, profile: LearnerProfile, expected_version: int
    ) -> None:
        """Record the attempt and the updated profile in one transaction.

        Raises AttemptAlreadyRecordedError when an attempt for the scenario exists, and
        ProfileVersionConflictError when the stored profile is not at expected_version or
        the transaction met contention (another transaction in flight, or throttling); the
        caller re-reads and retries. A transaction throttled past the SDK's retries raises
        ServiceBusyError. Attempts carry no TTL: they are kept with the profile.
        """
        attempt_item = _key(_user(user_id), f"ATTEMPT#{attempt.scenario_id}")
        attempt_item |= _serialize({"attempt": _json(attempt)})
        profile_item = _key(_user(user_id), "PROFILE")
        profile_item |= _serialize({"version": profile.version, "profile": _json(profile)})
        attempt_put: TransactWriteItemTypeDef = {
            "Put": {
                "TableName": self._table,
                "Item": attempt_item,
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }
        profile_put: TransactWriteItemTypeDef = (
            {
                "Put": {
                    "TableName": self._table,
                    "Item": profile_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            }
            if expected_version == 0
            else {
                "Put": {
                    "TableName": self._table,
                    "Item": profile_item,
                    "ConditionExpression": "version = :expected",
                    "ExpressionAttributeValues": {":expected": {"N": str(expected_version)}},
                }
            }
        )
        try:
            self._client.transact_write_items(TransactItems=[attempt_put, profile_put])
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if reasons[:1] == [_CONDITION_FAILED]:
                raise AttemptAlreadyRecordedError from error
            if reasons[1:2] == [_CONDITION_FAILED] or _CONTENTION.intersection(reasons):
                raise ProfileVersionConflictError from error
            raise

    def claim_audio(
        self, user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """Take the right to synthesize this scenario's audio, once, for a limited time.

        One conditional PutItem: it succeeds when no claim exists or the existing one has
        expired. DynamoDB deletes expired items lazily, so expiry is checked in the condition
        and not left to TTL; the TTL attribute only cleans the item up afterwards. Returns
        False when another request holds a live claim. Throttling past the SDK's retries is
        ServiceBusyError; any other error propagates (fail closed).
        """
        item = _key(_user(user_id), audio_claim_sort_key(scenario_id))
        item |= _serialize({"claimedBy": token, TTL_ATTRIBUTE: int(expires_at.timestamp())})
        try:
            self._client.put_item(
                TableName=self._table,
                Item=item,
                ConditionExpression="attribute_not_exists(pk) OR #ttl <= :now",
                ExpressionAttributeNames={"#ttl": TTL_ATTRIBUTE},
                ExpressionAttributeValues={":now": {"N": str(int(now.timestamp()))}},
            )
        except ClientError as error:
            code = _error_code(error)
            if code in _THROTTLED:
                raise ServiceBusyError from error
            if code == _CONDITION_FAILED_EXCEPTION:
                return False
            raise
        return True

    def release_audio_claim(
        self, user_id: str, scenario_id: str, token: str, now: datetime
    ) -> None:
        """Expire the claim now, if this token still owns it. A claim another request took
        over, or one that is gone, is left alone. (The function may not DeleteItem; an
        expiry in the past frees the claim and TTL removes the item.)"""
        try:
            self._client.update_item(
                TableName=self._table,
                Key=_key(_user(user_id), audio_claim_sort_key(scenario_id)),
                UpdateExpression="SET #ttl = :now",
                ConditionExpression="claimedBy = :token",
                ExpressionAttributeNames={"#ttl": TTL_ATTRIBUTE},
                ExpressionAttributeValues={
                    ":now": {"N": str(int(now.timestamp()))},
                    ":token": {"S": token},
                },
            )
        except ClientError as error:
            if _error_code(error) != _CONDITION_FAILED_EXCEPTION:
                raise

    def _counter(self, pk: str, sk: str, limit: int, expires_at: int) -> TransactWriteItemTypeDef:
        return {
            "Update": {
                "TableName": self._table,
                "Key": _key(pk, sk),
                "UpdateExpression": "ADD #count :one SET #ttl = :ttl",
                "ConditionExpression": "attribute_not_exists(#count) OR #count < :limit",
                "ExpressionAttributeNames": {"#count": "count", "#ttl": TTL_ATTRIBUTE},
                "ExpressionAttributeValues": {
                    ":one": {"N": "1"},
                    ":ttl": {"N": str(expires_at)},
                    ":limit": {"N": str(limit)},
                },
            }
        }

    def consume_quota(
        self, user_id: str, kind: QuotaKind, day: str, limits: QuotaLimits, expires_at: int
    ) -> QuotaScope | None:
        """Increment the learner's and the global counter for the day, both or neither.

        One transaction holds both conditional increments, so a refusal by either counter
        leaves both untouched: a refused call never consumes allowance, and repeated
        refusals cannot inflate a counter. Contention is retried with jittered backoff and
        raises ServiceBusyError when it persists; any other error propagates.
        """
        sk = quota_sort_key(kind, day)
        items = [
            self._counter(_user(user_id), sk, limits.per_user, expires_at),
            self._counter(GLOBAL_PK, sk, limits.global_, expires_at),
        ]
        for attempt in range(QUOTA_CONFLICT_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            try:
                self._client.transact_write_items(TransactItems=items)
            except ClientError as error:
                reasons = _cancellation_reasons(error)
                if reasons is None or len(reasons) != len(items):
                    raise
                if reasons[0] == _CONDITION_FAILED:
                    return QuotaScope.USER
                if reasons[1] == _CONDITION_FAILED:
                    return QuotaScope.GLOBAL
                if _CONTENTION.intersection(reasons):
                    continue
                raise
            return None
        raise ServiceBusyError

    # Progression

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        response = self._client.get_item(
            TableName=self._table, Key=_key(pk, sk), ConsistentRead=True
        )
        item = response.get("Item")
        return _deserialize(item) if item else None

    def get_learner(self, user_id: str) -> LearnerState:
        values = self._get(_user(user_id), PROGRESSION_SK)
        if values is None:
            return LearnerState()
        # Stored as JSON text: the skill ratings are floats, which DynamoDB numbers reject.
        return LearnerState.model_validate_json(values["state"])

    def get_served(self, user_id: str, served_count: int) -> ServedSets:
        ids: set[str] = set()
        templates: set[str] = set()
        pages = -(-served_count // SERVED_PAGE)
        for page in range(pages):
            values = self._get(_user(user_id), served_sort_key(page)) or {}
            ids |= values.get("ids", set())
            templates |= values.get("templates", set())
        return ServedSets(ids=frozenset(ids), templates=frozenset(templates))

    def save_learner(self, user_id: str, write: LearnerWrite) -> None:
        state_item = _key(_user(user_id), PROGRESSION_SK) | _serialize(
            {"version": write.state.version, "state": write.state.model_dump_json()}
        )
        state_put: TransactWriteItemTypeDef = (
            {
                "Put": {
                    "TableName": self._table,
                    "Item": state_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            }
            if write.expected_version == 0
            else {
                "Put": {
                    "TableName": self._table,
                    "Item": state_item,
                    "ConditionExpression": "version = :expected",
                    "ExpressionAttributeValues": {":expected": {"N": str(write.expected_version)}},
                }
            }
        )
        items: list[TransactWriteItemTypeDef] = [state_put]
        pages: dict[int, list[PoolItem]] = {}
        for offset, served in enumerate(write.served):
            pages.setdefault((write.served_from + offset) // SERVED_PAGE, []).append(served)
        for page, served_items in pages.items():
            items.append(
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(_user(user_id), served_sort_key(page)),
                        # ADD to a string set is idempotent, so a served id is kept once.
                        "UpdateExpression": "ADD ids :ids, templates :templates",
                        "ExpressionAttributeValues": {
                            ":ids": {"SS": sorted({i.id for i in served_items})},
                            ":templates": {"SS": sorted({i.template_id for i in served_items})},
                        },
                    }
                }
            )
        if write.closed is not None:
            if write.closed_expires_at is None:
                raise ValueError("a closed round is stored with its expiry")
            record = _key(_user(user_id), round_sort_key(write.closed.round.id)) | _serialize(
                {
                    "record": write.closed.model_dump_json(),
                    TTL_ATTRIBUTE: int(write.closed_expires_at.timestamp()),
                }
            )
            items.append(
                {
                    "Put": {
                        "TableName": self._table,
                        "Item": record,
                        "ConditionExpression": "attribute_not_exists(pk)",
                    }
                }
            )
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise ProfileVersionConflictError from error
            raise

    def get_closed_round(self, user_id: str, round_id: str) -> ClosedRecord | None:
        values = self._get(_user(user_id), round_sort_key(round_id))
        return ClosedRecord.model_validate_json(values["record"]) if values else None

    # The shared pool

    def get_pool(self, use: ItemUse) -> list[PoolItem]:
        meta = self._get(pool_pk(use), POOL_INDEX_SK)
        count = int(meta["count"]) if meta else 0
        items: list[PoolItem] = []
        for page in range(-(-count // POOL_PAGE)):
            values = self._get(pool_pk(use), pool_page_sort_key(page)) or {}
            items += [PoolItem.model_validate(d) for d in values.get("items", [])]
        return items

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None:
        values = self._get(pool_pk(use), pool_item_sort_key(item_id))
        if values is None:
            return None
        return PoolEntry(
            scenario=Scenario.model_validate(values["scenario"]),
            item=PoolItem.model_validate(values["item"]),
        )

    def add_pool_item(self, use: ItemUse, scenario: Scenario, item: PoolItem) -> None:
        """Put the scenario, bump the index count from the value read, and append the
        descriptor to the page that count selects, in one transaction. A concurrent add
        fails the count condition; it is re-read and retried with jittered backoff."""
        if item.id != scenario.id or item.use is not use:
            raise ValueError("a pool descriptor describes its own scenario and pool")
        stored = _key(pool_pk(use), pool_item_sort_key(item.id)) | _serialize(
            {"scenario": _json(scenario), "item": item.model_dump(mode="json")}
        )
        for attempt in range(POOL_WRITE_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            meta = self._get(pool_pk(use), POOL_INDEX_SK)
            count = int(meta["count"]) if meta else 0
            count_condition = "attribute_not_exists(#count)" if count == 0 else "#count = :expected"
            values: Item = {":next": {"N": str(count + 1)}}
            if count:
                values[":expected"] = {"N": str(count)}
            items: list[TransactWriteItemTypeDef] = [
                {
                    "Put": {
                        "TableName": self._table,
                        "Item": stored,
                        "ConditionExpression": "attribute_not_exists(pk)",
                    }
                },
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(pool_pk(use), POOL_INDEX_SK),
                        "UpdateExpression": "SET #count = :next",
                        "ConditionExpression": count_condition,
                        "ExpressionAttributeNames": {"#count": "count"},
                        "ExpressionAttributeValues": values,
                    }
                },
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(pool_pk(use), pool_page_sort_key(count // POOL_PAGE)),
                        "UpdateExpression": "SET #items = list_append("
                        "if_not_exists(#items, :empty), :new)",
                        "ExpressionAttributeNames": {"#items": "items"},
                        "ExpressionAttributeValues": {
                            ":empty": {"L": []},
                            ":new": {"L": [_serializer.serialize(item.model_dump(mode="json"))]},
                        },
                    }
                },
            ]
            try:
                self._client.transact_write_items(TransactItems=items)
            except ClientError as error:
                reasons = _cancellation_reasons(error)
                if reasons is None or len(reasons) != len(items):
                    raise
                if reasons[0] == _CONDITION_FAILED:
                    raise  # the scenario id is already in the pool: a defect, never a retry
                if reasons[1] == _CONDITION_FAILED or _CONTENTION.intersection(reasons):
                    continue
                raise
            return
        raise ServiceBusyError
