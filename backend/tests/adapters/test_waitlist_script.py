"""The owner's waitlist script (scripts/waitlist.py) against moto: target checks, count,
export, delete and purge, over entries the function itself wrote, and their races with
joins that land while they run."""

import argparse
import csv
import importlib.util
import io
import stat
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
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
        repo.admit_waitlist_join(entry, 100, store=True)
    expired_at = NOW - RETENTION - timedelta(days=2)
    old = WaitlistEntry(email="old@example.com", joined_at=expired_at, consent_version="2026-11-25")
    repo.admit_waitlist_join(old, 100, store=True)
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
    revisions = {e: _revision(listed, e) for e in ("a@example.com", "b@example.com")}
    assert rows == [
        ["email", "joinedOn", "consentVersion", "source", "revision"],
        ["a@example.com", "2026-11-25", "2026-11-25", "", revisions["a@example.com"]],
        ["b@example.com", "2026-11-25", "2026-11-25", "ads", revisions["b@example.com"]],
    ]


def _revision(client: DynamoDBClient, email: str) -> str:
    item = client.get_item(
        TableName=TABLE, Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": f"ENTRY#{email}"}}
    )["Item"]
    revision: str = item["revision"]["S"]
    return revision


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
    assert out == "dev: 2 entries kept, 3 stored, capping count 3.\n"


def test_delete_reads_the_address_from_standard_input_and_never_lowers_the_count(
    script: ModuleType, listed: DynamoDBClient, capsys: pytest.CaptureFixture[str]
) -> None:
    args = argparse.Namespace(command="delete")
    assert script.run(args, listed, _target(script), NOW, io.StringIO(" B@Example.com\n")) == 0
    printed = capsys.readouterr()
    assert printed.out == "Deleted.\n"
    # The request is handled now, so the runbook's deadline for deleting it starts now.
    assert printed.err == (
        "Now delete the removal request, and any reply to it, from the mailbox and its"
        " trash by 2026-12-02 (within 7 days of handling it; infra/README.md, Waitlist).\n"
    )
    assert [e.email for e in script.entries(listed, TABLE, NOW)] == ["a@example.com"]
    # Lowering it would make later answers depend on whether the address was listed.
    assert _count(listed) == 3
    assert script.run(args, listed, _target(script), NOW, io.StringIO("b@example.com")) == 0
    assert capsys.readouterr().out == "That address is not on the list.\n"
    assert _count(listed) == 3
    assert script.run(args, listed, _target(script), NOW, io.StringIO("not an address")) == 2
    with pytest.raises(InvalidEmailError):
        script.delete(listed, TABLE, "nope")


def _stored(client: DynamoDBClient) -> list[str]:
    items = client.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk AND begins_with(sk, :entry)",
        ExpressionAttributeValues={":pk": {"S": WAITLIST_PK}, ":entry": {"S": "ENTRY#"}},
    )["Items"]
    return sorted(i["sk"]["S"].removeprefix("ENTRY#") for i in items)


def _join(email: str, at: datetime = NOW) -> WaitlistEntry:
    return WaitlistEntry(email=email, joined_at=at, consent_version="2026-11-25")


class _Interleaving:
    """A DynamoDB client that runs `before` ahead of every call the script makes, so the
    function's joins land between any two of the script's reads and writes: the races a
    strongly consistent read cannot prevent."""

    def __init__(self, client: DynamoDBClient, before: Callable[[str], None]) -> None:
        self._client = client
        self._before = before

    def __getattr__(self, name: str) -> Any:
        method = getattr(self._client, name)

        def call(**params: Any) -> Any:
            self._before(name)
            return method(**params)

        return call


def _export_rows(script: ModuleType, client: DynamoDBClient) -> list[Any]:
    out = io.StringIO()
    script.export_csv(list(script.entries(client, TABLE, NOW)), out)
    out.seek(0)
    rows: list[Any] = script.read_export(out)
    return rows


def test_purge_deletes_exactly_the_exported_entries_and_no_later_join(
    script: ModuleType, listed: DynamoDBClient
) -> None:
    """The first purge deleted everyone, including a visitor who joined after the export
    and was never emailed, and then set the count to 0 under a surviving entry."""
    exported = _export_rows(script, listed)
    assert [row.email for row in exported] == ["a@example.com", "b@example.com"]
    repo = DynamoRepository(listed, TABLE, sleep=lambda _: None)
    repo.admit_waitlist_join(_join("after@example.com"), 100, store=True)
    # b joins again after the export: a new consent, kept.
    later = NOW + timedelta(minutes=5)
    repo.admit_waitlist_join(_join("b@example.com", later), 100, store=True)
    result = script.purge(listed, TABLE, exported)
    assert (result.deleted, result.rewritten_or_gone) == (1, 1)
    assert _stored(listed) == ["after@example.com", "b@example.com", "old@example.com"]
    assert len(_stored(listed)) <= _count(listed)


def test_purge_keeps_a_rejoin_in_the_same_second_as_the_exported_join(
    script: ModuleType, dynamodb: DynamoDBClient
) -> None:
    """Codex's reproduction: join at .1 s, export, join again at .9 s, purge. Purge took an
    unchanged joinedAt (whole seconds) as proof the entry was the exported one and deleted
    the second join. Every admitted join now gets a new revision, and purge needs it."""
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    first = datetime(2026, 11, 25, 22, 0, 0, 100000, tzinfo=UTC)
    repo.admit_waitlist_join(_join("same@example.com", first), 100, store=True)
    exported = _export_rows(script, dynamodb)
    repo.admit_waitlist_join(
        _join("same@example.com", first.replace(microsecond=900000)), 100, store=True
    )
    result = script.purge(dynamodb, TABLE, exported)
    assert (result.deleted, result.rewritten_or_gone) == (0, 1)
    assert _stored(dynamodb) == ["same@example.com"]


def test_purge_needs_its_confirmation_and_a_real_export(
    script: ModuleType, listed: DynamoDBClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "export.csv"
    target = _target(script)
    assert (
        script.run(
            argparse.Namespace(command="export", out=str(out)), listed, target, NOW, io.StringIO()
        )
        == 0
    )
    refused = argparse.Namespace(command="purge", export=str(out), confirm_delete_exported=False)
    assert script.run(refused, listed, target, NOW, io.StringIO()) == 2
    assert len(_stored(listed)) == 3
    bogus = tmp_path / "other.csv"
    bogus.write_text("name,phone\nx,y\n")
    wrong = argparse.Namespace(command="purge", export=str(bogus), confirm_delete_exported=True)
    assert script.run(wrong, listed, target, NOW, io.StringIO()) == 2
    capsys.readouterr()
    purge = argparse.Namespace(command="purge", export=str(out), confirm_delete_exported=True)
    assert script.run(purge, listed, target, NOW, io.StringIO()) == 0
    printed = capsys.readouterr()
    assert printed.out == (
        "Deleted 2 of the export's 2 entries; 0 were joined again since or already gone"
        " and were kept.\n"
    )
    assert printed.err == (
        "Now delete the export file, and the sent launch messages from the mailbox and its"
        " trash, within 7 days of sending: by 2026-12-02 if you sent it today"
        " (infra/README.md, Waitlist).\n"
    )
    assert _stored(listed) == ["old@example.com"]
    assert _count(listed) == 3


def test_the_script_has_no_command_that_resets_closes_or_writes_the_count(
    script: ModuleType,
) -> None:
    """Review round three: the destructive reset (and the close and reopen it needed)
    raced the function's joins. They are gone, so the capping count only ever rises."""
    assert set(script.COMMANDS) == {"count", "export", "delete", "purge"}
    for removed in ("reset", "close", "reopen"):
        with pytest.raises(SystemExit):
            script.parser(["dev"]).parse_args(
                ["--environment", "dev", "--account", ACCOUNT, removed]
            )


def _command(script: ModuleType, name: str, export: Path) -> tuple[argparse.Namespace, io.StringIO]:
    """Each command as the owner runs it. delete removes b@example.com, never the address
    the tests join alongside; purge purges an export taken before the race."""
    if name == "export":
        return argparse.Namespace(command="export", out="-"), io.StringIO()
    if name == "delete":
        return argparse.Namespace(command="delete"), io.StringIO("b@example.com\n")
    if name == "purge":
        purge = argparse.Namespace(
            command="purge", export=str(export), confirm_delete_exported=True
        )
        return purge, io.StringIO()
    return argparse.Namespace(command=name), io.StringIO()


def _export_file(script: ModuleType, client: DynamoDBClient, path: Path) -> Path:
    with path.open("w", newline="", encoding="utf-8") as out:
        script.export_csv(list(script.entries(client, TABLE, NOW)), out)
    return path


def _writes_of(client: DynamoDBClient, calls: list[tuple[str, dict[str, Any]]]) -> Any:
    class _Recording:
        def __getattr__(self, name: str) -> Any:
            method = getattr(client, name)

            def call(**params: Any) -> Any:
                calls.append((name, params))
                return method(**params)

            return call

    return _Recording()


COMMANDS = ["count", "export", "delete", "purge"]


@pytest.mark.parametrize("command", COMMANDS)
def test_codex_round_three_an_accepted_rejoin_survives_any_command_running_alongside(
    script: ModuleType,
    listed: DynamoDBClient,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    """Codex's first reproduction: close, reset read address A, reopen, A joined again and
    was accepted, then reset deleted A anyway, so an accepted join was lost. Here A joins
    again, accepted, before every single call each command makes; whatever the command,
    A's last accepted join is still stored afterwards."""
    export = _export_file(script, listed, tmp_path / "export.csv")  # A at its old revision
    repo = DynamoRepository(listed, TABLE, sleep=lambda _: None)

    def rejoin(_: str) -> None:
        assert repo.admit_waitlist_join(_join("a@example.com"), 100, store=True).admitted

    args, stdin = _command(script, command, export)
    assert script.run(args, _Interleaving(listed, rejoin), _target(script), NOW, stdin) == 0
    capsys.readouterr()
    last = _revision(listed, "a@example.com")
    rejoin("check")  # one more accepted join, and the stored revision follows it
    assert _revision(listed, "a@example.com") != last
    assert "a@example.com" in _stored(listed)


@pytest.mark.parametrize("command", COMMANDS)
def test_codex_round_three_no_command_running_alongside_joins_fits_more_entries_than_the_cap(
    script: ModuleType,
    dynamodb: DynamoDBClient,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    """Codex's second reproduction: with a cap of 2 and A stored, close, reset read A,
    reopen, B joined, close again, reset deleted A and wrote a count of 0 under B, so C
    and D then fitted three entries under a cap of 2. Here B joins in the middle of each
    command, then C and D try: the count still holds every admitted join, so both are
    refused and never more than 2 entries are stored."""
    cap = 2
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    assert repo.admit_waitlist_join(_join("a@example.com"), cap, store=True).admitted
    export = _export_file(script, dynamodb, tmp_path / "export.csv")
    pending = ["b@example.com"]

    def join_once(_: str) -> None:
        if pending:
            assert repo.admit_waitlist_join(_join(pending.pop()), cap, store=True).admitted

    args, stdin = _command(script, command, export)
    assert script.run(args, _Interleaving(dynamodb, join_once), _target(script), NOW, stdin) == 0
    capsys.readouterr()
    assert not pending
    for late in ("c@example.com", "d@example.com"):
        refused = repo.admit_waitlist_join(_join(late), cap, store=True)
        assert (refused.admitted, refused.count) == (False, cap)
    assert len(_stored(dynamodb)) <= _count(dynamodb) == cap
    assert "c@example.com" not in _stored(dynamodb)
    assert "d@example.com" not in _stored(dynamodb)


@pytest.mark.parametrize("command", COMMANDS)
def test_no_command_writes_the_capping_count(
    script: ModuleType,
    listed: DynamoDBClient,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    """The only writes the script makes are deletes of entries (delete, purge); the count
    item is only ever read."""
    export = _export_file(script, listed, tmp_path / "export.csv")
    calls: list[tuple[str, dict[str, Any]]] = []
    args, stdin = _command(script, command, export)
    assert script.run(args, _writes_of(listed, calls), _target(script), NOW, stdin) == 0
    capsys.readouterr()
    for name, params in calls:
        assert name in {"query", "get_item", "delete_item"}, name
        if name == "delete_item":
            assert params["Key"]["sk"]["S"].startswith("ENTRY#")
    assert _count(listed) == 3


def test_seeded_races_between_every_command_and_joins_lose_no_accepted_join(
    script: ModuleType, dynamodb: DynamoDBClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Randomized interleavings: joins (new, repeated, caught) land before random calls of
    every command. Afterwards each address's last accepted join is still stored at its
    revision (except the address a delete was asked to remove), and the entries stored
    never exceed the count, nor the count the cap."""
    cap = 6
    rng = Random(20261126)
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    pool = [f"p{n}@example.com" for n in range(5)] + ["b@example.com"]
    for round_ in range(40):
        export = _export_file(script, dynamodb, tmp_path / f"export-{round_}.csv")
        command = rng.choice(COMMANDS)
        accepted: dict[str, str] = {}  # each address's last accepted join, by revision

        def maybe_join(_: str, accepted: dict[str, str] = accepted) -> None:
            if rng.random() < 0.5:
                email, store = rng.choice(pool), rng.random() < 0.8
                if repo.admit_waitlist_join(_join(email), cap, store=store).admitted and store:
                    accepted[email] = _revision(dynamodb, email)

        args, stdin = _command(script, command, export)
        racing = _Interleaving(dynamodb, maybe_join)
        assert script.run(args, racing, _target(script), NOW, stdin) == 0
        capsys.readouterr()
        stored = _revisions(dynamodb)
        for email, revision in accepted.items():
            if command == "delete" and email == "b@example.com":
                continue
            assert stored.get(email) == revision, (command, email)
        assert len(stored) <= _count_or_zero(dynamodb) <= cap, command


@pytest.mark.parametrize(
    "address",
    [
        "=1+1@example.com",
        "+cmd@example.com",
        "-2+3@example.com",
        "'quoted@example.com",
        "''twice@example.com",
        "plain@example.com",
    ],
)
def test_export_neutralises_formulas_and_purge_reads_the_address_back(
    script: ModuleType, dynamodb: DynamoDBClient, address: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    repo.admit_waitlist_join(_join(address), 100, store=True)
    out = io.StringIO()
    script.export_csv(list(script.entries(dynamodb, TABLE, NOW)), out)
    cell = list(csv.reader(io.StringIO(out.getvalue())))[1][0]
    assert not cell.startswith(("=", "+", "-", "@", "\t", "\r"))
    assert cell == (f"'{address}" if address[0] in "=+-'" else address)
    # The stored address is unchanged, and purge finds it again from the file.
    assert _stored(dynamodb) == [address]
    out.seek(0)
    assert script.purge(dynamodb, TABLE, script.read_export(out)).deleted == 1
    assert _stored(dynamodb) == []


def test_every_cell_round_trips_through_the_neutralised_form(script: ModuleType) -> None:
    rng = Random(20261125)
    alphabet = "=+-@\t\r'\"a0., "
    for _ in range(2000):
        value = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 6)))
        safe = script.safe_cell(value)
        assert not safe.startswith(("=", "+", "-", "@", "\t", "\r"))
        assert script.unsafe_cell(safe) == value


def test_maintenance_and_joins_never_let_the_entries_outnumber_the_count_or_the_cap(
    script: ModuleType, dynamodb: DynamoDBClient
) -> None:
    """Seeded sequences of joins (new, repeated, caught by the hidden field), deletes,
    exports, purges, and TTL deleting expired entries on its own: after every step the
    entries stored never exceed the count, the count never exceeds the cap, and a purge
    removes exactly the exported entries whose revision was still the exported one, never
    an entry a later join wrote."""
    cap = 6
    rng = Random(4242)
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    pool = [f"p{n}@example.com" for n in range(8)]
    for _ in range(25):
        for item in dynamodb.scan(TableName=TABLE)["Items"]:
            dynamodb.delete_item(TableName=TABLE, Key={"pk": item["pk"], "sk": item["sk"]})
        exports: list[list[Any]] = []
        for _ in range(20):
            step = rng.choice(
                [
                    "join",
                    "join",
                    "join",
                    "delete",
                    "export",
                    "purge",
                    "ttl",
                ]
            )
            if step == "join":
                at = NOW - (RETENTION + timedelta(days=1) if rng.random() < 0.2 else timedelta(0))
                repo.admit_waitlist_join(_join(rng.choice(pool), at), cap, store=rng.random() < 0.8)
            elif step == "delete":
                script.delete(dynamodb, TABLE, rng.choice(pool))
            elif step == "export":
                exports.append(_export_rows(script, dynamodb))
            elif step == "purge" and exports:
                _purge_exactly_the_unchanged_exported(script, dynamodb, exports.pop())
            elif step == "ttl":
                # TTL deletes expired entries and never touches the count.
                for email in script_expired(script, dynamodb):
                    dynamodb.delete_item(
                        TableName=TABLE,
                        Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": f"ENTRY#{email}"}},
                    )
            count = _count_or_zero(dynamodb)
            assert len(_stored(dynamodb)) <= count <= cap, step


def _purge_exactly_the_unchanged_exported(
    script: ModuleType, client: DynamoDBClient, exported: list[Any]
) -> None:
    """Purge removes exactly the exported (address, revision) pairs still stored as they
    were exported, and nothing else: not an address a later join wrote again."""
    before = set(_revisions(client).items())
    script.purge(client, TABLE, exported)
    after = set(_revisions(client).items())
    expected = {(row.email, row.revision) for row in exported} & before
    assert before - after == expected
    assert after == before - expected


def _revisions(client: DynamoDBClient) -> dict[str, str]:
    items = client.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk AND begins_with(sk, :entry)",
        ExpressionAttributeValues={":pk": {"S": WAITLIST_PK}, ":entry": {"S": "ENTRY#"}},
    )["Items"]
    return {i["sk"]["S"].removeprefix("ENTRY#"): i["revision"]["S"] for i in items}


def script_expired(script: ModuleType, client: DynamoDBClient) -> list[str]:
    kept = {e.email for e in script.entries(client, TABLE, NOW)}
    return [e for e in _stored(client) if e not in kept]


def _count_or_zero(client: DynamoDBClient) -> int:
    item = client.get_item(
        TableName=TABLE, Key={"pk": {"S": WAITLIST_PK}, "sk": {"S": WAITLIST_COUNT_SK}}
    ).get("Item")
    return int(item["count"]["N"]) if item and "count" in item else 0


def test_main_refuses_a_mismatched_target_before_reading(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script.boto3, "client", lambda service, **_: _Sts("999988887777"))
    assert script.main(["--environment", "dev", "--account", ACCOUNT, "count"]) == 2
    assert "Refusing" in capsys.readouterr().err
