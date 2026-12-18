"""Reset one learner's progression in an environment's table (owner only).

Not run in CI. It deletes data, so only the owner runs it, with that environment's
credentials. A learner's progression is several items under their partition key,
USER#<sub>: the state (PROGRESSION), the served pages, the closed rounds, and the pages of
the answer log and the module event log, as phishai.adapters.dynamodb defines it
(is_progression_sort_key). Resetting means deleting every one of them, and nothing else
under that key: deleting only PROGRESSION leaves log pages the fresh state does not count,
and every later answer then fails as "progression log out of step" (docs/progression.md,
Records), while deleting the learner's profile, analyzer and demo attempts, generated
scenarios or daily quota counters would lose their history or hand back a day's paid
allowance.

What it checks first. --environment names one of infra/environments.json; the table is
the one infra/modules/names gives it (<project>-<env>); the account the credentials
resolve to (STS) must be --account. Anything but dev also needs --confirm-not-dev. Without
--confirm-delete it only lists what it would delete. The reads it needs are
sts:GetCallerIdentity and dynamodb:Query; deleting needs dynamodb:DeleteItem.

Output carries counts and sort keys only, never item contents.

Usage:
    uv run python scripts/reset_learner.py --environment dev --account <ACCOUNT_ID> \
        --user <COGNITO_SUB>
    uv run python scripts/reset_learner.py --environment dev --account <ACCOUNT_ID> \
        --user <COGNITO_SUB> --confirm-delete
"""

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import boto3

from phishai.adapters.dynamodb import is_progression_sort_key

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

INFRA = Path(__file__).resolve().parents[2] / "infra"
PROJECT = "phishai"  # infra/variables.tf, variable "project"
_ACCOUNT = re.compile(r"^\d{12}$")
# Cognito subs are UUIDs; nothing else may name a partition to delete.
_SUB = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class RefusedError(Exception):
    """The arguments, the credentials and the environment do not all agree."""


class _Sts(Protocol):
    def get_caller_identity(self) -> Mapping[str, Any]: ...


def environments() -> tuple[str, Sequence[str]]:
    """The region and the environment names, from infra/environments.json."""
    definitions = json.loads((INFRA / "environments.json").read_text())
    return definitions["region"], sorted(definitions["environments"])


def table_name(environment: str) -> str:
    return f"{PROJECT}-{environment}"


def check(environment: str, account: str, user: str, *, confirm_not_dev: bool, sts: _Sts) -> str:
    """The table to reset the learner in, after every check; raises RefusedError."""
    if environment != "dev" and not confirm_not_dev:
        raise RefusedError(f"{environment} is not dev. Pass --confirm-not-dev as well.")
    if not _ACCOUNT.match(account):
        raise RefusedError("--account must be a 12 digit AWS account id.")
    if not _SUB.match(user):
        raise RefusedError("--user must be the learner's Cognito sub (a UUID).")
    if sts.get_caller_identity()["Account"] != account:
        raise RefusedError(
            f"the credentials resolve to another account than --account. Use the"
            f" {environment} account's credentials."
        )
    return table_name(environment)


def learner_keys(client: DynamoDBClient, table: str, user: str) -> list[dict[str, Any]]:
    """The keys of the learner's progression items under USER#<sub>, read with strongly
    consistent pages; every other item of the learner is left out."""
    keys: list[dict[str, Any]] = []
    start: dict[str, Any] = {}
    while True:
        page = client.query(
            TableName=table,
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues={":pk": {"S": f"USER#{user}"}},
            ProjectionExpression="pk, sk",
            ConsistentRead=True,
            **start,
        )
        keys += [
            {"pk": k["pk"], "sk": k["sk"]}
            for k in page.get("Items", [])
            if is_progression_sort_key(k["sk"]["S"])
        ]
        last = page.get("LastEvaluatedKey")
        if not last:
            return keys
        start = {"ExclusiveStartKey": last}


def reset(client: DynamoDBClient, table: str, user: str, *, delete: bool) -> list[str]:
    """The sort keys of the learner's progression items, deleted when `delete`."""
    keys = learner_keys(client, table, user)
    if delete:
        for key in keys:
            client.delete_item(TableName=table, Key=key)
    return [k["sk"]["S"] for k in keys]


def main(argv: list[str]) -> int:
    region, defined = environments()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--environment", required=True, choices=defined)
    parser.add_argument("--account", required=True, help="the environment's AWS account id")
    parser.add_argument("--user", required=True, help="the learner's Cognito sub")
    parser.add_argument(
        "--confirm-not-dev", action="store_true", help="required for any environment but dev"
    )
    parser.add_argument(
        "--confirm-delete", action="store_true", help="delete; without it, only list"
    )
    args = parser.parse_args(argv)
    try:
        table = check(
            args.environment,
            args.account,
            args.user,
            confirm_not_dev=args.confirm_not_dev,
            sts=boto3.client("sts", region_name=region),
        )
    except RefusedError as error:
        sys.stderr.write(f"Refusing to run: {error}\n")
        return 2
    client = boto3.client("dynamodb", region_name=region)
    keys = reset(client, table, args.user, delete=args.confirm_delete)
    verb = "Deleted" if args.confirm_delete else "Would delete (pass --confirm-delete)"
    sys.stdout.write(f"{verb} {len(keys)} items in {table}: {', '.join(sorted(keys))}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
