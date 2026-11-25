"""Export, count and delete waitlist entries (owner only, the owner's own credentials).

Not run in CI and never by the function. The function's role may only GetItem, PutItem and
UpdateItem, so it cannot list the waitlist; this script queries the table's WAITLIST
partition with the credentials of the person running it, who needs dynamodb:Query,
GetItem, UpdateItem and DeleteItem on the environment's table and sts:GetCallerIdentity.
No paid call is made; DynamoDB reads and writes cost fractions of a cent.

Which environment. --environment names one of infra/environments.json; the table is
<project>-<environment>, as infra/modules/names names it, and the account the credentials
resolve to (STS) must be --account. prod also needs --confirm-production. Any mismatch
refuses before anything is read.

Commands:
    count     the entries kept now (those not past their expiry), the entries stored (past
              their expiry too, until TTL deletes them) and the capping count of admitted
              joins (WAITLIST_MAX_ENTRIES)
    export    every entry kept now, as CSV (email, joinedAt, consentVersion, source), to
              --out (created with owner only permissions; refuses to overwrite) or "-".
              A cell that a spreadsheet would read as a formula (it starts with =, +, -, @,
              a tab or a carriage return) is written with a leading apostrophe, and so is
              one that starts with an apostrophe, so the file opens safely and purge can
              read every address back exactly; the stored address is never changed.
    delete    one address, read from standard input so it stays out of shell history;
              prints whether it was on the list. The count goes down by one.
    recount   set the capping count to the entries stored now, with --confirm. Written
              only if no join or delete changed the count meanwhile (the count's version),
              so it can never undo a join; it retries, then refuses.
    purge     delete exactly the entries of one export, with --export FILE and
              --confirm-delete-exported: for after the launch email went to that file's
              addresses. An entry rewritten since (its address joined again) or already
              gone is left alone and counted, so purge never removes anyone the export did
              not list. Each deletion takes one off the count in the same transaction.

The capping count counts admitted joins (docs/architecture.md, Waitlist), and every entry
stored was written by one, so the entries stored never outnumber it; TTL deletes expired
entries without lowering it, which recount corrects. Every change to the count here is
conditional, so maintenance and the function's joins can run at the same time.

Addresses are written only to the export's output. Nothing is logged.

Usage:
    uv run python scripts/waitlist.py --environment dev --account <ACCOUNT_ID> count
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production export --out waitlist-prod.csv
    printf '%s\\n' 'someone@example.com' | uv run python scripts/waitlist.py \\
        --environment prod --account <ACCOUNT_ID> --confirm-production delete
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production purge --export waitlist-prod.csv --confirm-delete-exported
"""

import argparse
import csv
import json
import os
import re
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Protocol

import boto3
from botocore.exceptions import ClientError

from phishai.adapters.dynamodb import (
    PARTITION_KEY,
    SORT_KEY,
    TTL_ATTRIBUTE,
    WAITLIST_COUNT_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_PK,
    WAITLIST_VERSION_ATTRIBUTE,
    waitlist_entry_sort_key,
)
from phishai.domain.waitlist import InvalidEmailError, normalise_email

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import DeleteTypeDef, UpdateTypeDef

PROJECT = "phishai"
INFRA = Path(__file__).resolve().parents[2] / "infra"
ENTRY_PREFIX = waitlist_entry_sort_key("")
EXPORT_FIELDS = ("email", "joinedAt", "consentVersion", "source")
_ACCOUNT = re.compile(r"^\d{12}$")
_CONDITION_FAILED = "ConditionalCheckFailed"
_REFUSED = 2
# How often recount reads again when joins keep changing the count under it.
RECOUNT_ATTEMPTS = 5
# A cell starting with one of these is a formula to a spreadsheet (OWASP, CSV injection);
# the apostrophe is escaped too, so the prefix can always be taken off again.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "'")


class InconsistentCountError(Exception):
    """An entry exists while the count is 0, which no join or delete can leave behind."""


class RecountContendedError(Exception):
    """Joins kept changing the count while recount read the entries."""


class TargetMismatchError(Exception):
    """The credentials and --environment do not agree, or a confirmation is missing."""


@dataclass(frozen=True, slots=True)
class Target:
    environment: str
    region: str
    table: str


@dataclass(frozen=True, slots=True)
class Entry:
    email: str
    joined_at: str
    consent_version: str
    source: str


class _Sts(Protocol):
    def get_caller_identity(self) -> Mapping[str, Any]: ...


def environments() -> tuple[str, Mapping[str, Any]]:
    definitions = json.loads((INFRA / "environments.json").read_text())
    return definitions["region"], definitions["environments"]


def resolve_target(
    environment: str, account: str, *, confirm_production: bool, sts: _Sts, region: str
) -> Target:
    if environment == "prod" and not confirm_production:
        raise TargetMismatchError("this is production. Pass --confirm-production as well.")
    if not _ACCOUNT.match(account):
        raise TargetMismatchError("--account must be a 12 digit AWS account id.")
    if sts.get_caller_identity()["Account"] != account:
        raise TargetMismatchError(
            "the credentials resolve to another account than --account. Use the"
            f" {environment} account's credentials."
        )
    return Target(environment=environment, region=region, table=f"{PROJECT}-{environment}")


def _key(sk: str) -> dict[str, Any]:
    return {PARTITION_KEY: {"S": WAITLIST_PK}, SORT_KEY: {"S": sk}}


def _entry_items(client: DynamoDBClient, table: str) -> Iterator[dict[str, Any]]:
    """Every entry item of the WAITLIST partition (not the count), page by page."""
    params: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :entry)",
        "ExpressionAttributeNames": {"#pk": PARTITION_KEY, "#sk": SORT_KEY},
        "ExpressionAttributeValues": {":pk": {"S": WAITLIST_PK}, ":entry": {"S": ENTRY_PREFIX}},
        "ConsistentRead": True,
    }
    while True:
        page = client.query(**params)
        yield from page["Items"]
        start = page.get("LastEvaluatedKey")
        if not start:
            return
        params["ExclusiveStartKey"] = start


def _kept(item: Mapping[str, Any], now: datetime) -> bool:
    """Past its expiry an entry is not kept, even before TTL deletes it."""
    return int(item[TTL_ATTRIBUTE]["N"]) > now.timestamp()


def entries(client: DynamoDBClient, table: str, now: datetime) -> Iterator[Entry]:
    """Every entry kept now, in address order."""
    for item in _entry_items(client, table):
        if _kept(item, now):
            yield Entry(
                email=item[SORT_KEY]["S"].removeprefix(ENTRY_PREFIX),
                joined_at=item["joinedAt"]["S"],
                consent_version=item["consentVersion"]["S"],
                source=item.get("source", {}).get("S", ""),
            )


@dataclass(frozen=True, slots=True)
class Count:
    count: int
    version: int | None  # None before the first join wrote it


def stored_count(client: DynamoDBClient, table: str) -> Count:
    item = client.get_item(TableName=table, Key=_key(WAITLIST_COUNT_SK), ConsistentRead=True)
    found = item.get("Item", {})
    version = found.get(WAITLIST_VERSION_ATTRIBUTE, {}).get("N")
    return Count(
        count=int(found.get(WAITLIST_COUNT_ATTRIBUTE, {}).get("N", "0")),
        version=None if version is None else int(version),
    )


def safe_cell(value: str) -> str:
    """The value as an export cell a spreadsheet will not run: a leading apostrophe when it
    starts with a formula character or an apostrophe. Reversed by unsafe_cell."""
    return f"'{value}" if value.startswith(_FORMULA_PREFIXES) else value


def unsafe_cell(cell: str) -> str:
    return cell.removeprefix("'") if cell.startswith("'") else cell


def export_csv(rows: Sequence[Entry], out: IO[str]) -> None:
    writer = csv.writer(out)
    writer.writerow(EXPORT_FIELDS)
    for row in rows:
        writer.writerow(
            [safe_cell(v) for v in (row.email, row.joined_at, row.consent_version, row.source)]
        )


def read_export(source: IO[str]) -> list[tuple[str, str]]:
    """The (address, joinedAt) of every row of an export, exactly as stored."""
    reader = csv.reader(source)
    if next(reader, None) != list(EXPORT_FIELDS):
        raise ValueError("not a waitlist export: the header differs")
    return [(unsafe_cell(row[0]), unsafe_cell(row[1])) for row in reader if row]


def _count_down(table: str) -> UpdateTypeDef:
    """Take one off the count (never below 0) and move its version."""
    return {
        "TableName": table,
        "Key": _key(WAITLIST_COUNT_SK),
        "UpdateExpression": "ADD #count :minus, #version :one",
        "ConditionExpression": "#count > :zero",
        "ExpressionAttributeNames": {
            "#count": WAITLIST_COUNT_ATTRIBUTE,
            "#version": WAITLIST_VERSION_ATTRIBUTE,
        },
        "ExpressionAttributeValues": {
            ":minus": {"N": "-1"},
            ":one": {"N": "1"},
            ":zero": {"N": "0"},
        },
    }


def _delete_counted(client: DynamoDBClient, table: str, email: str, joined_at: str | None) -> bool:
    """Delete one entry and take one off the count, both or neither. With joined_at, only
    the entry as it was then (not one its address rewrote since). False if there was no
    such entry. Raises InconsistentCountError if the entry exists while the count is 0."""
    condition = "attribute_exists(#pk)"
    names = {"#pk": PARTITION_KEY}
    values: dict[str, Any] = {}
    if joined_at is not None:
        condition += " AND #joined = :joined"
        names["#joined"] = "joinedAt"
        values[":joined"] = {"S": joined_at}
    delete: DeleteTypeDef = {
        "TableName": table,
        "Key": _key(waitlist_entry_sort_key(email)),
        "ConditionExpression": condition,
        "ExpressionAttributeNames": names,
    }
    if values:
        delete["ExpressionAttributeValues"] = values
    try:
        client.transact_write_items(
            TransactItems=[{"Delete": delete}, {"Update": _count_down(table)}]
        )
    except ClientError as error:
        reasons = [r.get("Code") for r in error.response.get("CancellationReasons", [])]
        if reasons[:1] == [_CONDITION_FAILED]:
            return False
        if reasons[1:2] == [_CONDITION_FAILED]:
            raise InconsistentCountError from None
        raise
    return True


def delete(client: DynamoDBClient, table: str, raw: str) -> bool:
    """Delete one address and take one off the count, both or neither. False if it was not
    on the list. Raises InvalidEmailError for something that is not an address."""
    return _delete_counted(client, table, normalise_email(raw), None)


def recount(client: DynamoDBClient, table: str) -> int:
    """Set the count to the entries stored now, past their expiry included (each was
    written by an admitted join and is still there), unless a join or delete changed the
    count meanwhile: the count is read first, the entries after, and the write is
    conditional on the version read, so a join that lands at any point makes it read
    again. Returns the count set. Raises RecountContendedError when joins keep coming."""
    for _ in range(RECOUNT_ATTEMPTS):
        before = stored_count(client, table)
        stored = sum(1 for _ in _entry_items(client, table))
        if before.version is None:
            condition = "attribute_not_exists(#version)"
            values: dict[str, Any] = {":count": {"N": str(stored)}, ":first": {"N": "1"}}
            update = "SET #count = :count, #version = :first"
        else:
            condition = "#version = :version"
            values = {
                ":count": {"N": str(stored)},
                ":version": {"N": str(before.version)},
                ":next": {"N": str(before.version + 1)},
            }
            update = "SET #count = :count, #version = :next"
        try:
            client.update_item(
                TableName=table,
                Key=_key(WAITLIST_COUNT_SK),
                UpdateExpression=update,
                ConditionExpression=condition,
                ExpressionAttributeNames={
                    "#count": WAITLIST_COUNT_ATTRIBUTE,
                    "#version": WAITLIST_VERSION_ATTRIBUTE,
                },
                ExpressionAttributeValues=values,
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                continue
            raise
        return stored
    raise RecountContendedError


@dataclass(frozen=True, slots=True)
class PurgeResult:
    deleted: int
    rewritten_or_gone: int


def purge(client: DynamoDBClient, table: str, exported: Sequence[tuple[str, str]]) -> PurgeResult:
    """Delete exactly the entries an export listed, each only as it was exported."""
    deleted = 0
    for email, joined_at in exported:
        deleted += _delete_counted(client, table, email, joined_at)
    return PurgeResult(deleted=deleted, rewritten_or_gone=len(exported) - deleted)


def _open_new_private(path: str) -> IO[str]:
    """A new file only its owner can read; an existing one is never overwritten."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return open(descriptor, "w", newline="", encoding="utf-8")  # noqa: PTH123 - a descriptor


@dataclass(frozen=True, slots=True)
class Context:
    args: argparse.Namespace
    client: DynamoDBClient
    target: Target
    now: datetime
    stdin: IO[str]


def _count(ctx: Context) -> int:
    kept = sum(1 for _ in entries(ctx.client, ctx.target.table, ctx.now))
    stored = sum(1 for _ in _entry_items(ctx.client, ctx.target.table))
    capping = stored_count(ctx.client, ctx.target.table).count
    sys.stdout.write(
        f"{ctx.target.environment}: {kept} entries kept, {stored} stored,"
        f" capping count {capping}.\n"
    )
    return 0


def _export(ctx: Context) -> int:
    rows = list(entries(ctx.client, ctx.target.table, ctx.now))
    if ctx.args.out == "-":
        export_csv(rows, sys.stdout)
        return 0
    with _open_new_private(ctx.args.out) as out:
        export_csv(rows, out)
    sys.stderr.write(f"Wrote {len(rows)} entries to {ctx.args.out}.\n")
    return 0


def _delete(ctx: Context) -> int:
    try:
        found = delete(ctx.client, ctx.target.table, ctx.stdin.readline())
    except InvalidEmailError:
        sys.stderr.write("Refusing: standard input is not one email address.\n")
        return _REFUSED
    except InconsistentCountError:
        sys.stderr.write("Refusing: the entry exists but the count is 0. Run recount first.\n")
        return _REFUSED
    sys.stdout.write("Deleted.\n" if found else "That address is not on the list.\n")
    return 0


def _recount(ctx: Context) -> int:
    if not ctx.args.confirm:
        sys.stderr.write("Refusing: this sets the capping count. Pass --confirm.\n")
        return _REFUSED
    try:
        stored = recount(ctx.client, ctx.target.table)
    except RecountContendedError:
        sys.stderr.write(
            "Refusing: joins kept changing the count. Try again, or switch sign up to open"
            " first (infra/README.md, Waitlist).\n"
        )
        return _REFUSED
    sys.stdout.write(f"Capping count set to {stored}.\n")
    return 0


def _purge(ctx: Context) -> int:
    if not ctx.args.confirm_delete_exported:
        sys.stderr.write(
            "Refusing: this deletes every entry of the export. Pass --confirm-delete-exported.\n"
        )
        return _REFUSED
    try:
        with Path(ctx.args.export).open(newline="", encoding="utf-8") as source:
            exported = read_export(source)
        result = purge(ctx.client, ctx.target.table, exported)
    except ValueError as error:
        sys.stderr.write(f"Refusing: {error}.\n")
        return _REFUSED
    except InconsistentCountError:
        sys.stderr.write("Refusing: an entry exists but the count is 0. Run recount first.\n")
        return _REFUSED
    sys.stdout.write(
        f"Deleted {result.deleted} of the export's {len(exported)} entries;"
        f" {result.rewritten_or_gone} were joined again since or already gone and were kept.\n"
    )
    return 0


COMMANDS: Mapping[str, Callable[[Context], int]] = {
    "count": _count,
    "export": _export,
    "delete": _delete,
    "recount": _recount,
    "purge": _purge,
}


def run(
    args: argparse.Namespace,
    client: DynamoDBClient,
    target: Target,
    now: datetime,
    stdin: IO[str],
) -> int:
    return COMMANDS[args.command](Context(args, client, target, now, stdin))


def parser(environment_names: Sequence[str]) -> argparse.ArgumentParser:
    parsed = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parsed.add_argument("--environment", required=True, choices=sorted(environment_names))
    parsed.add_argument("--account", required=True, help="the environment's AWS account id")
    parsed.add_argument("--confirm-production", action="store_true")
    commands = parsed.add_subparsers(dest="command", required=True)
    commands.add_parser("count")
    commands.add_parser("export").add_argument(
        "--out", required=True, help='a new file, or "-" for standard output'
    )
    commands.add_parser("delete")
    commands.add_parser("recount").add_argument("--confirm", action="store_true")
    purging = commands.add_parser("purge")
    purging.add_argument("--export", required=True, help="the export file whose entries to delete")
    purging.add_argument("--confirm-delete-exported", action="store_true")
    return parsed


def main(argv: list[str]) -> int:
    region, defined = environments()
    args = parser(list(defined)).parse_args(argv)
    try:
        target = resolve_target(
            args.environment,
            args.account,
            confirm_production=args.confirm_production,
            sts=boto3.client("sts", region_name=region),
            region=region,
        )
    except TargetMismatchError as error:
        sys.stderr.write(f"Refusing: {error}\n")
        return _REFUSED
    client = boto3.client("dynamodb", region_name=target.region)
    return run(args, client, target, datetime.now(UTC), sys.stdin)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
