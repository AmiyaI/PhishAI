"""Seed the shared practice pool with every template, voice clips included (owner only).

Not run in CI. It makes paid Bedrock and Polly calls against a deployed environment, so it
refuses to start without --confirm-cost and stops before exceeding --max-calls paid calls.
A paid call is either a fill (one generation unit: one Converse call, or two when
validation sends a rejected scenario back once, plus guardrail text units) or one pooled
voice item's clip (one Polly synthesis). Before the first it prints the estimate (the
work left within the cap, each item paid for once) and the hard ceiling (every capped call
billed at the dearer kind's most, failed ones included). A paid call that does not finish
its item stops the run, so no item is paid for twice in one run.

Which environment. --environment names one of infra/environments.json, and everything
else is derived from it and checked before any write or paid call: the expected names
come from the same rules as infra/modules/names (table <project>-<env>, function
<project>-<env>-api, bucket <project>-<env>-audio-<account>); the account the credentials
resolve to (STS) must be --account; the function must exist in that account and its own
configuration must name that table and bucket. The model, guardrail and voice are read
from that configuration, never typed. prod also needs --confirm-production. Any mismatch
refuses with nothing read from the pool, written or paid. The reads it needs are
sts:GetCallerIdentity and lambda:GetFunctionConfiguration.

What it does (--all-templates, the default and only mode). It runs exactly what the
scheduled filler runs (ProgressionService.stock_pool: the same planning, reservations,
template uniqueness, relative dates and validation, and a missing clip before the next
fill), with this script's own call cap in place of the daily `pool` quota, so seeding is
not spread over days. It stops when every template of the library has a live item, then its
revisit variants (up to pool.ITEMS_PER_TEMPLATE items of each, each about another company its
entry admits, so a learner can meet a premise again in another guise: spaced revisits in
docs/progression.md), and every servable pooled voice item has its clip. Every template is
published before any variant, so a capped run spends its calls on new entries first. New
entries are published, and a template whose
every pooled item the library has withdrawn (its company no longer admitted) gets a
replacement for a company the facts admit, under the next claim generation; retired and
alias entries are never published again. --dry-run prints what is left, the estimate and
the hard ceiling, for free. Run it again after library entries are added (dev keeps the
scheduled filler off).

--backfill (free, idempotent, no paid call; the same target checks) judges again every
pool descriptor not judged under the content rules in force
(phishai.domain.content_rules.CONTENT_RULES), or with no premise recorded: its stored
scenario goes through the checks a newly generated one of its entry and company passes
(planned and service hosts, link and sign-in rules, the planned ask, the teaching point, no
calendar dates), its company is written from the scenario, and one that fails is withdrawn,
its template free for a replacement (the next paid run). A descriptor published before
premises were recorded is stamped with its entry's premise at the commit dev's pool was
seeded from (phishai.domain.progression.seeded), so one whose entry changed since is
withdrawn too, whatever its content: no check can tell whether its text follows the
corrected premise. It prints how many were withdrawn, how many of them for a changed
premise, and the rules that failed. Until it has run after
a deploy that changes the rules, such items are not served or replaced, the function logs
them as "pool items unverified" (the stack's alarm counts it), and a paid run refuses, since
what is left is not known.

Logs and output carry counts only, never scenario text.

Usage:
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --backfill
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --dry-run
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --all-templates --max-calls <FILLS + CLIPS FROM THE DRY RUN> --confirm-cost
    uv run python scripts/seed_practice_pool.py --environment prod --account <ACCOUNT_ID> \
        --confirm-production --all-templates --max-calls 300 --confirm-cost
"""

import argparse
import json
import re
import secrets
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

import boto3
from botocore.config import Config

from phishai.adapters.audio import PollyAudioStore
from phishai.adapters.bedrock import BedrockModel
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import MAX_TRANSCRIPT_CHARS, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.standing import ItemState, item_state, template_companies
from phishai.ports import PoolSnapshot
from phishai.progression_service import ProgressionService, StockOutcome
from phishai.quota_gate import QuotaGate
from phishai.wiring import (
    AWS_CONFIG,
    REGENERATION_CONFIG,
    S3_CONFIG,
    UPSTREAM_CONFIG,
    scenario_generator,
)

if TYPE_CHECKING:
    from mypy_boto3_polly.literals import EngineType, VoiceIdType

INFRA = Path(__file__).resolve().parents[2] / "infra"
# infra/variables.tf, variable "project": every resource name starts with it.
PROJECT = "phishai"

# Estimated most one fill costs at list prices: two Converse calls (a rejected or
# schema-invalid reply is sent back once). The first sends the system prompt, the
# channel's output schema and the prompt, at most about 6,900 characters in the requests
# tests/unit/test_seed_practice_pool.py samples from the library; the second adds the
# first reply (at most GENERATION_MAX_TOKENS) and the corrective message, whose reason may
# quote at most all of that reply. Counting CHARS_PER_TOKEN characters a token (an upper
# estimate for this English and JSON text, not a measurement), that is about 2,300 and at
# most 4,700 input tokens, and each call answers at most 1,200 tokens: about 1.9 cents for
# Claude Haiku 4.5. The guardrail's content filters read at most 34 text units of up to
# 1,000 characters, about 0.5 cents. The total, about 2.4 cents, is rounded up to 2.5. The
# test recomputes it from the sampled requests under the same ratios; it is an estimate of
# the ceiling, not a bound the code enforces. docs/architecture.md, Cost controls, keeps the
# same figure.
MAX_USD_PER_FILL_ESTIMATE = 0.025
INPUT_USD_PER_MILLION_TOKENS = 1.0
OUTPUT_USD_PER_MILLION_TOKENS = 5.0
GUARDRAIL_USD_PER_1000_TEXT_UNITS = 0.15
GUARDRAIL_CHARS_PER_TEXT_UNIT = 1000
CHARS_PER_TOKEN = 3
OUTPUT_CHARS_PER_TOKEN = 4  # what a reply of GENERATION_MAX_TOKENS can hold, for the guardrail
# Polly list prices per million characters, by engine (the function's POLLY_ENGINE). A clip
# is at most MAX_TRANSCRIPT_CHARS characters, so one costs at most this much.
SPEECH_USD_PER_MILLION_CHARS: Mapping[str, float] = {
    "standard": 4.0,
    "neural": 16.0,
    "generative": 30.0,
    "long-form": 100.0,
}
BUSY_PAUSE_SECONDS = 5
MAX_BUSY_RUNS = 3
# The outcomes of a run that finished the item it paid for.
_FINISHED = frozenset({StockOutcome.FILLED, StockOutcome.VOICED})
_ACCOUNT = re.compile(r"^\d{12}$")


class CallCapReachedError(Exception):
    """The run's --max-calls paid calls are used; nothing more is paid for."""


class TargetMismatchError(Exception):
    """The credentials, the deployed stack and --environment do not all agree."""


class _NoQuota:
    """The script pays from its own cap; counting the daily quota would be a defect."""

    def consume(self, *_: object) -> None:
        raise AssertionError("the seed script never counts the daily quota")

    consume_system = consume


@dataclass(frozen=True, slots=True)
class Names:
    table: str
    function: str
    audio_bucket: str


@dataclass(frozen=True, slots=True)
class Target:
    """A verified environment: its stack's names and the function's own configuration."""

    environment: str
    account: str
    region: str
    names: Names
    model_id: str
    guardrail_id: str
    guardrail_version: str
    voice_id: str
    engine: str


def environments() -> tuple[str, Mapping[str, Any]]:
    """The region and the environments, from infra/environments.json."""
    definitions = json.loads((INFRA / "environments.json").read_text())
    return definitions["region"], definitions["environments"]


def expected_names(environment: str, account: str) -> Names:
    """The names infra/modules/names gives the environment's table, function and bucket."""
    name = f"{PROJECT}-{environment}"
    return Names(table=name, function=f"{name}-api", audio_bucket=f"{name}-audio-{account}")


class _Sts(Protocol):
    def get_caller_identity(self) -> Mapping[str, Any]: ...


class _Lambda(Protocol):
    def get_function_configuration(self, *, FunctionName: str) -> Mapping[str, Any]: ...  # noqa: N803 - boto3's name


def resolve_target(
    environment: str,
    account: str,
    *,
    confirm_production: bool,
    sts: _Sts,
    functions: _Lambda,
    region: str,
) -> Target:
    """Check --environment against the account the credentials resolve to and the stack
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
    if variables.get("POLLY_ENGINE") not in SPEECH_USD_PER_MILLION_CHARS:
        raise TargetMismatchError("the function's POLLY_ENGINE has no known price.")
    return Target(
        environment=environment,
        account=account,
        region=region,
        names=names,
        model_id=variables["MODEL_ID"],
        guardrail_id=variables["GUARDRAIL_ID"],
        guardrail_version=variables["GUARDRAIL_VERSION"],
        voice_id=variables["POLLY_VOICE_ID"],
        engine=variables["POLLY_ENGINE"],
    )


def usd_per_clip(engine: str) -> float:
    return MAX_TRANSCRIPT_CHARS * SPEECH_USD_PER_MILLION_CHARS[engine] / 1e6


class PoolReader(Protocol):
    def get_pool(self, use: ItemUse) -> PoolSnapshot: ...


@dataclass(frozen=True, slots=True)
class Left:
    fills: int  # fills left: new templates, replacements and revisit variants
    clips: int  # voice clips still to render: unvoiced pooled items and voice fills left
    replacements: int = 0  # of the fills, templates whose every pooled item is withdrawn
    unverified: int = 0  # descriptors not judged under the rules in force: --backfill first
    variants: int = 0  # of the fills, revisit variants (pool.variants_left), at most


def work_left(service: ProgressionService, repository: PoolReader) -> Left:
    """Free reads: the pool, and whether each pooled voice item has its clip. A template
    is left when no live or unverified item holds it (pool.unavailable_templates), so a
    template whose items are all withdrawn counts as a replacement; retired and alias
    entries are never in the catalog. Then each template may take revisit variants up to
    pool.ITEMS_PER_TEMPLATE items, one per company its entry admits: counted at most (a
    template published by this run takes its variants after it)."""
    items = repository.get_pool(ItemUse.PRACTICE).items
    unavailable = unavailable_templates(items, [])
    pooled = {i.template_id for i in items}
    fills = voice = replacements = variants = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            companies = template_companies(verdict, channel)
            left = set(template_catalog(verdict, channel)) - unavailable
            fills += len(left)
            replacements += len(left & pooled)
            more = 0
            for template in template_catalog(verdict, channel):
                held = [
                    i
                    for i in items
                    if i.template_id == template and item_state(i) is not ItemState.WITHDRAWN
                ]
                free = len(companies.get(template, frozenset()) - {i.organization for i in held})
                if held:  # its variants: one per company left, up to the target
                    more += max(0, min(ITEMS_PER_TEMPLATE - len(held), free))
                else:  # published by this run first, about one of the companies left
                    more += max(0, min(ITEMS_PER_TEMPLATE - 1, free - 1))
            variants += more
            voice += len(left) + more if channel is ScenarioType.VOICE else 0
    return Left(
        fills=fills + variants,
        clips=voice + len(service.unvoiced_items()),
        replacements=replacements,
        unverified=sum(item_state(i) is ItemState.UNVERIFIED for i in items),
        variants=variants,
    )


def estimate(left: Left, max_calls: int, clip_usd: float) -> str:
    """The most the work left costs within `max_calls` paid calls when each item is paid
    for once (seed stops after a paid call that fails, so none is paid for twice in a
    run): as many of the calls clips as are left (the dearer kind), the rest fills."""
    clips = min(max_calls, left.clips)
    fills = min(max_calls - clips, left.fills)
    total = clips * clip_usd + fills * MAX_USD_PER_FILL_ESTIMATE
    return (
        f"Estimate: {fills} fills x at most {MAX_USD_PER_FILL_ESTIMATE:.3f} USD"
        f" (at most {2 * fills} Converse calls) + {clips} voice clips x at most"
        f" {clip_usd:.3f} USD = {total:.2f} USD at list prices, each item paid for once."
    )


def hard_ceiling(max_calls: int, clip_usd: float) -> str:
    """What the cap alone allows: every one of `max_calls` paid calls billed, failed ones
    included (a call that timed out may still be billed), each at the dearer kind's most."""
    per_call = max(clip_usd, MAX_USD_PER_FILL_ESTIMATE)
    return (
        f"Hard ceiling: {max_calls} paid calls x at most {per_call:.3f} USD"
        f" = {max_calls * per_call:.2f} USD at list prices, even if every call fails."
    )


def seed(
    service: ProgressionService, max_calls: int, sleep: Callable[[float], None] = time.sleep
) -> Counter[str]:
    """Run the filler until everything is published and voiced or the cap is reached;
    returns the outcomes counted. A run that paid but did not finish its item (a failed or
    timed out call, which may have been billed, or an item paid for and not saved) stops
    the seed, so no item is paid for twice in one run: run it again to retry."""
    paid = 0

    def charge() -> None:
        nonlocal paid
        if paid >= max_calls:
            raise CallCapReachedError
        paid += 1

    outcomes: Counter[str] = Counter()
    busy = 0
    while True:
        before = paid
        try:
            result = service.stock_pool(charge=charge)
        except CallCapReachedError:
            outcomes["cap"] += 1
            return outcomes
        outcomes[result.outcome.value] += 1
        outcomes["adopted"] += result.adopted
        sys.stdout.write(f"paid calls: {paid}\n")
        if paid > before and result.outcome not in _FINISHED:
            outcomes["stopped"] += 1
            sys.stdout.write("Stopped: a paid call did not finish its item. Run again to retry.\n")
            return outcomes
        if result.outcome is StockOutcome.STOCKED:
            return outcomes
        if result.outcome is StockOutcome.BUSY:
            busy += 1
            if busy >= MAX_BUSY_RUNS:
                return outcomes
            sleep(BUSY_PAUSE_SECONDS)


def build_service(target: Target) -> tuple[ProgressionService, DynamoRepository]:
    def client(service: str, config: Config) -> Any:
        return boto3.client(service, region_name=target.region, config=config)  # type: ignore[call-overload]

    repository = DynamoRepository(client("dynamodb", AWS_CONFIG), target.names.table)

    def model(config: Config) -> BedrockModel:
        return BedrockModel(
            client("bedrock-runtime", config),
            model_id=target.model_id,
            guardrail_id=target.guardrail_id,
            guardrail_version=target.guardrail_version,
        )

    audio = PollyAudioStore(
        client("polly", UPSTREAM_CONFIG),
        client("s3", S3_CONFIG),
        bucket=target.names.audio_bucket,
        voice_id=cast("VoiceIdType", target.voice_id),
        engine=cast("EngineType", target.engine),
        url_ttl_seconds=60,
    )
    service = ProgressionService(
        store=repository,
        generator=scenario_generator(model(UPSTREAM_CONFIG), model(REGENERATION_CONFIG)),
        quota=cast("QuotaGate", _NoQuota()),
        clock=lambda: datetime.now(UTC),
        rng=secrets.SystemRandom(),
        new_id=lambda: str(uuid.uuid4()),
        sleep=time.sleep,
        audio=audio,
        filler_daily_quota=0,  # unused: every paid call goes through this script's charge
    )
    return service, repository


def verify(args: argparse.Namespace, region: str) -> Target:
    return resolve_target(
        args.environment,
        args.account,
        confirm_production=args.confirm_production,
        sts=boto3.client("sts", region_name=region),
        functions=boto3.client("lambda", region_name=region),
        region=region,
    )


def paid_run_refusal(args: argparse.Namespace, left: Left) -> str | None:
    """Why a paid run may not start, or None."""
    if not args.confirm_cost:
        return "this makes paid Bedrock and Polly calls. Pass --confirm-cost."
    if args.max_calls < 1:
        return "pass --max-calls, the most paid calls to make."
    if left.unverified:
        return (
            "some pool descriptors were not judged under the content rules in force, so"
            " what is left is not known yet. Run --backfill first (free)."
        )
    return None


def main(argv: list[str]) -> int:
    region, defined = environments()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--environment", required=True, choices=sorted(defined))
    parser.add_argument("--account", required=True, help="the environment's AWS account id")
    parser.add_argument(
        "--confirm-production", action="store_true", help="required for --environment prod"
    )
    parser.add_argument(
        "--all-templates",
        action="store_true",
        help="publish every template not yet in the pool and render its voice clips (the default)",
    )
    parser.add_argument("--max-calls", type=int, default=0, help="cap on paid calls this run")
    parser.add_argument("--confirm-cost", action="store_true", help="acknowledge paid calls")
    parser.add_argument("--dry-run", action="store_true", help="print what is left, free")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="judge every pool item not checked under the rules in force again, from its stored"
        " scenario, and record the premise it was written from, withdrawing those that fail or"
        " whose entry changed (free, idempotent)",
    )
    args = parser.parse_args(argv)
    try:
        target = verify(args, region)
    except TargetMismatchError as error:
        sys.stderr.write(f"Refusing to run: {error}\n")
        return 2
    sys.stdout.write(
        f"Target: {target.environment}, table {target.names.table}, account and region verified.\n"
    )
    service, repository = build_service(target)
    if args.backfill:
        done = repository.revalidate_pool(ItemUse.PRACTICE)
        failed = ", ".join(f"{rule} {n}" for rule, n in done.rejected.items()) or "none"
        sys.stdout.write(
            f"Revalidation: {done.checked} pool items judged under the content rules in force,"
            f" {done.withdrawn} withdrawn ({done.premise_changed} written from an earlier"
            f" version of their entry; failed rules: {failed}), {done.adopted} parked adopted,"
            f" {done.still_parked} still parked (rerun to finish).\n"
        )
    clip_usd = usd_per_clip(target.engine)
    left = work_left(service, repository)
    sys.stdout.write(
        f"Left: {left.fills - left.variants} templates to publish ({left.replacements} of them"
        f" replacements of withdrawn items) and {left.variants} revisit variants,"
        f" {left.clips} voice clips.\n"
    )
    if left.unverified:
        sys.stdout.write(
            f"{left.unverified} pool items are not judged under the content rules in force: they"
            " are not served or replaced, so the figures above leave them out. Run --backfill"
            " first.\n"
        )
    if args.backfill:
        return 0
    if args.dry_run:
        calls = left.fills + left.clips
        sys.stdout.write(f"{estimate(left, calls, clip_usd)}\n{hard_ceiling(calls, clip_usd)}\n")
        return 0
    refusal = paid_run_refusal(args, left)
    if refusal is not None:
        sys.stderr.write(f"Refusing to run: {refusal}\n")
        return 2
    sys.stdout.write(
        f"{estimate(left, args.max_calls, clip_usd)}\n{hard_ceiling(args.max_calls, clip_usd)}\n"
    )
    outcomes = seed(service, args.max_calls)
    sys.stdout.write(f"Outcomes: {dict(outcomes)}\n")
    left = work_left(service, repository)
    sys.stdout.write(f"Still left: {left.fills} templates, {left.clips} voice clips.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
