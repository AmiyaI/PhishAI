"""Take one account out of its team in an environment's table (owner only).

Not run in CI. People leave a team themselves, in the app. This is for the account that
cannot: one the owner is about to delete because its holder asked (infra/README.md, Team
mode). Deleting the account alone would leave the name they typed, their rounds and their
seat in the team's record.

It does what the app does, through the same code (phishai.team_service.TeamService): a
member or a manager leaves; an owner who is alone in the team deletes it. An owner with
other people in the team is refused, because the team is theirs too: hand it over first, or
delete it, in the app.

What it checks first is what reset_learner.py checks: --environment names one of
infra/environments.json, the table is the one infra/modules/names gives it, the account the
credentials resolve to (STS) must be --account, and anything but dev also needs
--confirm-not-dev. Without --confirm it only says what it would do. The reads it needs are
sts:GetCallerIdentity and dynamodb:GetItem; the change needs dynamodb:UpdateItem.

Output carries the role and a count of people only, never a name.

Usage:
    uv run python scripts/leave_team.py --environment dev --account <ACCOUNT_ID> \
        --user <COGNITO_SUB>
    uv run python scripts/leave_team.py --environment dev --account <ACCOUNT_ID> \
        --user <COGNITO_SUB> --confirm
"""

import argparse
import secrets
import sys
import time
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import boto3

from phishai.adapters.teams import DynamoTeamStore
from phishai.domain.teams.changes import find_member
from phishai.domain.teams.model import TeamRole
from phishai.team_service import TeamService, new_secret
from reset_learner import RefusedError, check, environments

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient


def leave(client: DynamoDBClient, table: str, user: str, *, apply: bool) -> str:
    """What was done, or without `apply` would be; raises RefusedError for an owner others
    still depend on."""
    store = DynamoTeamStore(client, table)
    pointer = store.get_team_pointer(user)
    state = store.get_team(pointer.team_id) if pointer else None
    me = find_member(state, user) if state else None
    if state is None or me is None:
        return "The account is in no team. Nothing to do."
    owner = me.role is TeamRole.OWNER
    if owner and len(state.members) > 1:
        raise RefusedError(
            f"the account owns a team of {len(state.members)}. Its owner must hand it over or"
            " delete it, in the app, first."
        )
    if apply:
        service = TeamService(
            store=store,
            clock=lambda: datetime.now(UTC),
            rng=secrets.SystemRandom(),
            new_id=lambda: str(uuid.uuid4()),
            new_secret=new_secret,
            sleep=time.sleep,
            seat_limit=1,  # read only when someone joins, which nothing here does
        )
        if owner:
            service.delete(user, state.name)
        else:
            service.leave(user)
    done = "Deleted" if owner else "Left"
    would = "Would delete" if owner else "Would leave"
    verb = done if apply else f"{would} (pass --confirm)"
    return f"{verb} a team of {len(state.members)}, as its {me.role.value}."


def main(argv: list[str]) -> int:
    region, defined = environments()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--environment", required=True, choices=defined)
    parser.add_argument("--account", required=True, help="the environment's AWS account id")
    parser.add_argument("--user", required=True, help="the person's Cognito sub")
    parser.add_argument(
        "--confirm-not-dev", action="store_true", help="required for any environment but dev"
    )
    parser.add_argument(
        "--confirm", action="store_true", help="do it; without it, only say what it would do"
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
        client = boto3.client("dynamodb", region_name=region)
        sys.stdout.write(leave(client, table, args.user, apply=args.confirm) + "\n")
    except RefusedError as error:
        sys.stderr.write(f"Refusing to run: {error}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
