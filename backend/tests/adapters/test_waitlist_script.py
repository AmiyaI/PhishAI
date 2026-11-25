"""The owner's waitlist script (scripts/waitlist.py) against moto: target checks, export,
delete, recount and purge, over entries the function itself wrote."""

import argparse
import csv
import importlib.util
import io
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import WAITLIST_COUNT_SK, WAITLIST_PK, DynamoRepository
from phishai.domain.waitlist import RETENTION, InvalidEmailError, WaitlistEntry
from tests.conftest import TABLE

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "waitlist.py"
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
ACCOUNT = "111122223333"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("waitlist_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def listed(dynamodb: DynamoDBClient) -> DynamoDBClient:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    for email, source in (("b@example.com", "ads"), ("a@example.com", None)):
        entry = WaitlistEntry(
            email=email, joined_at=NOW, consent_version="2026-11-25", source=source
        )
        repo.add_waitlist_entry(entry, 100, NOW)
    expired_at = NOW - RETENTION - timedelta(days=2)
    old = WaitlistEntry(email="old@example.com", joined_at=expired_at, consent_version="2026-11-25")
    repo.add_waitlist_entry(old, 100, expired_at)
    return dynamodb


class _Sts:
    def __init__(self, account: str) -> None:
        self.account = account

    def get_caller_identity(self) -> dict[str, str]:
        return {"Account": self.account}


def _target(script: ModuleType) -> Any:
    return script.Target(environment="dev", region="us-east-1", table=TABLE)


def _count(client: DynamoDBClient) -> int:
    item = client.get_item(
        TableName=TABLE, Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": WAITLIST_COUNT_SK}}
    )["Item"]
    return int(item["count"]["N"])


def test_the_target_must_match_the_credentials(script: ModuleType) -> None:
    target = script.resolve_target(
        "dev", ACCOUNT, confirm_production=False, sts=_Sts(ACCOUNT), region="us-east-1"
    )
    assert target.table == "phishai-dev"
    with pytest.raises(script.TargetMismatchError, match="another account"):
        script.resolve_target(
            "dev", ACCOUNT, confirm_production=False, sts=_Sts("999988887777"), region="us-east-1"
        )
    with pytest.raises(script.TargetMismatchError, match="confirm-production"):
        script.resolve_target(
            "prod", ACCOUNT, confirm_production=False, sts=_Sts(ACCOUNT), region="us-east-1"
        )
    with pytest.raises(script.TargetMismatchError, match="12 digit"):
        script.resolve_target(
            "dev", "abc", confirm_production=False, sts=_Sts(ACCOUNT), region="us-east-1"
        )


def test_export_lists_the_entries_kept_now(
    script: ModuleType, listed: DynamoDBClient, capsys: pytest.CaptureFixture[str]
) -> None:
    args = argparse.Namespace(command="export", out="-")
    assert script.run(args, listed, _target(script), NOW, io.StringIO()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows == [
        ["email", "joinedAt", "consentVersion", "source"],
        ["a@example.com", "2026-11-25T12:00:00Z", "2026-11-25", ""],
        ["b@example.com", "2026-11-25T12:00:00Z", "2026-11-25", "ads"],
    ]


def test_export_to_a_file_is_private_and_never_overwrites(
    script: ModuleType, listed: DynamoDBClient, tmp_path: Path
) -> None:
    out = tmp_path / "waitlist.csv"
    args = argparse.Namespace(command="export", out=str(out))
    assert script.run(args, listed, _target(script), NOW, io.StringIO()) == 0
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "b@example.com" in out.read_text()
    with pytest.raises(FileExistsError):
        script.run(args, listed, _target(script), NOW, io.StringIO())


def test_count_prints_numbers_only(
    script: ModuleType, listed: DynamoDBClient, capsys: pytest.CaptureFixture[str]
) -> None:
    script.run(argparse.Namespace(command="count"), listed, _target(script), NOW, io.StringIO())
    out = capsys.readouterr().out
    assert out == "dev: 2 entries kept, capping count 3.\n"


def test_delete_reads_the_address_from_standard_input(
    script: ModuleType, listed: DynamoDBClient, capsys: pytest.CaptureFixture[str]
) -> None:
    args = argparse.Namespace(command="delete")
    assert script.run(args, listed, _target(script), NOW, io.StringIO(" B@Example.com\n")) == 0
    assert capsys.readouterr().out == "Deleted.\n"
    assert [e.email for e in script.entries(listed, TABLE, NOW)] == ["a@example.com"]
    assert _count(listed) == 2
    assert script.run(args, listed, _target(script), NOW, io.StringIO("b@example.com")) == 0
    assert capsys.readouterr().out == "That address is not on the list.\n"
    assert _count(listed) == 2
    assert script.run(args, listed, _target(script), NOW, io.StringIO("not an address")) == 2
    with pytest.raises(InvalidEmailError):
        script.delete(listed, TABLE, "nope")


def test_delete_works_when_the_count_is_already_zero(
    script: ModuleType, listed: DynamoDBClient
) -> None:
    script.set_count(listed, TABLE, 0)
    assert script.delete(listed, TABLE, "a@example.com") is True
    assert [e.email for e in script.entries(listed, TABLE, NOW)] == ["b@example.com"]


def test_recount_and_purge_need_their_confirmation(
    script: ModuleType, listed: DynamoDBClient, capsys: pytest.CaptureFixture[str]
) -> None:
    target = _target(script)
    assert (
        script.run(
            argparse.Namespace(command="recount", confirm=False), listed, target, NOW, io.StringIO()
        )
        == 2
    )
    assert _count(listed) == 3
    assert (
        script.run(
            argparse.Namespace(command="recount", confirm=True), listed, target, NOW, io.StringIO()
        )
        == 0
    )
    assert _count(listed) == 2
    purge = argparse.Namespace(command="purge", confirm_delete_all=False)
    assert script.run(purge, listed, target, NOW, io.StringIO()) == 2
    purge = argparse.Namespace(command="purge", confirm_delete_all=True)
    capsys.readouterr()
    assert script.run(purge, listed, target, NOW, io.StringIO()) == 0
    assert capsys.readouterr().out == "Deleted 2 entries; the count is 0.\n"
    remaining = listed.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": WAITLIST_PK}},
    )["Items"]
    assert [i["sk"]["S"] for i in remaining] == [WAITLIST_COUNT_SK]
    assert _count(listed) == 0


def test_main_refuses_a_mismatched_target_before_reading(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script.boto3, "client", lambda service, **_: _Sts("999988887777"))
    assert script.main(["--environment", "dev", "--account", ACCOUNT, "count"]) == 2
    assert "Refusing" in capsys.readouterr().err
