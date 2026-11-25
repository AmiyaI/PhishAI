"""The learner reset script: refuses outside dev without confirmation, another account, or a
partition that is not a learner's; lists without --confirm-delete; deletes every item of
that learner and nothing else (moto, no AWS)."""

import importlib.util
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import learner as ln
from phishai.domain.progression.records import AnswerEntry, AnswerPhase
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


def test_it_lists_then_deletes_every_item_of_the_learner_and_nothing_else(
    dynamodb: DynamoDBClient,
) -> None:
    script = _script()
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    _learner_with_logs(repo, LEARNER)
    _learner_with_logs(repo, OTHER)
    listed = script.reset(dynamodb, TABLE, LEARNER, delete=False)
    assert sorted(listed) == ["ANSWERS#0", "PROGRESSION"]
    assert repo.get_learner(LEARNER).answer_log_count == 1  # listing deletes nothing
    assert sorted(script.reset(dynamodb, TABLE, LEARNER, delete=True)) == sorted(listed)
    assert script.reset(dynamodb, TABLE, LEARNER, delete=False) == []
    assert repo.get_learner(OTHER).answer_log_count == 1
    # A reset learner starts again cleanly: the first append is not out of step.
    _learner_with_logs(repo, LEARNER)
