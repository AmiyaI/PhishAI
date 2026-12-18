"""Which environment an owner script runs against, verified before it reads or writes (owner only).

Shared by seed_practice_pool.py and copy_practice_pool.py, so every script that reaches an
environment's table and bucket checks the same things, with reads only: --environment names
one of infra/environments.json, and everything else is derived from it: the expected names
come from the same rules as infra/modules/names (table <project>-<env>, function
<project>-<env>-api, bucket <project>-<env>-audio-<account>); the account the credentials
resolve to (STS) must be the one given; the function must exist in that account in the
environment's Region and its own configuration must name that table and bucket. prod also
needs --confirm-production. Any mismatch raises TargetMismatchError. The reads are
sts:GetCallerIdentity and lambda:GetFunctionConfiguration.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

INFRA = Path(__file__).resolve().parents[2] / "infra"
# infra/variables.tf, variable "project": every resource name starts with it.
PROJECT = "phishai"
_ACCOUNT = re.compile(r"^\d{12}$")


class TargetMismatchError(Exception):
    """The credentials, the deployed stack and --environment do not all agree."""


@dataclass(frozen=True, slots=True)
class Names:
    table: str
    function: str
    audio_bucket: str


@dataclass(frozen=True, slots=True)
class Verified:
    """An environment whose names, account, Region and function configuration all agree."""

    environment: str
    account: str
    region: str
    names: Names
    variables: Mapping[str, str]  # the function's own environment variables


def environments() -> tuple[str, Mapping[str, Any]]:
    """The region and the environments, from infra/environments.json."""
    definitions = json.loads((INFRA / "environments.json").read_text())
    return definitions["region"], definitions["environments"]


def expected_names(environment: str, account: str) -> Names:
    """The names infra/modules/names gives the environment's table, function and bucket."""
    name = f"{PROJECT}-{environment}"
    return Names(table=name, function=f"{name}-api", audio_bucket=f"{name}-audio-{account}")


class Sts(Protocol):
    def get_caller_identity(self) -> Mapping[str, Any]: ...


class Functions(Protocol):
    def get_function_configuration(self, *, FunctionName: str) -> Mapping[str, Any]: ...  # noqa: N803 - boto3's name


def verify_environment(
    environment: str,
    account: str,
    *,
    confirm_production: bool,
    sts: Sts,
    functions: Functions,
    region: str,
) -> Verified:
    """Check the environment against the account the credentials resolve to and the stack
    deployed there, with reads only. Raises TargetMismatchError on any disagreement."""
    if environment == "prod" and not confirm_production:
        raise TargetMismatchError("this is production. Pass --confirm-production as well.")
    if not _ACCOUNT.match(account):
        raise TargetMismatchError("--account must be a 12 digit AWS account id.")
    resolved = sts.get_caller_identity()["Account"]
    if resolved != account:
        raise TargetMismatchError(
            "the credentials resolve to another account than --account. Use the"
            f" {environment} account's credentials."
        )
    names = expected_names(environment, account)
    config = functions.get_function_configuration(FunctionName=names.function)
    arn = str(config["FunctionArn"]).split(":")
    if arn[3] != region or arn[4] != account:
        raise TargetMismatchError(
            f"the {names.function} function is not in {region} in that account."
        )
    variables: Mapping[str, str] = config.get("Environment", {}).get("Variables", {})
    if variables.get("TABLE_NAME") != names.table:
        raise TargetMismatchError(f"the function's table is not {names.table}.")
    if variables.get("AUDIO_BUCKET") != names.audio_bucket:
        raise TargetMismatchError(f"the function's audio bucket is not {names.audio_bucket}.")
    return Verified(
        environment=environment, account=account, region=region, names=names, variables=variables
    )
