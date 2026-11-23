"""DynamoDB single table repository. Key layout is documented in docs/architecture.md."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioType
from phishai.domain.profile import LearnerProfile
from phishai.ports import AttemptAlreadyRecordedError, ProfileVersionConflictError

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef, TransactWriteItemTypeDef

type Item = dict[str, AttributeValueTypeDef]

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()
_CONDITION_FAILED = "ConditionalCheckFailed"


def _user(user_id: str) -> str:
    return f"USER#{user_id}"


def _pool(scenario_type: ScenarioType) -> str:
    return f"POOL#{scenario_type.value}"


def _key(pk: str, sk: str) -> Item:
    return {"pk": {"S": pk}, "sk": {"S": sk}}


def _serialize(values: Mapping[str, Any]) -> Item:
    return {k: _serializer.serialize(v) for k, v in values.items()}


def _deserialize(item: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _deserializer.deserialize(v) for k, v in item.items()}


def _json(model: Scenario | Attempt | LearnerProfile) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_none=True)


class DynamoRepository:
    def __init__(self, client: DynamoDBClient, table_name: str) -> None:
        self._client = client
        self._table = table_name

    # Demo pool

    def put_demo(self, scenario: Scenario) -> None:
        item = _key(_pool(scenario.type), f"SCENARIO#{scenario.id}")
        item |= _serialize({"scenario": _json(scenario)})
        self._client.put_item(TableName=self._table, Item=item)

    def delete_demo(self, scenario_type: ScenarioType, scenario_id: str) -> None:
        key = _key(_pool(scenario_type), f"SCENARIO#{scenario_id}")
        self._client.delete_item(TableName=self._table, Key=key)

    def demo_ids(self, scenario_type: ScenarioType) -> set[str]:
        return {s.id for s in self.list_demo(scenario_type)}

    def list_demo(self, scenario_type: ScenarioType) -> list[Scenario]:
        paginator = self._client.get_paginator("query")
        pages = paginator.paginate(
            TableName=self._table,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues={
                ":pk": {"S": _pool(scenario_type)},
                ":prefix": {"S": "SCENARIO#"},
            },
        )
        return [
            Scenario.model_validate(_deserialize(item)["scenario"])
            for page in pages
            for item in page.get("Items", [])
        ]

    def get_demo(self, scenario_id: str) -> Scenario | None:
        for scenario_type in ScenarioType:
            scenario = self._get_scenario(_pool(scenario_type), scenario_id)
            if scenario is not None:
                return scenario
        return None

    # Learner data

    def _get_scenario(self, pk: str, scenario_id: str) -> Scenario | None:
        response = self._client.get_item(
            TableName=self._table, Key=_key(pk, f"SCENARIO#{scenario_id}")
        )
        item = response.get("Item")
        return Scenario.model_validate(_deserialize(item)["scenario"]) if item else None

    def get_scenario(self, user_id: str, scenario_id: str) -> Scenario | None:
        return self._get_scenario(_user(user_id), scenario_id)

    def put_scenario(self, user_id: str, scenario: Scenario) -> None:
        item = _key(_user(user_id), f"SCENARIO#{scenario.id}")
        item |= _serialize({"scenario": _json(scenario)})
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

        Raises AttemptAlreadyRecordedError when an attempt for the scenario exists and
        ProfileVersionConflictError when the stored profile is not at expected_version.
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
        items = [attempt_put, profile_put]
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                raise
            reasons = [r.get("Code") for r in error.response.get("CancellationReasons", [])]
            if reasons[:1] == [_CONDITION_FAILED]:
                raise AttemptAlreadyRecordedError from error
            if reasons[1:2] == [_CONDITION_FAILED]:
                raise ProfileVersionConflictError from error
            raise

    def consume_quota(self, user_id: str, day: str, limit: int, expires_at: int) -> bool:
        """Atomically count one call. False when the day's limit is already reached."""
        try:
            self._client.update_item(
                TableName=self._table,
                Key=_key(_user(user_id), f"QUOTA#{day}"),
                UpdateExpression="ADD #count :one SET #ttl = :ttl",
                ConditionExpression="attribute_not_exists(#count) OR #count < :limit",
                ExpressionAttributeNames={"#count": "count", "#ttl": "ttl"},
                ExpressionAttributeValues={
                    ":one": {"N": "1"},
                    ":ttl": {"N": str(expires_at)},
                    ":limit": {"N": str(limit)},
                },
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True
