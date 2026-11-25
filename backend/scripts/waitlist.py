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
    count     the entries kept now (those not past their expiry) and the count that caps
              the list (WAITLIST_MAX_ENTRIES), which counts every entry ever added
    export    every entry kept now, as CSV (email, joinedAt, consentVersion, source), to
              --out (created with owner only permissions; refuses to overwrite) or "-"
    delete    one address, read from standard input so it stays out of shell history;
              prints whether it was on the list. The count goes down by one.
    recount   set the capping count to the entries kept now (after deletes and expiry),
              with --confirm
    purge     delete every entry and set the count to 0, with --confirm-delete-all: for
              after the launch email, or when the list is no longer needed

Addresses are written only to the export's output. Nothing is logged.

Usage:
    uv run python scripts/waitlist.py --environment dev --account <ACCOUNT_ID> count
    uv run python scripts/waitlist.py --environment prod --account <ACCOUNT_ID> \\
        --confirm-production export --out waitlist-prod.csv
    printf '%s\\n' 'someone@example.com' | uv run python scripts/waitlist.py \\
        --environment prod --account <ACCOUNT_ID> --confirm-production delete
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
    WAITLIST_COUNT_SK,
    WAITLIST_PK,
    waitlist_entry_sort_key,
)
from phishai.domain.waitlist import InvalidEmailError, normalise_email

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

PROJECT = "phishai"
INFRA = Path(__file__).resolve().parents[2] / "infra"
ENTRY_PREFIX = waitlist_entry_sort_key("")
EXPORT_FIELDS = ("email", "joinedAt", "consentVersion", "source")
_ACCOUNT = re.compile(r"^\d{12}$")
_CONDITION_FAILED = "ConditionalCheckFailed"
_REFUSED = 2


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


def stored_count(client: DynamoDBClient, table: str) -> int:
    item = client.get_item(TableName=table, Key=_key(WAITLIST_COUNT_SK), ConsistentRead=True)
    return int(item.get("Item", {}).get("count", {}).get("N", "0"))


def export_csv(rows: Sequence[Entry], out: IO[str]) -> None:
    writer = csv.writer(out)
    writer.writerow(EXPORT_FIELDS)
    for row in rows:
        writer.writerow([row.email, row.joined_at, row.consent_version, row.source])


def delete(client: DynamoDBClient, table: str, raw: str) -> bool:
    """Delete one address and take one off the count, both or neither. False if it was not
    on the list. Raises InvalidEmailError for something that is not an address."""
    key = _key(waitlist_entry_sort_key(normalise_email(raw)))
    try:
        client.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": table,
                        "Key": key,
                        "ConditionExpression": "attribute_exists(#pk)",
                        "ExpressionAttributeNames": {"#pk": PARTITION_KEY},
                    }
                },
                {
                    "Update": {
                        "TableName": table,
                        "Key": _key(WAITLIST_COUNT_SK),
                        "UpdateExpression": "ADD #count :minus",
                        "ConditionExpression": "#count > :zero",
                        "ExpressionAttributeNames": {"#count": "count"},
                        "ExpressionAttributeValues": {":minus": {"N": "-1"}, ":zero": {"N": "0"}},
                    }
                },
            ]
        )
    except ClientError as error:
        reasons = [r.get("Code") for r in error.response.get("CancellationReasons", [])]
        if reasons[:1] == [_CONDITION_FAILED]:
            return False
        if reasons[1:2] == [_CONDITION_FAILED]:
            # The count is already 0 (a recount left out an expired entry TTL had not
            # deleted yet): delete the entry alone.
            client.delete_item(TableName=table, Key=key)
            return True
        raise
    return True


def set_count(client: DynamoDBClient, table: str, count: int) -> None:
    client.update_item(
        TableName=table,
        Key=_key(WAITLIST_COUNT_SK),
        UpdateExpression="SET #count = :count",
        ExpressionAttributeNames={"#count": "count"},
        ExpressionAttributeValues={":count": {"N": str(count)}},
    )


def purge(client: DynamoDBClient, table: str, now: datetime) -> int:
    """Delete every entry, expired ones included, and set the count to 0. Returns how many
    of the entries kept now were deleted."""
    deleted = 0
    for item in list(_entry_items(client, table)):
        client.delete_item(TableName=table, Key=_key(item[SORT_KEY]["S"]))
        deleted += _kept(item, now)
    set_count(client, table, 0)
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
    capping = stored_count(ctx.client, ctx.target.table)
    sys.stdout.write(f"{ctx.target.environment}: {kept} entries kept, capping count {capping}.\n")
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


def _recount(ctx: Context) -> int:
    if not ctx.args.confirm:
        sys.stderr.write("Refusing: this sets the capping count. Pass --confirm.\n")
        return _REFUSED
    kept = sum(1 for _ in entries(ctx.client, ctx.target.table, ctx.now))
    set_count(ctx.client, ctx.target.table, kept)
    sys.stdout.write(f"Capping count set to {kept}.\n")
    return 0


def _purge(ctx: Context) -> int:
    if not ctx.args.confirm_delete_all:
        sys.stderr.write("Refusing: this deletes every entry. Pass --confirm-delete-all.\n")
        return _REFUSED
    deleted = purge(ctx.client, ctx.target.table, ctx.now)
    sys.stdout.write(f"Deleted {deleted} entries; the count is 0.\n")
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
    commands.add_parser("purge").add_argument("--confirm-delete-all", action="store_true")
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
