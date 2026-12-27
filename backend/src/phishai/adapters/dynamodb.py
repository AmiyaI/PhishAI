"""DynamoDB single table repository. Key layout is documented in docs/architecture.md.

The function's role may only GetItem, PutItem and UpdateItem on the table; the
transactions below are authorized through those per item actions. Nothing here queries
or scans: the pool and the served sets are kept in pages whose keys are computed from a
count, so every read is a GetItem.
"""

import secrets
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Self
from uuid import UUID, uuid5

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import BotoCoreError, ClientError

from phishai.backoff import full_jitter
from phishai.domain.b2b import (
    BILLING_EVENT_RETENTION,
    BillingEventRecord,
    CertificateRecord,
    OrganizationRecord,
    OrgInviteRecord,
    UserB2BRecord,
)
from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.errors import ServiceBusyError
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.persisted import (
    json_only,
    read_document,
    read_json,
    read_json_list,
    storage_document,
    storage_json,
    storage_json_list,
)
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
from phishai.domain.progression.pool import Reservation, live_reservations
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.progression.standing import (
    ItemState,
    item_state,
    needs_judgement,
    premise_changed,
    revalidated,
)
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope
from phishai.domain.waitlist import WaitlistEntry
from phishai.observability import logger
from phishai.ports import (
    AttemptAlreadyRecordedError,
    B2BConflictError,
    LearnerWrite,
    PoolAddOutcome,
    PoolEntry,
    PoolSnapshot,
    ProfileVersionConflictError,
    ProgressionLogOutOfStepError,
    QuotaCounts,
    ServedSets,
    StoredScenario,
    WaitlistAdmission,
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
# A log page holds LOG_PAGE entries of a learner's answer log or module event log, each a
# few hundred bytes of ids, times and flags (tests/adapters pins the worst case). An append
# is billed on the page's size (twice, in a transaction), so pages stay small: about 10 KB.
LOG_PAGE = 25
POOL_WRITE_RETRIES = 4

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()
_CONDITION_FAILED = "ConditionalCheckFailed"
# The error code of a single conditional write (a transaction reports the shorter form).
_CONDITION_FAILED_EXCEPTION = "ConditionalCheckFailedException"
_CANCELED = "TransactionCanceledException"
_TRANSACTION_CONFLICT = "TransactionConflictException"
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


# A learner's progression in storage: the items save_learner writes under USER#<sub>, the
# state and these prefixed pages and records. The one definition of "progression state":
# backend/scripts/reset_learner.py deletes exactly these, and never the learner's other
# items (profile, attempts, generated scenarios, the daily quota counters).
# tests/adapters/test_reset_learner.py fails when a sort key built here is in neither set.
PROGRESSION_SK = "PROGRESSION"
SERVED_PREFIX = "SERVED#"
ROUND_PREFIX = "ROUND#"
ANSWERS_PREFIX = "ANSWERS#"
MODULE_EVENTS_PREFIX = "MODULEEVENTS#"
PROGRESSION_PREFIXES = (SERVED_PREFIX, ROUND_PREFIX, ANSWERS_PREFIX, MODULE_EVENTS_PREFIX)


def is_progression_sort_key(sort_key: str) -> bool:
    """Whether a USER#<sub> item belongs to the learner's progression."""
    return sort_key == PROGRESSION_SK or sort_key.startswith(PROGRESSION_PREFIXES)


def served_sort_key(page: int) -> str:
    return f"{SERVED_PREFIX}{page}"


def round_sort_key(round_id: str) -> str:
    return f"{ROUND_PREFIX}{round_id}"


def answer_log_sort_key(page: int) -> str:
    return f"{ANSWERS_PREFIX}{page}"


def module_events_sort_key(page: int) -> str:
    return f"{MODULE_EVENTS_PREFIX}{page}"


POOL_INDEX_SK = "INDEX"


def pool_page_sort_key(page: int) -> str:
    return f"INDEX#{page}"


def pool_item_sort_key(item_id: str) -> str:
    return f"ITEM#{item_id}"


def pool_template_sort_key(template_id: str, generation: int = 0) -> str:
    """The permanent claim of one generation of a template (PoolItem.generation): the
    first keeps the key it always had, a replacement adds its generation."""
    if generation == 0:
        return f"TEMPLATE#{template_id}"
    return f"TEMPLATE#{template_id}#{generation}"


# The waitlist (docs/architecture.md, Data model): one item per address, keyed by the
# normalised address, and one count of the joins admitted, which caps the list: every
# entry was written by an admitted join, so the entries stored never outnumber it. Only
# joins write the count, and nothing ever lowers it or sets it (scripts/waitlist.py has no
# such command), because a count lowered by deleting entries would depend on which
# addresses were listed, and every later answer with it. Capacity comes back only by
# raising WAITLIST_MAX_ENTRIES. The script queries this partition with the owner's own
# credentials; the function never queries.
WAITLIST_PK = "WAITLIST"
WAITLIST_COUNT_SK = "COUNT"
WAITLIST_COUNT_ATTRIBUTE = "count"
# What an entry keeps of its address's first admitted join (a repeat never changes them,
# so it can neither extend the entry's retention nor replace its record of consent), and
# a revision every admitted join replaces with a new random value, so the owner's purge
# deletes an entry only as it was exported, however soon a repeat followed.
WAITLIST_JOINED_ATTRIBUTE = "joinedOn"
WAITLIST_CONSENT_ATTRIBUTE = "consentVersion"
WAITLIST_SOURCE_ATTRIBUTE = "source"  # "" when the first join named no source
WAITLIST_REVISION_ATTRIBUTE = "revision"
_REVISION_BYTES = 16
# A join that stores nothing (the hidden field filled) makes the very same update on this
# item instead of an entry, so its transaction has the same operations, expressions and
# cost as one that stores (two Updates, one write each) with the actions the function
# already has. It holds what the first such join named (a day, a consent version, a
# source) and a revision, never an address, and expires like an entry.
WAITLIST_DISCARDED_SK = "DISCARDED"


def waitlist_entry_sort_key(email: str) -> str:
    return f"ENTRY#{email}"


POOL_PARKED_SK = "PARKED"
# Logged once per pool read, with the count only (pool_items_unwritable), when descriptors
# hold a value no stored document holds (phishai.domain.persisted): no learner's round
# could be written holding one, so they are held unverified, never served, their templates
# still claimed (docs/architecture.md, Stored records).
POOL_ITEMS_UNWRITABLE = "pool items unwritable"
# Namespace of the idempotency tokens of parking transactions (any fixed UUID).
_PARK_TOKENS = UUID("4f1d1c52-6b1e-4f7a-9a52-0c9e8d6a1b37")


def _template_day(text: str) -> tuple[str, date] | None:
    """A templateDays entry, `<template>@<UTC date>`, as (template, date); None for one
    without a date (a serve that recorded none), which no revisit rule can use."""
    template, _, day = text.rpartition("@")
    try:
        return (template, date.fromisoformat(day)) if template and day else None
    except ValueError:
        return None


def _key(pk: str, sk: str) -> Item:
    return {PARTITION_KEY: {"S": pk}, SORT_KEY: {"S": sk}}


def _number(value: Any) -> Any:
    """A document value with JSON numbers where DynamoDB holds them: a stored model's
    document is a JSON document (persisted.storage_document), and a number read back is a
    Decimal, which a dump would turn into a string. So an integral number reads as an int
    (DynamoDB stores 1.0 as 1: they are one number) and any other as the float that is
    exactly that number, which _dynamo writes back as the same digits. A number no float
    holds exactly stays a Decimal, which no release writes in a document: kept as read in a
    field the model does not know, and refused by a write rather than altered
    (phishai.domain.persisted)."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        exact = float(value)
        return exact if Decimal(repr(exact)) == value else value
    if isinstance(value, dict):
        return {k: _number(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_number(v) for v in value]
    return value


def _dynamo(value: Any) -> Any:
    """The inverse of _number for writing: a float (which TypeSerializer refuses) becomes
    the Decimal of its shortest exact text, so a fractional number a newer release stored
    is written back as stored."""
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, dict):
        return {k: _dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_dynamo(v) for v in value]
    return value


def _serialize(values: Mapping[str, Any]) -> Item:
    return {k: _serializer.serialize(_dynamo(v)) for k, v in values.items()}


def _deserialize(item: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _number(_deserializer.deserialize(v)) for k, v in item.items()}


def _json(model: Scenario | Attempt | LearnerProfile) -> dict[str, Any]:
    """A record stored as a map, unknown fields included (phishai.domain.persisted)."""
    return storage_document(model, exclude_none=True)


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


@dataclass(frozen=True, slots=True)
class PoolRevalidation:
    """What revalidate_pool did: how many descriptors it judged under the content rules in
    force, and how many of those failed, by the rule they broke (those are withdrawn, their
    templates free for a replacement); parked descriptors adopted, and any the busy index
    kept from adoption, which a rerun finishes. premise_changed counts those of the judged
    whose recorded premise is not their entry's now (withdrawn whatever their content; a
    rejected one may be among them)."""

    checked: int
    rejected: Mapping[str, int]
    adopted: int
    still_parked: int
    premise_changed: int = 0
    withdrawn: int = 0  # of the judged, those item_state now withdraws, for any reason

    @classmethod
    def of(cls, judged: Sequence[PoolItem], adopted: int, still_parked: int) -> Self:
        """The summary of the descriptors one revalidation judged (standing.revalidated)."""
        return cls(
            checked=len(judged),
            rejected=dict(sorted(Counter(i.rejected for i in judged if i.rejected).items())),
            adopted=adopted,
            still_parked=still_parked,
            premise_changed=sum(premise_changed(i) for i in judged),
            withdrawn=sum(item_state(i) is ItemState.WITHDRAWN for i in judged),
        )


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
            scenario=read_document(Scenario, values["scenario"]),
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
        return read_document(Attempt, _deserialize(item)["attempt"]) if item else None

    def get_profile(self, user_id: str) -> LearnerProfile:
        response = self._client.get_item(
            TableName=self._table, Key=_key(_user(user_id), "PROFILE"), ConsistentRead=True
        )
        item = response.get("Item")
        return (
            read_document(LearnerProfile, _deserialize(item)["profile"])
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
        attempt_put: TransactWriteItemTypeDef = {
            "Put": {
                "TableName": self._table,
                "Item": attempt_item,
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }
        profile_write = self._versioned(
            _key(_user(user_id), "PROFILE"),
            {"profile": _json(profile)},
            profile.version,
            expected_version,
        )
        try:
            self._client.transact_write_items(TransactItems=[attempt_put, profile_write])
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if reasons[:1] == [_CONDITION_FAILED]:
                raise AttemptAlreadyRecordedError from error
            if reasons[1:2] == [_CONDITION_FAILED] or _CONTENTION.intersection(reasons):
                raise ProfileVersionConflictError from error
            raise

    def _versioned(
        self, key: Item, values: Mapping[str, Any], version: int, expected: int
    ) -> TransactWriteItemTypeDef:
        """Write a versioned item's attributes if its stored version is still `expected` (0:
        the item must not exist yet). An UpdateItem that sets only the attributes this
        release writes, never a Put of the whole item, so an attribute a newer release
        added to the item survives this release rewriting it (docs/architecture.md, Stored
        records)."""
        attributes = {"version": version, **values}
        serialized = _serialize(attributes)
        names = {f"#a{n}": name for n, name in enumerate(attributes)}
        bound: Item = {f":a{n}": serialized[name] for n, name in enumerate(attributes)}
        condition = "attribute_not_exists(pk)"
        if expected:
            condition = "#a0 = :expected"
            bound[":expected"] = {"N": str(expected)}
        return {
            "Update": {
                "TableName": self._table,
                "Key": key,
                "UpdateExpression": "SET " + ", ".join(f"{n} = :{n[1:]}" for n in names),
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": bound,
            }
        }

    def claim_audio(
        self, user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """Take the right to synthesize this scenario's audio, once, for a limited time."""
        return self._claim(_user(user_id), scenario_id, token, now, expires_at)

    def release_audio_claim(
        self, user_id: str, scenario_id: str, token: str, now: datetime
    ) -> None:
        self._release_claim(_user(user_id), scenario_id, token, now)

    def claim_pool_audio(
        self, use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """The same claim for a pool item, one per item whoever asks (POOL#<use>)."""
        return self._claim(pool_pk(use), item_id, token, now, expires_at)

    def release_pool_audio_claim(
        self, use: ItemUse, item_id: str, token: str, now: datetime
    ) -> None:
        self._release_claim(pool_pk(use), item_id, token, now)

    def _claim(
        self, pk: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """One conditional UpdateItem: it succeeds when no claim exists or the existing one
        has expired. DynamoDB deletes expired items lazily, so expiry is checked in the
        condition and not left to TTL; the TTL attribute only cleans the item up afterwards.
        An update, not a Put, so taking over an expired claim sets only what this release
        writes. Returns False when another request holds a live claim. Throttling past the
        SDK's retries is ServiceBusyError; any other error propagates (fail closed).
        """
        try:
            self._client.update_item(
                TableName=self._table,
                Key=_key(pk, audio_claim_sort_key(scenario_id)),
                UpdateExpression="SET claimedBy = :token, #ttl = :expires",
                ConditionExpression="attribute_not_exists(pk) OR #ttl <= :now",
                ExpressionAttributeNames={"#ttl": TTL_ATTRIBUTE},
                ExpressionAttributeValues={
                    ":now": {"N": str(int(now.timestamp()))},
                    ":token": {"S": token},
                    ":expires": {"N": str(int(expires_at.timestamp()))},
                },
            )
        except ClientError as error:
            code = _error_code(error)
            if code in _THROTTLED:
                raise ServiceBusyError from error
            if code == _CONDITION_FAILED_EXCEPTION:
                return False
            raise
        return True

    def _release_claim(self, pk: str, scenario_id: str, token: str, now: datetime) -> None:
        """Expire the claim now, if this token still owns it. A claim another request took
        over, or one that is gone, is left alone. (The function may not DeleteItem; an
        expiry in the past frees the claim and TTL removes the item.)"""
        try:
            self._client.update_item(
                TableName=self._table,
                Key=_key(pk, audio_claim_sort_key(scenario_id)),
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

    def quota_counts(self, user_id: str, kind: QuotaKind, day: str) -> QuotaCounts:
        sk = quota_sort_key(kind, day)
        user = self._get(_user(user_id), sk) or {}
        everyone = self._get(GLOBAL_PK, sk) or {}
        return QuotaCounts(user=int(user.get("count", 0)), global_=int(everyone.get("count", 0)))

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

    # Waitlist

    def admit_waitlist_join(
        self, entry: WaitlistEntry, max_entries: int, *, store: bool
    ) -> WaitlistAdmission:
        """Add one to the count of admitted joins while it is below max_entries and, in the
        same transaction, update the entry (store) or the discarded item (not store): both
        or neither. The update is the same whatever is listed: the first join's day,
        consent version, source and expiry are set only if absent, so a repeat keeps them,
        and the revision is always replaced. Which address is listed therefore changes
        neither the outcome nor the count nor the operations made: one transaction of two
        Updates with the same expressions, then one read of the count. Contention is
        retried as for the quota counters.

        The transaction alone decides the join. The read after it is for monitoring, so a
        failure of that read never changes the outcome (review round four: a committed join
        was answered 500 because the read failed): the count is then None."""
        sort_key = waitlist_entry_sort_key(entry.email) if store else WAITLIST_DISCARDED_SK
        names = {
            "#joined": WAITLIST_JOINED_ATTRIBUTE,
            "#consent": WAITLIST_CONSENT_ATTRIBUTE,
            "#source": WAITLIST_SOURCE_ATTRIBUTE,
            "#expires": TTL_ATTRIBUTE,
            "#revision": WAITLIST_REVISION_ATTRIBUTE,
        }
        first_join = {
            ":joined": entry.joined_on,
            ":consent": entry.consent_version,
            ":source": entry.source or "",
            ":expires": entry.expires_at,
        }
        expression = (
            "SET #joined = if_not_exists(#joined, :joined),"
            " #consent = if_not_exists(#consent, :consent),"
            " #source = if_not_exists(#source, :source),"
            " #expires = if_not_exists(#expires, :expires),"
            " #revision = :revision"
        )
        count: TransactWriteItemTypeDef = {
            "Update": {
                "TableName": self._table,
                "Key": _key(WAITLIST_PK, WAITLIST_COUNT_SK),
                "UpdateExpression": "ADD #count :one",
                "ConditionExpression": "attribute_not_exists(#count) OR #count < :cap",
                "ExpressionAttributeNames": {"#count": WAITLIST_COUNT_ATTRIBUTE},
                "ExpressionAttributeValues": {
                    ":one": {"N": "1"},
                    ":cap": {"N": str(max_entries)},
                },
            }
        }
        for attempt in range(QUOTA_CONFLICT_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            # A new revision on every attempt and every join, even within one second.
            revision = {":revision": secrets.token_hex(_REVISION_BYTES)}
            target: TransactWriteItemTypeDef = {
                "Update": {
                    "TableName": self._table,
                    "Key": _key(WAITLIST_PK, sort_key),
                    "UpdateExpression": expression,
                    "ExpressionAttributeNames": names,
                    "ExpressionAttributeValues": _serialize(first_join | revision),
                }
            }
            items = [count, target]
            try:
                self._client.transact_write_items(TransactItems=items)
            except ClientError as error:
                reasons = _cancellation_reasons(error)
                if reasons is None or len(reasons) != len(items):
                    raise
                if reasons[0] == _CONDITION_FAILED:
                    return WaitlistAdmission(admitted=False, count=self._count_after())
                if _CONTENTION.intersection(reasons):
                    continue
                raise
            return WaitlistAdmission(admitted=True, count=self._count_after())
        raise ServiceBusyError

    def _count_after(self) -> int | None:
        """The count of admitted joins after a decided admission, or None when it cannot be
        read (any storage or connection error): the admission stands either way."""
        try:
            item = self._get(WAITLIST_PK, WAITLIST_COUNT_SK) or {}
        except ClientError, BotoCoreError:
            return None
        return int(item.get(WAITLIST_COUNT_ATTRIBUTE, 0))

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
        return read_json(LearnerState, values["state"])

    def get_served(self, user_id: str, served_count: int) -> ServedSets:
        ids: set[str] = set()
        templates: set[str] = set()
        days: set[tuple[str, date]] = set()
        pages = -(-served_count // SERVED_PAGE)
        for page in range(pages):
            values = self._get(_user(user_id), served_sort_key(page)) or {}
            ids |= values.get("ids", set())
            templates |= values.get("templates", set())
            days |= {d for text in values.get("templateDays", set()) if (d := _template_day(text))}
        return ServedSets(ids=frozenset(ids), templates=frozenset(templates), days=frozenset(days))

    def save_learner(self, user_id: str, write: LearnerWrite) -> None:
        state_write = self._versioned(
            _key(_user(user_id), PROGRESSION_SK),
            {"state": storage_json(write.state)},
            write.state.version,
            write.expected_version,
        )
        items: list[TransactWriteItemTypeDef] = [state_write]
        pages: dict[int, list[PoolItem]] = {}
        for offset, served in enumerate(write.served):
            pages.setdefault((write.served_from + offset) // SERVED_PAGE, []).append(served)
        for page, served_items in pages.items():
            templates = sorted({i.template_id for i in served_items})
            day = write.served_on.isoformat() if write.served_on else ""
            items.append(
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(_user(user_id), served_sort_key(page)),
                        # ADD to a string set is idempotent, so a served id is kept once.
                        # templateDays (<template>@<UTC date>): when each premise was met.
                        "UpdateExpression": "ADD ids :ids, templates :templates,"
                        " templateDays :days",
                        "ExpressionAttributeValues": {
                            ":ids": {"SS": sorted({i.id for i in served_items})},
                            ":templates": {"SS": templates},
                            ":days": {"SS": [f"{t}@{day}" for t in templates]},
                        },
                    }
                }
            )
        first_log = len(items)
        items += self._log_appends(user_id, answer_log_sort_key, write.answers, write.answers_from)
        items += self._log_appends(user_id, module_events_sort_key, write.events, write.events_from)
        logs = range(first_log, len(items))
        if write.closed is not None:
            if write.closed_expires_at is None:
                raise ValueError("a closed round is stored with its expiry")
            record = _key(_user(user_id), round_sort_key(write.closed.round.id)) | _serialize(
                {
                    "record": storage_json(write.closed),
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
            if reasons[:1] == [_CONDITION_FAILED] or _CONTENTION.intersection(reasons):
                raise ProfileVersionConflictError from error
            if any(i < len(reasons) and reasons[i] == _CONDITION_FAILED for i in logs):
                # The state's version matched, so no other write raced this one: the logs
                # hold entries the state does not count. Counts only, no learner.
                logger.error("progression log out of step")
                raise ProgressionLogOutOfStepError from error
            if _CONDITION_FAILED in reasons:
                raise ProfileVersionConflictError from error
            raise

    def _log_appends(
        self,
        user_id: str,
        sort_key: Callable[[int], str],
        entries: tuple[AnswerEntry, ...] | tuple[ModuleEvent, ...],
        first: int,
    ) -> list[TransactWriteItemTypeDef]:
        """Appends to the log pages that entries `first` onwards land in. Each is
        conditioned on the page holding exactly the entries before them, so an entry can be
        neither written twice nor over another, whatever the state's version check
        already guarantees. Entries are JSON text; nothing ever edits one."""
        pages: dict[int, list[str]] = {}
        for offset, entry in enumerate(entries):
            pages.setdefault((first + offset) // LOG_PAGE, []).append(storage_json(entry))
        appends: list[TransactWriteItemTypeDef] = []
        for page, texts in pages.items():
            before = max(0, first - page * LOG_PAGE)
            condition = (
                "attribute_not_exists(entries)" if before == 0 else "size(entries) = :before"
            )
            values: dict[str, AttributeValueTypeDef] = {
                ":new": {"L": [{"S": t} for t in texts]},
                ":empty": {"L": []},
            }
            if before:
                values[":before"] = {"N": str(before)}
            appends.append(
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(_user(user_id), sort_key(page)),
                        "UpdateExpression": "SET entries = list_append("
                        "if_not_exists(entries, :empty), :new)",
                        "ConditionExpression": condition,
                        "ExpressionAttributeValues": values,
                    }
                }
            )
        return appends

    def _log(
        self, user_id: str, sort_key: Callable[[int], str], start: int, stop: int
    ) -> list[str]:
        """Entries start .. stop of a log, reading only the pages that hold them."""
        texts: list[str] = []
        if stop <= start:
            return texts
        first = start // LOG_PAGE
        for page in range(first, -(-stop // LOG_PAGE)):
            values = self._get(_user(user_id), sort_key(page)) or {}
            texts += values.get("entries", [])
        offset = start - first * LOG_PAGE
        return texts[offset : offset + stop - start]

    def get_answer_log(self, user_id: str, start: int, stop: int) -> tuple[AnswerEntry, ...]:
        return tuple(
            read_json(AnswerEntry, t) for t in self._log(user_id, answer_log_sort_key, start, stop)
        )

    def get_module_events(self, user_id: str, start: int, stop: int) -> tuple[ModuleEvent, ...]:
        return tuple(
            read_json(ModuleEvent, t)
            for t in self._log(user_id, module_events_sort_key, start, stop)
        )

    def get_closed_round(self, user_id: str, round_id: str) -> ClosedRecord | None:
        values = self._get(_user(user_id), round_sort_key(round_id))
        return read_json(ClosedRecord, values["record"]) if values else None

    # The shared pool

    def _index(self, use: ItemUse) -> PoolSnapshot:
        """The index item alone: the reservations and revision, items left empty."""
        meta = self._get(pool_pk(use), POOL_INDEX_SK) or {}
        return PoolSnapshot(
            reserved=read_json_list(Reservation, meta.get("pending", "[]")),
            revision=int(meta.get("rev", 0)),
            count=int(meta.get("count", 0)),
        )

    def get_pool(self, use: ItemUse) -> PoolSnapshot:
        index = self._index(use)
        items: list[PoolItem] = []
        unwritable = 0
        for page in range(-(-index.count // POOL_PAGE)):
            values = self._get(pool_pk(use), pool_page_sort_key(page)) or {}
            for document in values.get("items", []):
                item = read_document(PoolItem, document)
                if not json_only(document):
                    # A descriptor holding a value no stored document holds (a set a newer
                    # release put in a field this one does not know): no learner's round
                    # could be written holding it, so it is never served. It stays in the
                    # pool as read, held as unverified (standing.ItemState.UNVERIFIED: never
                    # served, never replaced), so its template stays claimed and no fill
                    # pays for a replacement the claim then refuses as a duplicate (Codex,
                    # round three). Read only: nothing writes this copy back.
                    item = item.model_copy(update={"checked": None})
                    unwritable += 1
                items.append(item)
        if unwritable:
            logger.error(
                POOL_ITEMS_UNWRITABLE, extra={"use": use.value, "pool_items_unwritable": unwritable}
            )
        # Read after the index: an item adopted in between is in the pages or still listed
        # here, and a reservation planned from this read fails on the revision it moved.
        indexed = {i.id for i in items}
        items += [p for p in self._parked(use) if p.id not in indexed]
        return PoolSnapshot(
            items=tuple(items), reserved=index.reserved, revision=index.revision, count=index.count
        )

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None:
        values = self._get(pool_pk(use), pool_item_sort_key(item_id))
        if values is None:
            return None
        return PoolEntry(
            scenario=read_document(Scenario, values["scenario"]),
            item=read_document(PoolItem, values["item"]),
        )

    def _index_update(
        self,
        use: ItemUse,
        index: PoolSnapshot,
        reserved: list[Reservation],
        *,
        count: int | None = None,
    ) -> TransactWriteItemTypeDef:
        """Set the index's reservations (and count) if its revision is still the one read.
        Every pool write advances the revision, so two writers never both succeed on one
        read: the loser re-reads and plans again."""
        revision = index.revision
        condition = "attribute_not_exists(#rev)" if revision == 0 else "#rev = :rev"
        expression = "SET #rev = :next, #pending = :pending"
        names = {"#rev": "rev", "#pending": "pending"}
        values: Item = {
            ":next": {"N": str(revision + 1)},
            ":pending": {"S": storage_json_list(reserved)},
        }
        if revision:
            values[":rev"] = {"N": str(revision)}
        if count is not None:
            expression += ", #count = :count"
            names["#count"] = "count"
            values[":count"] = {"N": str(count)}
        return {
            "Update": {
                "TableName": self._table,
                "Key": _key(pool_pk(use), POOL_INDEX_SK),
                "UpdateExpression": expression,
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        }

    def _write_index(self, update: TransactWriteItemTypeDef) -> bool:
        """One conditional index update; False when the revision moved on or the write met
        contention, ServiceBusyError when throttled past the SDK's retries."""
        try:
            self._client.update_item(**update["Update"])
        except ClientError as error:
            code = _error_code(error)
            if code in _THROTTLED:
                raise ServiceBusyError from error
            if code in {_CONDITION_FAILED_EXCEPTION, _TRANSACTION_CONFLICT}:
                return False
            raise
        return True

    def reserve_fill(
        self, use: ItemUse, reservation: Reservation, expected_revision: int, now: datetime
    ) -> bool:
        index = self._index(use)
        if index.revision != expected_revision:
            return False
        live = live_reservations(index.reserved, now)
        if any(r.template_id == reservation.template_id for r in live):
            return False
        return self._write_index(self._index_update(use, index, [*live, reservation]))

    def release_fill(self, use: ItemUse, token: str, now: datetime) -> None:
        for attempt in range(POOL_WRITE_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            index = self._index(use)
            if not any(r.token == token for r in index.reserved):
                return
            kept = [r for r in live_reservations(index.reserved, now) if r.token != token]
            if self._write_index(self._index_update(use, index, kept)):
                return
        # Left to lapse at its expiry; nothing is lost but a short wait for that template.

    def add_pool_item(
        self, use: ItemUse, scenario: Scenario, item: PoolItem, token: str | None = None
    ) -> PoolAddOutcome:
        """Put the scenario, claim its template for good (TEMPLATE#<id>, which only ever
        names one item), advance the index's count and revision from the values read and
        append the descriptor to the page that count selects, all in one transaction. A
        concurrent pool write fails the revision condition; it is re-read and retried with
        jittered backoff. When that persists the item is parked instead of lost."""
        if item.id != scenario.id or item.use is not use:
            raise ValueError("a pool descriptor describes its own scenario and pool")
        stored = _key(pool_pk(use), pool_item_sort_key(item.id)) | _serialize(
            {"scenario": _json(scenario), "item": storage_document(item)}
        )
        put: TransactWriteItemTypeDef = {
            "Put": {
                "TableName": self._table,
                "Item": stored,
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }
        outcome = self._publish(use, item, put, token)
        if outcome is not None:
            return outcome
        return self._park(use, put, item)

    def _publish(
        self,
        use: ItemUse,
        item: PoolItem,
        first: TransactWriteItemTypeDef,
        token: str | None,
    ) -> PoolAddOutcome | None:
        """The publishing transaction, retried on contention; None when contention
        outlasted the retries (nothing was written)."""
        template = _key(pool_pk(use), pool_template_sort_key(item.template_id, item.generation))
        for attempt in range(POOL_WRITE_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            index = self._index(use)
            count = index.count
            kept = [r for r in index.reserved if r.token != token]
            items: list[TransactWriteItemTypeDef] = [
                first,
                {
                    # An update, not a Put: a claim this item took while parked keeps any
                    # attribute a newer release added to it.
                    "Update": {
                        "TableName": self._table,
                        "Key": template,
                        "UpdateExpression": "SET #item = :item, #indexed = :indexed",
                        # Unclaimed, or claimed by this very item while it was parked.
                        "ConditionExpression": "attribute_not_exists(pk)"
                        " OR (#item = :item AND attribute_not_exists(#indexed))",
                        "ExpressionAttributeNames": {"#item": "itemId", "#indexed": "indexed"},
                        "ExpressionAttributeValues": {
                            ":item": {"S": item.id},
                            ":indexed": {"BOOL": True},
                        },
                    }
                },
                self._index_update(use, index, kept, count=count + 1),
                {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(pool_pk(use), pool_page_sort_key(count // POOL_PAGE)),
                        "UpdateExpression": "SET #items = list_append("
                        "if_not_exists(#items, :empty), :new)",
                        "ExpressionAttributeNames": {"#items": "items"},
                        "ExpressionAttributeValues": {
                            ":empty": {"L": []},
                            ":new": {"L": [_serializer.serialize(_dynamo(storage_document(item)))]},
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
                if reasons[1] == _CONDITION_FAILED:
                    return self._already_published(use, item)
                if reasons[0] == _CONDITION_FAILED:
                    raise  # the scenario id is already stored: a defect, never a retry
                if reasons[2] == _CONDITION_FAILED or _CONTENTION.intersection(reasons):
                    continue
                raise
            return PoolAddOutcome.ADDED
        return None

    def _already_published(self, use: ItemUse, item: PoolItem) -> PoolAddOutcome:
        """The template is taken: by this very item (a retry after a lost response), or by
        another one, which makes this item a duplicate that must never be served."""
        claim = (
            self._get(pool_pk(use), pool_template_sort_key(item.template_id, item.generation)) or {}
        )
        return PoolAddOutcome.ADDED if claim.get("itemId") == item.id else PoolAddOutcome.DUPLICATE

    def _parked(self, use: ItemUse) -> list[PoolItem]:
        return [item for _, item in self._parked_listed(use)]

    def _parked_listed(self, use: ItemUse) -> list[tuple[str, PoolItem]]:
        """Each parked descriptor with the exact text it is listed under, which removing
        it from the set must name (a descriptor parked before a field was added re-dumps
        differently)."""
        listed = (self._get(pool_pk(use), POOL_PARKED_SK) or {}).get("items", set())
        parsed = [(d, read_json(PoolItem, d)) for d in listed]
        return sorted(parsed, key=lambda pair: pair[1].id)

    def _park(self, use: ItemUse, put: TransactWriteItemTypeDef, item: PoolItem) -> PoolAddOutcome:
        """Store the scenario, claim its template and list its descriptor for adoption in
        one transaction that does not touch the contended index: all of it or nothing, so a
        paid item is never stored where no one finds it. From then on it is part of the
        pool as read (get_pool) and its claim keeps every other fill off its template.
        The request token makes the SDK's retry of a lost response a no-op. Contention or
        throttling that outlasts the retries is ServiceBusyError with nothing written."""
        claim = _key(
            pool_pk(use), pool_template_sort_key(item.template_id, item.generation)
        ) | _serialize({"itemId": item.id})
        items: list[TransactWriteItemTypeDef] = [
            put,
            {
                "Put": {
                    "TableName": self._table,
                    "Item": claim,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            },
            {
                "Update": {
                    "TableName": self._table,
                    "Key": _key(pool_pk(use), POOL_PARKED_SK),
                    "UpdateExpression": "ADD #items :item",
                    "ExpressionAttributeNames": {"#items": "items"},
                    "ExpressionAttributeValues": {":item": {"SS": [storage_json(item)]}},
                }
            },
        ]
        for attempt in range(POOL_WRITE_RETRIES):
            if attempt:
                self._sleep(full_jitter(attempt, QUOTA_CONFLICT_BACKOFF_SECONDS, self._jitter))
            try:
                self._client.transact_write_items(
                    TransactItems=items,
                    ClientRequestToken=str(uuid5(_PARK_TOKENS, f"{item.id}/{attempt}")),
                )
            except ClientError as error:
                code = _error_code(error)
                if code in _THROTTLED:
                    raise ServiceBusyError from error
                reasons = _cancellation_reasons(error)
                if reasons is None or len(reasons) != len(items):
                    raise
                if reasons[1] == _CONDITION_FAILED:
                    return self._already_published(use, item)
                if _CONTENTION.intersection(reasons):
                    continue
                raise
            return PoolAddOutcome.PARKED
        raise ServiceBusyError

    def adopt_parked(self, use: ItemUse) -> int:
        adopted = 0
        for listed, item in self._parked_listed(use):
            entry = self.get_pool_entry(use, item.id)
            outcome = PoolAddOutcome.DUPLICATE
            if entry is not None:
                # An update that sets the descriptor to itself and requires the item to
                # exist: no new IAM action (ConditionCheck would need one), and nothing of
                # the item changes, including what a newer release stored on it.
                exists: TransactWriteItemTypeDef = {
                    "Update": {
                        "TableName": self._table,
                        "Key": _key(pool_pk(use), pool_item_sort_key(item.id)),
                        "UpdateExpression": "SET #item = #item",
                        "ConditionExpression": "attribute_exists(pk)",
                        "ExpressionAttributeNames": {"#item": "item"},
                    }
                }
                found = self._publish(use, entry.item, exists, None)
                if found is None:
                    break  # still busy: the next run adopts it
                outcome = found
            self._client.update_item(
                TableName=self._table,
                Key=_key(pool_pk(use), POOL_PARKED_SK),
                UpdateExpression="DELETE #items :item",
                ExpressionAttributeNames={"#items": "items"},
                ExpressionAttributeValues={":item": {"SS": [listed]}},
            )
            adopted += outcome is PoolAddOutcome.ADDED
        return adopted

    def revalidate_pool(self, use: ItemUse) -> PoolRevalidation:
        """The owner's free, idempotent revalidation (seed_practice_pool.py --backfill):
        every descriptor not judged under the content rules in force, or with no premise
        recorded, has its stored scenario judged again
        (phishai.domain.progression.standing.revalidated: its company, CONTENT_RULES, the rule it
        broke, if any, and the premise it was written from), written to its own record and to its
        index page entry (conditioned on that entry still naming the item; pages are append
        only). Parked descriptors are judged in their record and then adopted, which indexes
        the record's descriptor. No model is called; rerunning writes nothing new."""
        judged_items: list[PoolItem] = []
        for page in range(-(-self._index(use).count // POOL_PAGE)):
            values = self._get(pool_pk(use), pool_page_sort_key(page)) or {}
            for position, raw in enumerate(values.get("items", [])):
                item = read_document(PoolItem, raw)
                if not needs_judgement(item):
                    continue
                judged = self._judge_record(use, item)
                self._client.update_item(
                    TableName=self._table,
                    Key=_key(pool_pk(use), pool_page_sort_key(page)),
                    ConditionExpression=f"#items[{position}].#id = :id",
                    **_judgement_update(
                        judged, f"#items[{position}].", {"#items": "items", "#id": "id"}
                    ),
                    ExpressionAttributeValues=_judgement_values(judged) | {":id": {"S": item.id}},
                )
                judged_items.append(judged)
        parked = [i for i in self._parked(use) if needs_judgement(i)]
        judged_items += [self._judge_record(use, item) for item in parked]
        adopted = self.adopt_parked(use) if parked else 0
        return PoolRevalidation.of(
            judged_items,
            adopted=adopted,
            still_parked=sum(needs_judgement(i) for i in self._parked(use)),
        )

    def _judge_record(self, use: ItemUse, item: PoolItem) -> PoolItem:
        """The descriptor judged against its stored scenario, written onto the record's own
        descriptor (when the record is there)."""
        entry = self.get_pool_entry(use, item.id)
        judged = revalidated(item, entry.scenario if entry else None)
        if entry is not None:
            self._client.update_item(
                TableName=self._table,
                Key=_key(pool_pk(use), pool_item_sort_key(item.id)),
                ConditionExpression="attribute_exists(pk)",
                **_judgement_update(judged, "#item.", {"#item": "item"}),
                ExpressionAttributeValues=_judgement_values(judged),
            )
        return judged

    # B2B single-item documents (no Query, no DeleteItem).

    def get_user_b2b(self, user_id: str) -> UserB2BRecord:
        values = self._get(_user(user_id), USER_B2B_SK)
        return read_json(UserB2BRecord, values["b2b"]) if values else UserB2BRecord()

    def get_org(self, org_id: str) -> OrganizationRecord | None:
        values = self._get(org_pk(org_id), ORG_META_SK)
        return read_json(OrganizationRecord, values["org"]) if values else None

    def create_org(
        self,
        org: OrganizationRecord,
        creator_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None:
        org_item = _key(org_pk(org.id), ORG_META_SK) | _serialize(
            {"version": org.version, "org": storage_json(org)}
        )
        items: list[TransactWriteItemTypeDef] = [
            {
                "Put": {
                    "TableName": self._table,
                    "Item": org_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            },
            self._versioned(
                _key(_user(org.owner_id), USER_B2B_SK),
                {"b2b": storage_json(creator_b2b)},
                creator_b2b.version,
                expected_user_version,
            ),
        ]
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise B2BConflictError from error
            raise

    def update_org(self, org: OrganizationRecord, expected_version: int) -> None:
        write = self._versioned(
            _key(org_pk(org.id), ORG_META_SK),
            {"org": storage_json(org)},
            org.version,
            expected_version,
        )
        try:
            self._client.update_item(**write["Update"])
        except ClientError as error:
            code = _error_code(error)
            if code in _THROTTLED:
                raise ServiceBusyError from error
            if code in {_CONDITION_FAILED_EXCEPTION, _TRANSACTION_CONFLICT}:
                raise B2BConflictError from error
            raise

    def get_org_invite(self, code_hash: str) -> OrgInviteRecord | None:
        values = self._get(invite_pk(code_hash), INVITE_META_SK)
        return read_json(OrgInviteRecord, values["invite"]) if values else None

    def put_org_invite(self, invite: OrgInviteRecord) -> None:
        item = _key(invite_pk(invite.code_hash), INVITE_META_SK) | _serialize(
            {
                "invite": storage_json(invite),
                "usedCount": invite.used_count,
                TTL_ATTRIBUTE: int(invite.expires_at.timestamp()),
            }
        )
        try:
            self._client.put_item(
                TableName=self._table,
                Item=item,
                ConditionExpression="attribute_not_exists(pk)",
            )
        except ClientError as error:
            code = _error_code(error)
            if code in _THROTTLED:
                raise ServiceBusyError from error
            if code == _CONDITION_FAILED_EXCEPTION:
                raise B2BConflictError from error
            raise

    def redeem_org_invite(
        self,
        *,
        code_hash: str,
        expected_used_count: int,
        org: OrganizationRecord,
        expected_org_version: int,
        user_id: str,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None:
        current_invite = self.get_org_invite(code_hash)
        if current_invite is None:
            raise B2BConflictError
        updated_invite = current_invite.model_copy(update={"used_count": expected_used_count + 1})
        items: list[TransactWriteItemTypeDef] = [
            {
                "Update": {
                    "TableName": self._table,
                    "Key": _key(invite_pk(code_hash), INVITE_META_SK),
                    "UpdateExpression": "SET #invite = :invite, #used = :nextUsed",
                    "ConditionExpression": (
                        "attribute_exists(pk) AND "
                        "(attribute_not_exists(#used) OR #used = :expectedUsed)"
                    ),
                    "ExpressionAttributeNames": {"#invite": "invite", "#used": "usedCount"},
                    "ExpressionAttributeValues": {
                        ":invite": {"S": storage_json(updated_invite)},
                        ":nextUsed": {"N": str(expected_used_count + 1)},
                        ":expectedUsed": {"N": str(expected_used_count)},
                    },
                }
            },
            self._versioned(
                _key(org_pk(org.id), ORG_META_SK),
                {"org": storage_json(org)},
                org.version,
                expected_org_version,
            ),
            self._versioned(
                _key(_user(user_id), USER_B2B_SK),
                {"b2b": storage_json(user_b2b)},
                user_b2b.version,
                expected_user_version,
            ),
        ]
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise B2BConflictError from error
            raise

    def remove_org_member(
        self,
        *,
        org: OrganizationRecord,
        expected_org_version: int,
        user_id: str,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None:
        items: list[TransactWriteItemTypeDef] = [
            self._versioned(
                _key(org_pk(org.id), ORG_META_SK),
                {"org": storage_json(org)},
                org.version,
                expected_org_version,
            ),
            self._versioned(
                _key(_user(user_id), USER_B2B_SK),
                {"b2b": storage_json(user_b2b)},
                user_b2b.version,
                expected_user_version,
            ),
        ]
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise B2BConflictError from error
            raise

    def get_certificate(self, certificate_id: str) -> CertificateRecord | None:
        values = self._get(cert_pk(certificate_id), CERT_META_SK)
        return read_json(CertificateRecord, values["cert"]) if values else None

    def issue_certificate(
        self,
        cert: CertificateRecord,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None:
        cert_item = _key(cert_pk(cert.id), CERT_META_SK) | _serialize({"cert": storage_json(cert)})
        items: list[TransactWriteItemTypeDef] = [
            {
                "Put": {
                    "TableName": self._table,
                    "Item": cert_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            },
            self._versioned(
                _key(_user(cert.user_id), USER_B2B_SK),
                {"b2b": storage_json(user_b2b)},
                user_b2b.version,
                expected_user_version,
            ),
        ]
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise B2BConflictError from error
            raise

    def record_billing_event(
        self,
        event: BillingEventRecord,
        org: OrganizationRecord | None = None,
        expected_org_version: int | None = None,
    ) -> bool:
        expires_at = int((event.received_at + BILLING_EVENT_RETENTION).timestamp())
        event_item = _key(billing_event_pk(event.id), BILLING_EVENT_META_SK) | _serialize(
            {"event": storage_json(event), TTL_ATTRIBUTE: expires_at}
        )
        items: list[TransactWriteItemTypeDef] = [
            {
                "Put": {
                    "TableName": self._table,
                    "Item": event_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            }
        ]
        if org is not None and expected_org_version is not None:
            items.append(
                self._versioned(
                    _key(org_pk(org.id), ORG_META_SK),
                    {"org": storage_json(org)},
                    org.version,
                    expected_org_version,
                )
            )
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if reasons is None:
                raise
            if reasons[:1] == [_CONDITION_FAILED]:
                return False
            if _CONDITION_FAILED in reasons or _CONTENTION.intersection(reasons):
                raise B2BConflictError from error
            raise
        return True


def _judgement_update(judged: PoolItem, path: str, names: dict[str, str]) -> dict[str, Any]:
    """The update expression that records a judgement at `path` (a descriptor in a page's
    list, or a record's own): its company, the rules, the premise it was written from, and
    the rule broken, removed when it passed (a rerun under newer rules may pass what older
    ones refused)."""
    sets = [f"{path}#checked = :checked", f"{path}#premise = :premise"]
    if judged.organization is not None:
        sets.append(f"{path}#org = :org")
    expression = "SET " + ", ".join(sets)
    if judged.rejected is not None:
        expression += f", {path}#rejected = :rejected"
    else:
        expression += f" REMOVE {path}#rejected"
    return {
        "UpdateExpression": expression,
        "ExpressionAttributeNames": names
        | {"#checked": "checked", "#rejected": "rejected", "#premise": "premise"}
        | ({"#org": "organization"} if judged.organization is not None else {}),
    }


# B2B single-item documents (no Query, no DeleteItem).
ORG_PREFIX = "ORG#"
ORG_META_SK = "META"
USER_B2B_SK = "B2B"
INVITE_PREFIX = "INVITE#"
INVITE_META_SK = "META"
CERT_PREFIX = "CERT#"
CERT_META_SK = "META"
BILLING_EVENT_PREFIX = "BILLING_EVENT#"
BILLING_EVENT_META_SK = "META"


def org_pk(org_id: str) -> str:
    return f"{ORG_PREFIX}{org_id}"


def invite_pk(code_hash: str) -> str:
    return f"{INVITE_PREFIX}{code_hash}"


def cert_pk(certificate_id: str) -> str:
    return f"{CERT_PREFIX}{certificate_id}"


def billing_event_pk(event_id: str) -> str:
    return f"{BILLING_EVENT_PREFIX}{event_id}"


def _judgement_values(judged: PoolItem) -> Item:
    if judged.premise is None:
        raise ValueError("a judged descriptor records its premise")
    values: Item = {":checked": {"S": CONTENT_RULES}, ":premise": {"S": judged.premise}}
    if judged.organization is not None:
        values[":org"] = {"S": judged.organization}
    if judged.rejected is not None:
        values[":rejected"] = {"S": judged.rejected}
    return values
