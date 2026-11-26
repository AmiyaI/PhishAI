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
not spread over days. It stops when every template of the library has a live item and every
servable pooled voice item has its clip: new entries are published, and a template whose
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

--replace (paid, capped, resumable; with --dry-run, free) is the migration after a change
of the rules or of the publish review's rubric (phishai.domain.review), when stored items
await a review or have failed: it never changes what is served. It reads the pool as the
next revalidation would leave it (DynamoRepository.plan_revalidation, free), reviews each
stored item that awaits a publish review (one paid call each; the review is stored with the
scenario, descriptors untouched), then generates and reviews a replacement for every
catalog template left with no item that will be live (one paid fill each, published held,
unverified, under the template's next claim generation). Nothing it writes is served: the
next --backfill releases the reviewed items and the replacements, and withdraws the items
they replace, in one transaction, and refuses to commit a pool in which a channel's live
items would all have one answer. A rerun skips what is done; a replacement that fails is
not retried in the same run. --replace --dry-run lists the reviews and replacements it
would pay for, with the estimate and the hard ceiling.

--audit (free, read-only, writes nothing) prints, for the pool as the next revalidation
would leave it, every withdrawn item (template, company, channel, answer, the rule, and at
most a short quoted fragment), the counts by rule, how many await a review, and the costs
of the reviews and the replacements, so the figures in a pull request can be re-derived.

Logs and output carry counts only, never scenario text, except --audit's fragments of at
most MAX_FRAGMENT_CHARS characters.

Usage:
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --backfill
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --dry-run
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --all-templates --max-calls <FILLS + CLIPS FROM THE DRY RUN> --confirm-cost
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --audit
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --replace --dry-run
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --replace --max-calls <REVIEWS + REPLACEMENTS FROM THE DRY RUN> --confirm-cost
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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

import boto3
from botocore.config import Config

from phishai.adapters.audio import PollyAudioStore
from phishai.adapters.bedrock import BedrockModel
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.errors import ContentBlockedError, ServiceBusyError, UpstreamError
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario
from phishai.domain.models import MAX_TRANSCRIPT_CHARS, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    OutOfPracticeError,
    one_sided_channels,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.standing import (
    ItemState,
    awaits_review,
    item_state,
    library_entry,
    premise_changed,
)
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

# Estimated most one fill's generation costs at list prices: two Converse calls (a rejected
# or schema-invalid reply is sent back once). The first sends the system prompt, the plan's
# output schema (its register's fields included) and the prompt, at most about 8,800
# characters in the requests tests/unit/test_seed_practice_pool.py samples from the
# library; the second adds the first reply (at most GENERATION_MAX_TOKENS) and the
# corrective message, whose reason may quote at most all of that reply. Counting
# CHARS_PER_TOKEN characters a token (an upper estimate for this English and JSON text, not
# a measurement), that is about 2,900 and at most 5,800 input tokens, and each call answers
# at most 1,400 tokens: about 2.3 cents for Claude Haiku 4.5. The guardrail's content
# filters read at most 42 text units of up to 1,000 characters, about 0.6 cents. The total,
# about 2.9 cents, is rounded up to 3. The test recomputes it from the sampled requests under
# the same ratios; it is an estimate of the ceiling, not a bound the code enforces.
# docs/architecture.md, Cost controls, keeps the same figure.
MAX_USD_PER_FILL_ESTIMATE = 0.03
# Estimated most one publish review costs at list prices (phishai.domain.review): one
# Converse call that sends the review's system prompt, its schema and a prompt holding the
# whole scenario, at most about 10,000 characters for the longest scenario
# tests/unit/test_seed_practice_pool.py builds, and answers at most REVIEW_MAX_TOKENS, with
# the guardrail's text units for both: about 0.9 cents, rounded up to 1. A fill for the pool
# makes the review after its generation under the same unit, so a fill costs at most
# MAX_USD_PER_FILL_ESTIMATE + MAX_USD_PER_REVIEW_ESTIMATE; reviewing a stored item costs one
# review. docs/architecture.md, Cost controls, keeps the same figures.
MAX_USD_PER_REVIEW_ESTIMATE = 0.01
# What one pool fill costs at most: its generation and its review.
MAX_USD_PER_POOL_FILL = MAX_USD_PER_FILL_ESTIMATE + MAX_USD_PER_REVIEW_ESTIMATE
# The longest scenario fragment --audit prints.
MAX_FRAGMENT_CHARS = 40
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
    fills: int  # catalog templates a fill may write: new ones and replacements
    clips: int  # voice clips still to render: unvoiced pooled items and voice fills left
    replacements: int = 0  # of the fills, templates whose every pooled item is withdrawn
    unverified: int = 0  # descriptors not judged or not reviewed: --backfill, --replace


def work_left(service: ProgressionService, repository: PoolReader) -> Left:
    """Free reads: the pool, and whether each pooled voice item has its clip. A template
    is left when no live or unverified item holds it (pool.unavailable_templates), so a
    template whose items are all withdrawn counts as a replacement; retired and alias
    entries are never in the catalog."""
    items = repository.get_pool(ItemUse.PRACTICE).items
    unavailable = unavailable_templates(items, [])
    pooled = {i.template_id for i in items}
    fills = voice = replacements = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            left = set(template_catalog(verdict, channel)) - unavailable
            fills += len(left)
            replacements += len(left & pooled)
            voice += len(left) if channel is ScenarioType.VOICE else 0
    return Left(
        fills=fills,
        clips=voice + len(service.unvoiced_items()),
        replacements=replacements,
        unverified=sum(item_state(i) is ItemState.UNVERIFIED for i in items),
    )


def estimate(left: Left, max_calls: int, clip_usd: float) -> str:
    """The most the work left costs within `max_calls` paid calls when each item is paid
    for once (seed stops after a paid call that fails, so none is paid for twice in a
    run): as many of the calls clips as are left (the dearer kind), the rest fills, each
    fill its generation and its publish review."""
    clips = min(max_calls, left.clips)
    fills = min(max_calls - clips, left.fills)
    total = clips * clip_usd + fills * MAX_USD_PER_POOL_FILL
    return (
        f"Estimate: {fills} fills x at most {MAX_USD_PER_FILL_ESTIMATE:.3f} USD"
        f" (at most {2 * fills} Converse calls) + {fills} publish reviews x at most"
        f" {MAX_USD_PER_REVIEW_ESTIMATE:.3f} USD ({fills} Converse calls) + {clips} voice"
        f" clips x at most {clip_usd:.3f} USD = {total:.2f} USD at list prices, each item"
        " paid for once."
    )


def hard_ceiling(max_calls: int, clip_usd: float) -> str:
    """What the cap alone allows: every one of `max_calls` paid calls billed, failed ones
    included (a call that timed out may still be billed), each at the dearer kind's most
    (a pool fill is its generation and its review)."""
    per_call = max(clip_usd, MAX_USD_PER_POOL_FILL)
    return (
        f"Hard ceiling: {max_calls} paid calls x at most {per_call:.3f} USD"
        f" = {max_calls * per_call:.2f} USD at list prices, even if every call fails."
    )


@dataclass(frozen=True, slots=True)
class Migration:
    """What --replace has to do, read for free from the pool as the next revalidation would
    leave it: the stored items awaiting a publish review, and the catalog templates the pool
    has items of but none that will be live once released (withdrawn, or refused by its
    review), which a replacement fills. Templates never published are --all-templates'."""

    reviews: tuple[PoolItem, ...]
    replacements: tuple[str, ...]
    withdrawn: tuple[PoolItem, ...]


def migration(pool_after: Sequence[PoolItem]) -> Migration:
    """The work of --replace on the pool as the next revalidation would leave it. A
    template is replaced only once no item of it is live or awaits its review there, so
    an item whose review is still to come is reviewed first, and its template replaced
    only when its review refuses it (the next run, or later in the same one)."""
    practice = [i for i in pool_after if i.use is ItemUse.PRACTICE]
    reviews = tuple(i for i in practice if awaits_review(i))
    held = unavailable_templates(practice, [])
    pooled = {i.template_id for i in practice}
    replacements = tuple(
        t
        for verdict in Verdict
        for channel in ScenarioType
        for t in template_catalog(verdict, channel)
        if t in pooled and t not in held
    )
    gone = tuple(i for i in practice if item_state(i) is ItemState.WITHDRAWN)
    return Migration(reviews=reviews, replacements=replacements, withdrawn=gone)


def replace_ceiling(max_calls: int) -> str:
    """What the cap alone allows --replace: every call billed, each at a pool fill's most
    (a fill is dearer than a review, and --replace renders no clip)."""
    return (
        f"Hard ceiling: {max_calls} paid calls x at most {MAX_USD_PER_POOL_FILL:.3f} USD"
        f" = {max_calls * MAX_USD_PER_POOL_FILL:.2f} USD at list prices, even if every call"
        " fails."
    )


def migration_estimate(work: Migration, max_calls: int, clip_usd: float) -> str:
    """The most --replace costs within `max_calls`: the reviews first (one call each), then
    the replacements (a fill and its review each), and the clips of the voice replacements,
    which --all-templates renders after the release. Every review that refuses its item
    adds a replacement, which the cap bounds."""
    reviews = min(max_calls, len(work.reviews))
    fills = min(max_calls - reviews, len(work.replacements))
    voice = sum(_channel_of(t) is ScenarioType.VOICE for t in work.replacements[:fills])
    total = reviews * MAX_USD_PER_REVIEW_ESTIMATE + fills * MAX_USD_PER_POOL_FILL
    return (
        f"Estimate: {reviews} stored item reviews x at most {MAX_USD_PER_REVIEW_ESTIMATE:.3f}"
        f" USD + {fills} replacements x at most {MAX_USD_PER_POOL_FILL:.3f} USD (generation"
        f" and review) = {total:.2f} USD at list prices; then {voice} voice clips x at most"
        f" {clip_usd:.3f} USD = {voice * clip_usd:.2f} USD with --all-templates after the"
        " release. Each review that refuses its item adds one replacement, within the cap."
    )


def _channel_of(template: str) -> ScenarioType | None:
    entry = library_entry(template)
    return entry.scenario_type if entry is not None else None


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


def replace(
    service: ProgressionService, repository: DynamoRepository, max_calls: int
) -> Counter[str]:
    """--replace: review every stored item that awaits a review, then replace every catalog
    template no item will hold live, within `max_calls` paid calls. Nothing it writes is
    served until the next --backfill releases it. Each template is tried once a run (a
    failed one is left for the next run); the cap stops the run between calls."""
    paid = 0

    def charge() -> None:
        nonlocal paid
        if paid >= max_calls:
            raise CallCapReachedError
        paid += 1

    outcomes: Counter[str] = Counter()
    try:
        for item in migration(repository.plan_revalidation(ItemUse.PRACTICE).pool_after).reviews:
            try:
                review = service.review_pool_item(item.id, charge)
            except UpstreamError, ContentBlockedError:
                outcomes["review failed"] += 1
                continue
            outcomes["review refused" if review.rejected else "review passed"] += 1
        # Read once more, so the templates whose review refused their item are replaced too.
        for template in migration(
            repository.plan_revalidation(ItemUse.PRACTICE).pool_after
        ).replacements:
            try:
                service.replace_template(template, charge)
            except UpstreamError, ContentBlockedError, ServiceBusyError, OutOfPracticeError:
                outcomes["replacement failed"] += 1
                continue
            outcomes["replaced"] += 1
            sys.stdout.write(f"paid calls: {paid}\n")
    except CallCapReachedError:
        outcomes["cap"] += 1
    return outcomes


def release(repository: DynamoRepository) -> tuple[bool, str]:
    """--backfill: revalidate the pool and commit it in one step, unless a channel's live
    items would then all have one answer (pool.one_sided_channels), which the channel would
    give away: the refusal names the channels and nothing is written. Returns whether it
    committed, and what to print."""
    plan = repository.plan_revalidation(ItemUse.PRACTICE)
    one_sided = one_sided_channels(plan.pool_after)
    if one_sided:
        names = ", ".join(c.value for c in one_sided)
        return False, (
            f"Refusing to commit: the {names} items left live would all have one answer."
            " Finish --replace first (its dry run lists what is left)."
        )
    done = repository.commit_revalidation(ItemUse.PRACTICE, plan)
    failed = ", ".join(f"{rule} {n}" for rule, n in done.rejected.items()) or "none"
    return True, (
        f"Revalidation: {done.checked} pool items judged under the content rules in force,"
        f" {done.withdrawn} withdrawn ({done.premise_changed} written from an earlier"
        f" version of their entry; failed rules: {failed}), {done.adopted} parked adopted,"
        f" {done.still_parked} still parked (rerun to finish)."
    )


def audit(repository: DynamoRepository, clip_usd: float) -> str:
    """--audit: the pool as the next revalidation would leave it, read only. An item the
    pool had withdrawn already (its descriptor records a rule it broke, or the library no
    longer stands behind its template or company) is counted apart from those the rules in
    force withdraw now; one written from an earlier version of its entry, and not replaced
    since, is listed as premise_changed."""
    pool = repository.get_pool(ItemUse.PRACTICE).items
    plan = repository.plan_revalidation(ItemUse.PRACTICE)
    judged = {after.id: after for _, after, _ in (*plan.judged, *plan.parked)}
    lines = ["Withdrawn by the next revalidation (template, company, channel, answer, rule):"]
    rules: Counter[str] = Counter()
    already = 0
    newest: dict[str, int] = {}
    for item in pool:
        newest[item.template_id] = max(newest.get(item.template_id, 0), item.generation)
    for item in sorted(pool, key=lambda i: (i.template_id, i.generation, i.id)):
        after = judged.get(item.id, item)
        replaced = item.generation < newest.get(item.template_id, 0)
        if item.rejected is not None or (
            item_state(item) is ItemState.WITHDRAWN and (replaced or not premise_changed(item))
        ):
            already += 1
            continue
        if item_state(after) is not ItemState.WITHDRAWN:
            continue
        rule = after.rejected or ("premise_changed" if premise_changed(after) else "withdrawn")
        rules[rule] += 1
        fragment = _fragment(repository, item, rule)
        lines.append(
            f"  {item.template_id} | {after.organization} | {item.channel.value} |"
            f" {item.answer.value} | {rule}{f' | {fragment!r}' if fragment else ''}"
        )
    work = migration(plan.pool_after)
    worst = len(work.reviews) + len(work.replacements)
    lines += [
        f"Pool: {len(pool)} items, {already} withdrawn before this revalidation."
        f" Newly withdrawn: {sum(rules.values())}. By rule: "
        + (", ".join(f"{r} {n}" for r, n in sorted(rules.items())) or "none"),
        f"Awaiting a publish review: {len(work.reviews)}. Templates to replace:"
        f" {len(work.replacements)}.",
        migration_estimate(work, worst, clip_usd),
        f"If every review refused its item: {worst} replacements, at most"
        f" {worst * MAX_USD_PER_POOL_FILL:.2f} USD, besides the reviews' at most"
        f" {len(work.reviews) * MAX_USD_PER_REVIEW_ESTIMATE:.2f} USD.",
    ]
    return "\n".join(lines)


_QUOTED = re.compile(r"'([^']{1,200})'")


def _fragment(repository: DynamoRepository, item: PoolItem, rule: str) -> str | None:
    """At most MAX_FRAGMENT_CHARS characters of what the rule's reason quotes, judged
    again in memory: enough to find the flaw, never the scenario."""
    entry = repository.get_pool_entry(ItemUse.PRACTICE, item.id)
    pretext = library_entry(item.template_id)
    if entry is None or pretext is None:
        return None
    try:
        check_stored_scenario(entry.scenario, pretext)
    except GenerationRejectedError as error:
        if error.code != rule:
            return None
        found = _QUOTED.search(str(error))
        return found.group(1)[:MAX_FRAGMENT_CHARS] if found else None
    return None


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
    if left.unverified and not args.replace:
        return (
            "some pool descriptors were not judged under the content rules in force or not"
            " reviewed under the rubric in force, so what is left is not known yet. Run"
            " --replace first (its --dry-run is free), then --backfill."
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
        " scenario, and record the premise it was written from and the review it passed,"
        " withdrawing those that fail or whose entry changed, in one step (free, idempotent)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="review the stored items that await a publish review and replace the templates"
        " left with no live item, without changing what is served (paid; free with --dry-run)",
    )
    parser.add_argument(
        "--audit", action="store_true", help="print what the next revalidation does (free)"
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
    clip_usd = usd_per_clip(target.engine)
    if args.audit:
        sys.stdout.write(f"{audit(repository, clip_usd)}\n")
        return 0
    if args.replace:
        return _run_replace(args, service, repository, clip_usd)
    if args.backfill:
        committed, message = release(repository)
        sys.stdout.write(f"{message}\n")
        if not committed:
            return 2
    return _run_templates(args, service, repository, clip_usd)


def _run_templates(
    args: argparse.Namespace,
    service: ProgressionService,
    repository: DynamoRepository,
    clip_usd: float,
) -> int:
    left = work_left(service, repository)
    sys.stdout.write(
        f"Left: {left.fills} templates to publish ({left.replacements} of them replacements"
        f" of withdrawn items), {left.clips} voice clips.\n"
    )
    if left.unverified:
        sys.stdout.write(
            f"{left.unverified} pool items are not judged under the content rules in force or"
            " not reviewed under the rubric in force: they are not served or replaced, so the"
            " figures above leave them out. Run --replace (--dry-run first), then --backfill.\n"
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


def _run_replace(
    args: argparse.Namespace,
    service: ProgressionService,
    repository: DynamoRepository,
    clip_usd: float,
) -> int:
    work = migration(repository.plan_revalidation(ItemUse.PRACTICE).pool_after)
    sys.stdout.write(
        f"To review: {len(work.reviews)} stored items. To replace: {len(work.replacements)}"
        " templates:\n" + "".join(f"  {t}\n" for t in work.replacements)
    )
    if args.dry_run:
        calls = len(work.reviews) + len(work.replacements)
        sys.stdout.write(f"{migration_estimate(work, calls, clip_usd)}\n{replace_ceiling(calls)}\n")
        return 0
    refusal = paid_run_refusal(args, Left(fills=0, clips=0))
    if refusal is not None:
        sys.stderr.write(f"Refusing to run: {refusal}\n")
        return 2
    sys.stdout.write(
        f"{migration_estimate(work, args.max_calls, clip_usd)}\n{replace_ceiling(args.max_calls)}\n"
    )
    outcomes = replace(service, repository, args.max_calls)
    sys.stdout.write(f"Outcomes: {dict(outcomes)}\n")
    work = migration(repository.plan_revalidation(ItemUse.PRACTICE).pool_after)
    sys.stdout.write(
        f"Still left: {len(work.reviews)} reviews, {len(work.replacements)} replacements."
        " When none is left, run --backfill to release them in one step.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
