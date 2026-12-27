"""The learner reset script: refuses outside dev without confirmation, another account, or a
partition that is not a learner's; lists without --confirm-delete; deletes the learner's
progression items and nothing else, not their profile, attempts, scenarios or daily quota
counters (moto, no AWS); and every sort key the adapter builds is classified, so a new
progression item cannot be added without the reset knowing it."""

import importlib.util
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters import dynamodb as adapter
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import learner as ln
from phishai.domain.progression.records import AnswerEntry, AnswerPhase
from phishai.domain.quota import QuotaKind
from phishai.ports import LearnerWrite
from tests.conftest import TABLE

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "reset_learner.py"
LEARNER = "11111111-2222-4333-8444-555555555555"
OTHER = "99999999-2222-4333-8444-555555555555"
ACCOUNT = "123456789012"
NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("reset_learner", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Sts:
    def __init__(self, account: str) -> None:
        self.account = account

    def get_caller_identity(self) -> Mapping[str, Any]:
        return {"Account": self.account}


def _learner_with_logs(repo: DynamoRepository, user: str) -> None:
    entry = AnswerEntry(
        item_id="item-000001",
        template_id="tpl-1",
        module=ScenarioType.EMAIL,
        kind=Verdict.PHISHING,
        tier=1,
        phase=AnswerPhase.REVIEW,
        verdict=Verdict.PHISHING,
        correct=True,
        new=False,
        counted=False,
        at=NOW,
        rules_version=1,
    )
    repo.save_learner(
        user,
        LearnerWrite(
            state=ln.LearnerState(version=1, answer_log_count=1),
            expected_version=0,
            answers=(entry,),
        ),
    )


def test_it_refuses_before_reading_anything_it_should_not() -> None:
    script = _script()
    sts = _Sts(ACCOUNT)
    with pytest.raises(script.RefusedError, match="not dev"):
        script.check("prod", ACCOUNT, LEARNER, confirm_not_dev=False, sts=sts)
    with pytest.raises(script.RefusedError, match="account"):
        script.check("dev", "12345", LEARNER, confirm_not_dev=False, sts=sts)
    with pytest.raises(script.RefusedError, match="sub"):
        script.check("dev", ACCOUNT, "POOL", confirm_not_dev=False, sts=sts)
    with pytest.raises(script.RefusedError, match="another account"):
        script.check("dev", ACCOUNT, LEARNER, confirm_not_dev=False, sts=_Sts("210987654321"))
    assert script.check("dev", ACCOUNT, LEARNER, confirm_not_dev=False, sts=sts) == "phishai-dev"
    confirmed = script.check("prod", ACCOUNT, LEARNER, confirm_not_dev=True, sts=sts)
    assert confirmed == "phishai-prod"


def _other_items(dynamodb: DynamoDBClient, user: str) -> list[str]:
    """Items of the learner that are not progression, as the adapter keys them."""
    keys = [
        "PROFILE",
        "ATTEMPT#scn-1",
        "SCENARIO#scn-1",
        adapter.quota_sort_key(QuotaKind.MODEL, "2026-11-25"),
        adapter.quota_sort_key(QuotaKind.AUDIO, "2026-11-25"),
    ]
    for key in keys:
        dynamodb.put_item(
            TableName=TABLE, Item={"pk": {"S": f"USER#{user}"}, "sk": {"S": key}, "n": {"N": "1"}}
        )
    return keys


def _progression_pages(dynamodb: DynamoDBClient, user: str) -> list[str]:
    """The other progression items save_learner writes: a served page, a closed round and a
    module event page."""
    keys = [
        adapter.served_sort_key(0),
        adapter.round_sort_key("round-0001"),
        adapter.module_events_sort_key(0),
    ]
    for key in keys:
        dynamodb.put_item(TableName=TABLE, Item={"pk": {"S": f"USER#{user}"}, "sk": {"S": key}})
    return keys


def test_it_lists_then_deletes_the_learner_s_progression_and_nothing_else(
    dynamodb: DynamoDBClient,
) -> None:
    """Review S3: a reset in the middle of the day used to delete every USER#<sub> item,
    the daily quota counters among them, which handed back that day's paid allowance, and
    the learner's profile, analyzer and demo attempts and generated scenarios."""
    script = _script()
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    _learner_with_logs(repo, LEARNER)
    pages = _progression_pages(dynamodb, LEARNER)
    kept = _other_items(dynamodb, LEARNER)
    _learner_with_logs(repo, OTHER)
    listed = script.reset(dynamodb, TABLE, LEARNER, delete=False)
    assert sorted(listed) == sorted(["ANSWERS#0", "PROGRESSION", *pages])
    assert repo.get_learner(LEARNER).answer_log_count == 1  # listing deletes nothing
    assert sorted(script.reset(dynamodb, TABLE, LEARNER, delete=True)) == sorted(listed)
    assert script.reset(dynamodb, TABLE, LEARNER, delete=False) == []
    left = dynamodb.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": f"USER#{LEARNER}"}},
    )["Items"]
    assert sorted(i["sk"]["S"] for i in left) == sorted(kept)
    assert repo.get_learner(OTHER).answer_log_count == 1
    # A reset learner starts again cleanly: the first append is not out of step.
    _learner_with_logs(repo, LEARNER)


# Every sort key the adapter builds, with a sample, sorted into progression (what a reset
# deletes) and the rest. A key builder added to the adapter fails the test below until it is
# placed here, and one placed under progression must match is_progression_sort_key.
_PROGRESSION_KEYS = {
    "PROGRESSION_SK": adapter.PROGRESSION_SK,
    "served_sort_key": adapter.served_sort_key(0),
    "round_sort_key": adapter.round_sort_key("round-0001"),
    "answer_log_sort_key": adapter.answer_log_sort_key(0),
    "module_events_sort_key": adapter.module_events_sort_key(0),
}
_OTHER_KEYS = {
    "quota_sort_key": adapter.quota_sort_key(QuotaKind.POOL, "2026-11-25"),
    "audio_claim_sort_key": adapter.audio_claim_sort_key("scn-1"),
    "POOL_INDEX_SK": adapter.POOL_INDEX_SK,
    "POOL_PARKED_SK": adapter.POOL_PARKED_SK,
    "pool_page_sort_key": adapter.pool_page_sort_key(0),
    "pool_item_sort_key": adapter.pool_item_sort_key("scn-1"),
    "pool_template_sort_key": adapter.pool_template_sort_key("tpl-1"),
    # The waitlist's items, under the WAITLIST partition: never a learner's.
    "WAITLIST_COUNT_SK": adapter.WAITLIST_COUNT_SK,
    "WAITLIST_DISCARDED_SK": adapter.WAITLIST_DISCARDED_SK,
    "waitlist_entry_sort_key": adapter.waitlist_entry_sort_key("ada@example.com"),
    # B2B records (orgs, user B2B index, invites, certificates, billing events): never progression.
    "ORG_META_SK": adapter.ORG_META_SK,
    "USER_B2B_SK": adapter.USER_B2B_SK,
    "INVITE_META_SK": adapter.INVITE_META_SK,
    "CERT_META_SK": adapter.CERT_META_SK,
    "BILLING_EVENT_META_SK": adapter.BILLING_EVENT_META_SK,
}


def test_every_sort_key_the_adapter_builds_is_classified_for_the_reset() -> None:
    built = {
        name
        for name, value in vars(adapter).items()
        if (name.endswith("_sort_key") and callable(value) and name != "is_progression_sort_key")
        or (name.endswith("_SK") and isinstance(value, str))
    }
    unclassified = built - _PROGRESSION_KEYS.keys() - _OTHER_KEYS.keys()
    assert not unclassified, f"say whether these are progression state: {sorted(unclassified)}"
    assert built == _PROGRESSION_KEYS.keys() | _OTHER_KEYS.keys()
    assert all(adapter.is_progression_sort_key(k) for k in _PROGRESSION_KEYS.values())
    assert not any(adapter.is_progression_sort_key(k) for k in _OTHER_KEYS.values())
    # The learner's other items, keyed inline by the adapter.
    for key in ("PROFILE", "ATTEMPT#scn-1", "SCENARIO#scn-1"):
        assert not adapter.is_progression_sort_key(key)
