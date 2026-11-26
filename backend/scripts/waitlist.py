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
              their expiry too, until TTL deletes them), the capping count of admitted
              joins (WAITLIST_MAX_ENTRIES) and whether the list is closed. Read only.
    export    every entry kept now, as CSV (email, joinedOn, consentVersion, source,
              revision), to --out (created with owner only permissions; refuses to
              overwrite) or "-". A cell that a spreadsheet would read as a formula (it
              starts with =, +, -, @, a tab or a carriage return) is written with a
              leading apostrophe, and so is one that starts with an apostrophe, so the
              file opens safely and purge can read every address back exactly; the stored
              address is never changed.
    delete    one address, read from standard input so it stays out of shell history;
              prints whether it was on the list. A removal request covers the address
              whatever its revision.
    purge     delete exactly the entries of one export, with --export FILE and
              --confirm-delete-exported: for after the launch email went to that file's
              addresses. Each is deleted only if its revision is still the exported one;
              an address that joined again since (however soon: every admitted join gets
              a new revision) or is already gone is left alone and counted, so purge never
              removes a join the export did not include.
    close     stop admitting joins (every join is then 409 waitlist_full), with --confirm.
    reopen    admit joins again, with --confirm.
    reset     on a closed list only, with --confirm-delete-all: delete every entry and set
              the capping count to 0. For after the launch email, to start a new list.

Neither delete nor purge (nor TTL) lowers the capping count, and nothing here sets it from
the entries: a count that follows which entries are stored would make later answers
depend on which addresses were listed (docs/architecture.md, Waitlist). Capacity comes
back only by raising waitlist_max_entries or by a reset, which deletes everything and is
refused while the list admits joins. So the entries stored never outnumber the count.

Addresses are written only to the export's output. Nothing is logged.

Usage:
    uv run python scripts/waitlist.py --environment dev --account <ACCOUNT_ID> count
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production export --out waitlist-prod.csv
    printf '%s\\n' 'someone@example.com' | uv run python scripts/waitlist.py \\
        --environment prod --account <ACCOUNT_ID> --confirm-production delete
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production purge --export waitlist-prod.csv --confirm-delete-exported
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production close --confirm
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production reset --confirm-delete-all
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
    WAITLIST_CLOSED_ATTRIBUTE,
    WAITLIST_CONSENT_ATTRIBUTE,
    WAITLIST_COUNT_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_JOINED_ATTRIBUTE,
    WAITLIST_PK,
    WAITLIST_REVISION_ATTRIBUTE,
    WAITLIST_SOURCE_ATTRIBUTE,
    WAITLIST_VERSION_ATTRIBUTE,
    waitlist_entry_sort_key,
)
from phishai.domain.waitlist import InvalidEmailError, normalise_email

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

PROJECT = "phishai"
INFRA = Path(__file__).resolve().parents[2] / "infra"
ENTRY_PREFIX = waitlist_entry_sort_key("")
EXPORT_FIELDS = ("email", "joinedOn", "consentVersion", "source", "revision")
_ACCOUNT = re.compile(r"^\d{12}$")
_CONDITION_FAILED = "ConditionalCheckFailedException"
_REFUSED = 2
# A cell starting with one of these is a formula to a spreadsheet (OWASP, CSV injection);
# the apostrophe is escaped too, so the prefix can always be taken off again.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "'")


class ListOpenError(Exception):
    """reset was asked for while the list admits joins (it is not closed)."""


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
    joined_on: str
    consent_version: str
    source: str
    revision: str


@dataclass(frozen=True, slots=True)
class Exported:
    """One row of an export, as purge reads it back."""

    email: str
    revision: str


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


def _partition_items(
    client: DynamoDBClient, table: str, prefix: str | None = ENTRY_PREFIX
) -> Iterator[dict[str, Any]]:
    """Every item of the WAITLIST partition whose sort key starts with prefix (by default
    the entries; None for every item, the count included), page by page."""
    names = {"#pk": PARTITION_KEY}
    values = {":pk": {"S": WAITLIST_PK}}
    condition = "#pk = :pk"
    if prefix is not None:
        condition += " AND begins_with(#sk, :prefix)"
        names["#sk"] = SORT_KEY
        values[":prefix"] = {"S": prefix}
    params: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": condition,
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": values,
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
    for item in _partition_items(client, table):
        if _kept(item, now):
            yield Entry(
                email=item[SORT_KEY]["S"].removeprefix(ENTRY_PREFIX),
                joined_on=item[WAITLIST_JOINED_ATTRIBUTE]["S"],
                consent_version=item[WAITLIST_CONSENT_ATTRIBUTE]["S"],
                source=item[WAITLIST_SOURCE_ATTRIBUTE]["S"],
                revision=item[WAITLIST_REVISION_ATTRIBUTE]["S"],
            )


@dataclass(frozen=True, slots=True)
class Count:
    count: int
    closed: bool


def stored_count(client: DynamoDBClient, table: str) -> Count:
    item = client.get_item(TableName=table, Key=_key(WAITLIST_COUNT_SK), ConsistentRead=True)
    found = item.get("Item", {})
    return Count(
        count=int(found.get(WAITLIST_COUNT_ATTRIBUTE, {}).get("N", "0")),
        closed=WAITLIST_CLOSED_ATTRIBUTE in found,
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
        values = (row.email, row.joined_on, row.consent_version, row.source, row.revision)
        writer.writerow([safe_cell(v) for v in values])


def read_export(source: IO[str]) -> list[Exported]:
    """The address and revision of every row of an export, exactly as stored."""
    reader = csv.reader(source)
    if next(reader, None) != list(EXPORT_FIELDS):
        raise ValueError("not a waitlist export: the header differs")
    rows = []
    for row in reader:
        if not row:
            continue
        if len(row) != len(EXPORT_FIELDS):
            raise ValueError("not a waitlist export: a row has another number of cells")
        rows.append(Exported(email=unsafe_cell(row[0]), revision=unsafe_cell(row[4])))
    return rows


def _delete_entry(client: DynamoDBClient, table: str, sort_key: str, revision: str | None) -> bool:
    """Delete one item of the partition; with revision, only as it was at that revision.
    False if there was no such item. The count is never touched."""
    condition = "attribute_exists(#pk)"
    names = {"#pk": PARTITION_KEY}
    values: dict[str, Any] = {}
    if revision is not None:
        condition += " AND #revision = :revision"
        names["#revision"] = WAITLIST_REVISION_ATTRIBUTE
        values[":revision"] = {"S": revision}
    params: dict[str, Any] = {
        "TableName": table,
        "Key": _key(sort_key),
        "ConditionExpression": condition,
        "ExpressionAttributeNames": names,
    }
    if values:
        params["ExpressionAttributeValues"] = values
    try:
        client.delete_item(**params)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == _CONDITION_FAILED:
            return False
        raise
    return True


def delete(client: DynamoDBClient, table: str, raw: str) -> bool:
    """Delete one address, whatever its revision. False if it was not on the list. Raises
    InvalidEmailError for something that is not an address."""
    return _delete_entry(client, table, waitlist_entry_sort_key(normalise_email(raw)), None)


@dataclass(frozen=True, slots=True)
class PurgeResult:
    deleted: int
    rewritten_or_gone: int


def purge(client: DynamoDBClient, table: str, exported: Sequence[Exported]) -> PurgeResult:
    """Delete exactly the entries an export listed, each only at its exported revision."""
    deleted = 0
    for row in exported:
        deleted += _delete_entry(client, table, waitlist_entry_sort_key(row.email), row.revision)
    return PurgeResult(deleted=deleted, rewritten_or_gone=len(exported) - deleted)


def set_closed(client: DynamoDBClient, table: str, *, closed: bool) -> None:
    """Close the list (no join is admitted until it is reopened) or reopen it. Moves the
    count's version; never changes the count."""
    update = "ADD #version :one " + ("SET #closed = :yes" if closed else "REMOVE #closed")
    params: dict[str, Any] = {
        "TableName": table,
        "Key": _key(WAITLIST_COUNT_SK),
        "UpdateExpression": update,
        "ExpressionAttributeNames": {
            "#version": WAITLIST_VERSION_ATTRIBUTE,
            "#closed": WAITLIST_CLOSED_ATTRIBUTE,
        },
        "ExpressionAttributeValues": {":one": {"N": "1"}}
        | ({":yes": {"BOOL": True}} if closed else {}),
    }
    client.update_item(**params)


def reset(client: DynamoDBClient, table: str) -> int:
    """On a closed list, delete every entry (and the discarded item) and set the count to
    0. Returns how many items were deleted. Raises ListOpenError while the list admits
    joins: a closed list admits none, so nothing can be written between the deletes and
    the new count, and the count after a reset is 0 whatever was listed."""
    if not stored_count(client, table).closed:
        raise ListOpenError
    deleted = 0
    for item in list(_partition_items(client, table, prefix=None)):
        sort_key = item[SORT_KEY]["S"]
        if sort_key != WAITLIST_COUNT_SK:
            deleted += _delete_entry(client, table, sort_key, None)
    try:
        client.update_item(
            TableName=table,
            Key=_key(WAITLIST_COUNT_SK),
            UpdateExpression="SET #count = :zero ADD #version :one",
            ConditionExpression="attribute_exists(#closed)",
            ExpressionAttributeNames={
                "#count": WAITLIST_COUNT_ATTRIBUTE,
                "#version": WAITLIST_VERSION_ATTRIBUTE,
                "#closed": WAITLIST_CLOSED_ATTRIBUTE,
            },
            ExpressionAttributeValues={":zero": {"N": "0"}, ":one": {"N": "1"}},
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == _CONDITION_FAILED:
            raise ListOpenError from None
        raise
    return deleted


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
    stored = sum(1 for _ in _partition_items(ctx.client, ctx.target.table))
    capping = stored_count(ctx.client, ctx.target.table)
    state = "closed" if capping.closed else "open"
    sys.stdout.write(
        f"{ctx.target.environment}: {kept} entries kept, {stored} stored,"
        f" capping count {capping.count}, list {state}.\n"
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
    sys.stdout.write("Deleted.\n" if found else "That address is not on the list.\n")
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
    except ValueError as error:
        sys.stderr.write(f"Refusing: {error}.\n")
        return _REFUSED
    result = purge(ctx.client, ctx.target.table, exported)
    sys.stdout.write(
        f"Deleted {result.deleted} of the export's {len(exported)} entries;"
        f" {result.rewritten_or_gone} were joined again since or already gone and were kept.\n"
    )
    return 0


def _set_closed(ctx: Context, *, closed: bool) -> int:
    if not ctx.args.confirm:
        verb = "closes" if closed else "reopens"
        sys.stderr.write(f"Refusing: this {verb} the list to joins. Pass --confirm.\n")
        return _REFUSED
    set_closed(ctx.client, ctx.target.table, closed=closed)
    sys.stdout.write(
        "The list is closed: no join is admitted.\n" if closed else "The list is open.\n"
    )
    return 0


def _reset(ctx: Context) -> int:
    if not ctx.args.confirm_delete_all:
        sys.stderr.write(
            "Refusing: this deletes every entry and sets the count to 0."
            " Pass --confirm-delete-all.\n"
        )
        return _REFUSED
    try:
        deleted = reset(ctx.client, ctx.target.table)
    except ListOpenError:
        sys.stderr.write(
            "Refusing: the list admits joins. Close it first (close --confirm), after the"
            " launch email (infra/README.md, Waitlist).\n"
        )
        return _REFUSED
    sys.stdout.write(f"Deleted {deleted} items; the count is 0 and the list is still closed.\n")
    return 0


COMMANDS: Mapping[str, Callable[[Context], int]] = {
    "count": _count,
    "export": _export,
    "delete": _delete,
    "purge": _purge,
    "close": lambda ctx: _set_closed(ctx, closed=True),
    "reopen": lambda ctx: _set_closed(ctx, closed=False),
    "reset": _reset,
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
    purging = commands.add_parser("purge")
    purging.add_argument("--export", required=True, help="the export file whose entries to delete")
    purging.add_argument("--confirm-delete-exported", action="store_true")
    commands.add_parser("close").add_argument("--confirm", action="store_true")
    commands.add_parser("reopen").add_argument("--confirm", action="store_true")
    commands.add_parser("reset").add_argument("--confirm-delete-all", action="store_true")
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
