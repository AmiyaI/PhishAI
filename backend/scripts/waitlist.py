"""Export, count and delete waitlist entries (owner only, the owner's own credentials).

Not run in CI and never by the function. The function's role may only GetItem, PutItem and
UpdateItem, so it cannot list the waitlist; this script queries the table's WAITLIST
partition with the credentials of the person running it, who needs dynamodb:Query,
GetItem and DeleteItem on the environment's table and sts:GetCallerIdentity.
No paid call is made; DynamoDB reads and writes cost fractions of a cent.

Which environment. --environment names one of infra/environments.json; the table is
<project>-<environment>, as infra/modules/names names it, and the account the credentials
resolve to (STS) must be --account. prod also needs --confirm-production. Any mismatch
refuses before anything is read.

Commands:
    count     the entries kept now (those not past their expiry), the entries stored (past
              their expiry too, until TTL deletes them) and the capping count of admitted
              joins (compared with WAITLIST_MAX_ENTRIES). Read only.
    export    every entry kept now, as CSV (email, joinedOn, consentVersion, source,
              revision), to --out (created with owner only permissions; refuses to
              overwrite) or "-". A cell that a spreadsheet would read as a formula (it
              starts with =, +, -, @, a tab or a carriage return) is written with a
              leading apostrophe, and so is one that starts with an apostrophe, so the
              file opens safely and purge can read every address back exactly; the stored
              address is never changed.
    delete    one address, read from standard input so it stays out of shell history;
              prints whether it was on the list. A removal request covers the address
              whatever its revision. Then prints (to standard error) the date by which
              the request, and any reply to it, must be deleted from the mailbox.
    purge     delete exactly the entries of one export, with --export FILE and
              --confirm-delete-exported: for after the launch email went to that file's
              addresses. Each is deleted only if its revision is still the exported one;
              an address that joined again since (however soon: every admitted join gets
              a new revision) or is already gone is left alone and counted, so purge never
              removes a join the export did not include. Then prints (to standard
              error) the date by which the export file and the sent launch messages must
              be deleted.

Nothing here writes the capping count: only admitted joins raise it, and neither delete
nor purge (nor TTL) lowers it, because a count that follows which entries are stored would
make later answers depend on which addresses were listed (docs/architecture.md,
Waitlist). So the entries stored never outnumber the count, and every command is safe to
run while joins arrive: the only deletes are a removal request's (delete) and an export's
own entries at their exported revisions (purge). Capacity comes back only by raising
waitlist_max_entries; to stop joins, set signup_mode to open (infra/README.md, Waitlist).

Which list. count, export and purge work on the waitlist unless --list names an interest
list (teams, brand_watch: domain/waitlist.py, Interest), whose entries are read one by one
and written to personally, never with the launch email. delete always covers every list,
because a removal request is about the address, whichever list it is on.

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
        --confirm-production export --list teams --out teams-prod.csv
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
    WAITLIST_CONSENT_ATTRIBUTE,
    WAITLIST_COUNT_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_JOINED_ATTRIBUTE,
    WAITLIST_PK,
    WAITLIST_REVISION_ATTRIBUTE,
    WAITLIST_SOURCE_ATTRIBUTE,
    waitlist_entry_sort_key,
    waitlist_partition,
)
from phishai.domain.waitlist import (
    REMOVAL_REQUEST_RETENTION,
    SENT_MAIL_RETENTION,
    Interest,
    InvalidEmailError,
    normalise_email,
)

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


def _key(sk: str, partition: str = WAITLIST_PK) -> dict[str, Any]:
    return {PARTITION_KEY: {"S": partition}, SORT_KEY: {"S": sk}}


def _partition_items(
    client: DynamoDBClient, table: str, partition: str = WAITLIST_PK
) -> Iterator[dict[str, Any]]:
    """Every entry of a list's partition, page by page."""
    params: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :prefix)",
        "ExpressionAttributeNames": {"#pk": PARTITION_KEY, "#sk": SORT_KEY},
        "ExpressionAttributeValues": {":pk": {"S": partition}, ":prefix": {"S": ENTRY_PREFIX}},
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


def entries(
    client: DynamoDBClient, table: str, now: datetime, partition: str = WAITLIST_PK
) -> Iterator[Entry]:
    """Every entry kept now, in address order."""
    for item in _partition_items(client, table, partition):
        if _kept(item, now):
            yield Entry(
                email=item[SORT_KEY]["S"].removeprefix(ENTRY_PREFIX),
                joined_on=item[WAITLIST_JOINED_ATTRIBUTE]["S"],
                consent_version=item[WAITLIST_CONSENT_ATTRIBUTE]["S"],
                source=item[WAITLIST_SOURCE_ATTRIBUTE]["S"],
                revision=item[WAITLIST_REVISION_ATTRIBUTE]["S"],
            )


def stored_count(client: DynamoDBClient, table: str, partition: str = WAITLIST_PK) -> int:
    """The capping count of admitted joins. Read only: nothing in this script writes it."""
    key = _key(WAITLIST_COUNT_SK, partition)
    item = client.get_item(TableName=table, Key=key, ConsistentRead=True)
    return int(item.get("Item", {}).get(WAITLIST_COUNT_ATTRIBUTE, {}).get("N", "0"))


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


def _delete_entry(
    client: DynamoDBClient,
    table: str,
    sort_key: str,
    revision: str | None,
    partition: str = WAITLIST_PK,
) -> bool:
    """Delete one item of a list's partition; with revision, only as it was at that revision.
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
        "Key": _key(sort_key, partition),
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
    """Delete one address from every list, whatever its revision. False if it was on none.
    Raises InvalidEmailError for something that is not an address."""
    sort_key = waitlist_entry_sort_key(normalise_email(raw))
    found = [
        _delete_entry(client, table, sort_key, None, waitlist_partition(on))
        for on in (None, *Interest)
    ]
    return any(found)


@dataclass(frozen=True, slots=True)
class PurgeResult:
    deleted: int
    rewritten_or_gone: int


def purge(
    client: DynamoDBClient, table: str, exported: Sequence[Exported], partition: str = WAITLIST_PK
) -> PurgeResult:
    """Delete exactly the entries an export listed, each only at its exported revision."""
    deleted = 0
    for row in exported:
        sort_key = waitlist_entry_sort_key(row.email)
        deleted += _delete_entry(client, table, sort_key, row.revision, partition)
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

    @property
    def interest(self) -> Interest | None:
        """The list --list names, or the waitlist."""
        named: str | None = getattr(self.args, "list", None)
        return None if named is None else Interest(named)

    @property
    def partition(self) -> str:
        return waitlist_partition(self.interest)


def _count(ctx: Context) -> int:
    kept = sum(1 for _ in entries(ctx.client, ctx.target.table, ctx.now, ctx.partition))
    stored = sum(1 for _ in _partition_items(ctx.client, ctx.target.table, ctx.partition))
    capping = stored_count(ctx.client, ctx.target.table, ctx.partition)
    named = "" if ctx.interest is None else f", {ctx.interest.value} list"
    sys.stdout.write(
        f"{ctx.target.environment}{named}: {kept} entries kept, {stored} stored,"
        f" capping count {capping}.\n"
    )
    return 0


def _export(ctx: Context) -> int:
    rows = list(entries(ctx.client, ctx.target.table, ctx.now, ctx.partition))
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
    # The request is handled either way; the privacy page promises when its mail goes.
    by = (ctx.now + REMOVAL_REQUEST_RETENTION).date().isoformat()
    sys.stderr.write(
        "Now delete the removal request, and any reply to it, from the mailbox and its trash"
        f" by {by} (within {REMOVAL_REQUEST_RETENTION.days} days of handling it;"
        " infra/README.md, Waitlist).\n"
    )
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
    result = purge(ctx.client, ctx.target.table, exported, ctx.partition)
    sys.stdout.write(
        f"Deleted {result.deleted} of the export's {len(exported)} entries;"
        f" {result.rewritten_or_gone} were joined again since or already gone and were kept.\n"
    )
    by = (ctx.now + SENT_MAIL_RETENTION).date().isoformat()
    sys.stderr.write(
        "Now delete the export file, and the sent launch messages from the mailbox and its"
        f" trash, within {SENT_MAIL_RETENTION.days} days of sending: by {by} if you sent it"
        " today (infra/README.md, Waitlist).\n"
    )
    return 0


COMMANDS: Mapping[str, Callable[[Context], int]] = {
    "count": _count,
    "export": _export,
    "delete": _delete,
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
    counting = commands.add_parser("count")
    exporting = commands.add_parser("export")
    exporting.add_argument("--out", required=True, help='a new file, or "-" for standard output')
    commands.add_parser("delete")
    purging = commands.add_parser("purge")
    for command in (counting, exporting, purging):
        command.add_argument(
            "--list", choices=[i.value for i in Interest], help="an interest list, not the waitlist"
        )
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
