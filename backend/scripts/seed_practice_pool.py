"""Seed the shared practice pool with every template, voice clips included (owner only).

Not run in CI. It makes paid Bedrock and Polly calls against a deployed environment, so it
refuses to start without --confirm-cost and stops before exceeding --max-calls paid calls.
A paid call is either a fill (one generation unit: one Converse call, or two when
validation sends a rejected scenario back once, plus guardrail text units) or one pooled
voice item's clip (one Polly synthesis). Before the first it prints the estimate (the
work left within the cap, each item paid for once) and the hard ceiling (every capped call
billed at the dearer kind's most, failed ones included). A paid call that does not finish
its item stops the run, so no item is paid for twice in one run. --max-failures N lets a
run go on past the first N such calls (the model's filter or its own validation refuses
about one generation in fifty to a hundred, and a long seed would otherwise be many runs):
the item may then be tried again in the same run, each try a paid call counted under the
same --max-calls, so the hard ceiling printed is unchanged; the run stops at the next
failure after N, and at two failures in a row whatever N is (a clip is always the first
work taken, so one that cannot be rendered would otherwise take every allowed failure and
keep the fills from running).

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

The backfill's floor, a second guard. A channel whose live items a learner has not met
are all of one answer gives that answer away to that learner; the round composition is
what prevents that for every learner (a separate change, fix/round-composition-no-leak,
which must be in force before a backfill on any environment learners use). A global count
cannot: it does not know what a learner has met. It only stops a backfill that would leave
a channel and answer nearly empty for everyone: --backfill first judges every descriptor in
memory, with reads only, and refuses, writing nothing and exiting 2, when the pool it would
leave holds fewer than --floor distinct templates with a live item (BACKFILL_FLOOR unless
given) in any channel and answer. --backfill --dry-run prints the same judgement and
whether the floor holds, and writes nothing.

--audit (free, read-only, writes nothing) prints, for the pool as the next revalidation
would leave it, the live items of each channel and answer, every item it would withdraw
(template, company, channel, answer, the rule, and at most MAX_FRAGMENT_CHARS characters of
what the rule quotes), the counts by rule, and the cost of the top-up that replaces them,
so the owner can see what the rules in force withdraw before approving anything.

Rollout after a deploy that moves CONTENT_RULES (docs/progression.md): --audit (it reads the
pool with this code, so it can run before the deploy), the owner approves the cap it
prints, the composition change is deployed first, --backfill (refused if the floor does not
hold), then at once --dry-run and the capped --all-templates top-up.

Logs and output carry counts only, never scenario text, except --audit's fragments of at
most MAX_FRAGMENT_CHARS characters.

Usage:
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --audit
    uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> \
        --backfill --dry-run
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
from phishai.adapters.dynamodb import DynamoRepository, PoolRevalidation
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario
from phishai.domain.models import MAX_TRANSCRIPT_CHARS, ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.standing import (
    ItemState,
    item_state,
    library_entry,
    needs_judgement,
    premise_changed,
    revalidated,
    template_companies,
)
from phishai.ports import PoolEntry, PoolSnapshot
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
# The fewest distinct templates with a live item of one channel and answer --backfill may
# leave: a second guard against emptying a channel for everyone, not a proof for any one
# learner (a learner who has met them all still sees one answer there); the round
# composition is that proof. A lower --floor is the owner's explicit choice.
BACKFILL_FLOOR = 20
# The longest scenario fragment --audit prints: enough to find the flaw, never the scenario.
MAX_FRAGMENT_CHARS = 40
BUSY_PAUSE_SECONDS = 5
MAX_BUSY_RUNS = 3
# The outcomes of a run that finished the item it paid for.
_FINISHED = frozenset({StockOutcome.FILLED, StockOutcome.VOICED})
# Paid calls in a row that did not finish their item: the run stops, whatever --max-failures allows.
MAX_FAILURES_IN_A_ROW = 2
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


class PoolEntryReader(PoolReader, Protocol):
    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None: ...


@dataclass(frozen=True, slots=True)
class Judged:
    """One practice descriptor as stored, and as the next revalidation would leave it."""

    item: PoolItem
    after: PoolItem


def judge_pool(repository: PoolEntryReader) -> list[Judged]:
    """What --backfill would do, in memory, with reads only: every descriptor the
    revalidation judges (standing.needs_judgement) judged from its stored scenario exactly
    as it would be (standing.revalidated); the others as they are. Nothing is written. The
    reads are not one snapshot, so a pool that changes meanwhile (dev keeps the filler off)
    can differ from what a later --backfill judges."""
    judged = []
    for item in repository.get_pool(ItemUse.PRACTICE).items:
        if item.use is not ItemUse.PRACTICE:
            continue
        after = item
        if needs_judgement(item):
            entry = repository.get_pool_entry(ItemUse.PRACTICE, item.id)
            after = revalidated(item, entry.scenario if entry else None)
        judged.append(Judged(item=item, after=after))
    return judged


type Cell = tuple[ScenarioType, Verdict]


def _cells() -> list[Cell]:
    """Every channel and answer the catalog serves."""
    return [(c, v) for c in ScenarioType for v in Verdict if template_catalog(v, c)]


def live_by_cell(items: list[PoolItem]) -> Counter[Cell]:
    return Counter((i.channel, i.answer) for i in items if item_state(i) is ItemState.LIVE)


def live_templates_by_cell(items: list[PoolItem]) -> Counter[Cell]:
    """Distinct templates with a live item, by channel and answer: what a learner can still
    meet there (two items of one template are one story, served to a learner once as new)."""
    live = {(i.channel, i.answer, i.template_id) for i in items if item_state(i) is ItemState.LIVE}
    return Counter((channel, answer) for channel, answer, _ in live)


def short_cells(judged: list[Judged], floor: int) -> list[tuple[Cell, int]]:
    """The channels and answers the revalidation would leave with fewer than `floor`
    templates with a live item, with how many it would leave."""
    live = live_templates_by_cell([j.after for j in judged])
    return [(cell, live[cell]) for cell in _cells() if live[cell] < floor]


def _name(cell: Cell) -> str:
    return f"{cell[0].value} {cell[1].value}"


def cell_table(judged: list[Judged]) -> str:
    """Live items by channel and answer once the revalidation has run, and how many it
    withdraws of each (those --audit lists)."""
    after = [j.after for j in judged]
    live, templates = live_by_cell(after), live_templates_by_cell(after)
    gone = Counter((j.item.channel, j.item.answer) for j in _newly_withdrawn(judged))
    return "\n".join(
        f"  {_name(cell)}: {live[cell]} live after ({templates[cell]} templates),"
        f" {gone[cell]} newly withdrawn, {len(template_catalog(cell[1], cell[0]))} catalog"
        " templates"
        for cell in _cells()
    )


def _withdrawn_now(judged: list[Judged]) -> list[Judged]:
    """The items the revalidation leaves withdrawn that the pool did not count as withdrawn
    already: not refused by a rule at an earlier judgement, nor replaced by a later item of
    their template."""
    newest: dict[str, int] = {}
    for j in judged:
        newest[j.item.template_id] = max(newest.get(j.item.template_id, 0), j.item.generation)
    return [
        j
        for j in judged
        if item_state(j.after) is ItemState.WITHDRAWN
        and j.item.rejected is None
        and j.item.generation >= newest[j.item.template_id]
    ]


def _newly_withdrawn(judged: list[Judged]) -> list[Judged]:
    """Of those, the ones the rules in force or a changed premise withdraw (what --audit
    lists). An item withdrawn on dev for an earlier change of its entry, and not yet
    replaced, is counted here too: the descriptor does not record which version of the
    library withdrew it."""
    return [j for j in _withdrawn_now(judged) if _reason(j.after) != _BY_THE_LIBRARY]


# Withdrawn whatever its content (item_state): its template is retired or an alias, or the
# library no longer admits its company. Not a content rule, so counted apart.
_BY_THE_LIBRARY = "company_or_template"


def _reason(after: PoolItem) -> str:
    entry = library_entry(after.template_id)
    if entry is None or entry.retired is not None or entry.alias_of is not None:
        return _BY_THE_LIBRARY  # withdrawn by its template, whatever else it fails
    if after.rejected is not None:
        return after.rejected
    if premise_changed(after):
        return "premise_changed"
    return _BY_THE_LIBRARY


def floor_report(judged: list[Judged], floor: int) -> tuple[bool, str]:
    """Whether the pool the revalidation leaves keeps `floor` templates with a live item in
    every channel and answer, and the lines that say so."""
    short = short_cells(judged, floor)
    if not short:
        return True, (
            f"Floor: every channel and answer keeps at least {floor} templates with a live item."
        )
    cells = ", ".join(f"{_name(cell)} ({n})" for cell, n in short)
    return False, (
        f"Floor: refusing. The revalidation would leave fewer than {floor} templates with a"
        " live item in"
        f" {cells}, which could give the answer away by channel until the top-up replaces"
        " them. Nothing was written."
    )


_QUOTED = re.compile(r"'([^'\n]{1,200})'|\"([^\"\n]{1,200})\"")


def _fragment(repository: PoolEntryReader, judged: Judged) -> str | None:
    """At most MAX_FRAGMENT_CHARS characters of what the rule's reason quotes, judged again
    in memory: enough to find the flaw, never the scenario."""
    entry = repository.get_pool_entry(ItemUse.PRACTICE, judged.item.id)
    pretext = library_entry(judged.item.template_id)
    if entry is None or pretext is None or judged.after.rejected is None:
        return None
    try:
        check_stored_scenario(entry.scenario, pretext)
    except GenerationRejectedError as error:
        found = _QUOTED.search(str(error))
        if error.code != judged.after.rejected or found is None:
            return None
        return (found.group(1) or found.group(2))[:MAX_FRAGMENT_CHARS]
    return None


def top_up_after(judged: list[Judged]) -> tuple[int, int, int]:
    """What the top-up after the revalidation fills, from the pool it would leave: catalog
    templates with no live or unverified item (pool.unavailable_templates), as
    (replacements of pooled templates, new templates, voice fills among both)."""
    after = [j.after for j in judged]
    unavailable = unavailable_templates(after, [])
    pooled = {i.template_id for i in after}
    replacements = new = voice = 0
    for cell in _cells():
        left = set(template_catalog(cell[1], cell[0])) - unavailable
        replacements += len(left & pooled)
        new += len(left - pooled)
        voice += len(left) if cell[0] is ScenarioType.VOICE else 0
    return replacements, new, voice


def audit(repository: PoolEntryReader, clip_usd: float, floor: int) -> str:
    """--audit: the pool as the next revalidation would leave it, read only."""
    judged = judge_pool(repository)
    gone = _newly_withdrawn(judged)
    rules = Counter(_reason(j.after) for j in gone)
    templates: Counter[str] = Counter()
    lines = ["Withdrawn by the next revalidation (template | company | channel | answer | rule):"]
    for j in sorted(gone, key=lambda j: (j.item.template_id, j.item.generation, j.item.id)):
        templates[j.item.template_id] += 1
        fragment = _fragment(repository, j)
        lines.append(
            f"  {j.item.template_id} | {j.after.organization} | {j.item.channel.value} |"
            f" {j.item.answer.value} | {_reason(j.after)}"
            + (f" | {fragment!r}" if fragment else "")
        )
    replacements, new, voice = top_up_after(judged)
    fills = replacements + new
    calls = fills + voice
    ok, floor_line = floor_report(judged, floor)
    library = len(_withdrawn_now(judged)) - len(gone)
    lines += [
        f"Pool: {len(judged)} practice items; {len(gone)} newly withdrawn from"
        f" {len(templates)} templates. By rule: "
        + (", ".join(f"{r} {n}" for r, n in sorted(rules.items())) or "none"),
        f"Withdrawn by the library whatever their content (a retired or alias template, or a"
        f" company its entry no longer admits), not listed: {library}.",
        "By channel and answer:",
        cell_table(judged),
        floor_line,
        f"Top-up after the backfill: {replacements} replacements and {new} new templates"
        f" ({voice} of them calls, each with a clip), plus any live call still without a clip"
        " (the --dry-run after the backfill counts those).",
        estimate(Left(fills=fills, clips=voice), calls, clip_usd),
        hard_ceiling(calls, clip_usd),
        f"Cap to approve: --max-calls {calls}.",
    ]
    if not ok:
        lines.append("Do not deploy and backfill until the floor holds (see the docstring).")
    return "\n".join(lines)


class Revalidator(PoolEntryReader, Protocol):
    def revalidate_pool(self, use: ItemUse) -> PoolRevalidation: ...


def backfill(repository: Revalidator, floor: int, *, dry_run: bool) -> tuple[int, str]:
    """--backfill: judge the pool in memory first and refuse, writing nothing, when the
    pool it would leave breaks the floor; otherwise (and not a dry run) revalidate it.
    Returns the exit code and what to print."""
    judged = judge_pool(repository)
    ok, floor_line = floor_report(judged, floor)
    table = f"By channel and answer:\n{cell_table(judged)}\n{floor_line}"
    if not ok:
        return 2, table
    if dry_run:
        return 0, f"{table}\nDry run: nothing was written."
    done = repository.revalidate_pool(ItemUse.PRACTICE)
    failed = ", ".join(f"{rule} {n}" for rule, n in done.rejected.items()) or "none"
    return 0, (
        f"{table}\nRevalidation: {done.checked} pool items judged under the content rules in"
        f" force, {done.withdrawn} withdrawn ({done.premise_changed} written from an earlier"
        f" version of their entry; failed rules: {failed}), {done.adopted} parked adopted,"
        f" {done.still_parked} still parked (rerun to finish)."
    )


def seed(
    service: ProgressionService,
    max_calls: int,
    sleep: Callable[[float], None] = time.sleep,
    *,
    max_failures: int = 0,
) -> Counter[str]:
    """Run the filler until everything is published and voiced or the cap is reached;
    returns the outcomes counted. A run that paid but did not finish its item (a failed or
    timed out call, which may have been billed, or an item paid for and not saved) stops
    the seed, so no item is paid for twice in one run: run it again to retry. With
    `max_failures` the run goes on past that many such calls and stops at the next: an item
    may then be paid for again in the run, every try under the same `max_calls`. Two such
    calls in a row stop it whatever is allowed: the filler takes a missing clip first, so a
    clip that cannot be rendered is the next work every time."""
    paid = 0
    failures = 0
    in_a_row = 0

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
        if result.outcome is StockOutcome.FAILED and paid == before:
            # Nothing was paid, so nothing bounds a retry: never go round on it.
            outcomes["stopped"] += 1
            sys.stdout.write("Stopped: the filler failed before any paid call. Run again.\n")
            return outcomes
        if paid > before and result.outcome not in _FINISHED:
            failures += 1
            in_a_row += 1
            if failures > max_failures or in_a_row >= MAX_FAILURES_IN_A_ROW:
                outcomes["stopped"] += 1
                sys.stdout.write(
                    "Stopped: a paid call did not finish its item. Run again to retry.\n"
                )
                return outcomes
            sys.stdout.write(
                f"A paid call did not finish its item ({failures} of {max_failures} allowed):"
                " going on.\n"
            )
        elif paid > before:
            in_a_row = 0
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
    if args.max_failures < 0:
        return "--max-failures is the number of failed paid calls to go on past: 0 or more."
    if left.unverified:
        return (
            "some pool descriptors were not judged under the content rules in force, so"
            " what is left is not known yet. Run --backfill first (free)."
        )
    return None


def _non_negative(value: str) -> int:
    """--floor: a count, so 0 or more (0 is the owner's explicit choice to waive it)."""
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError(f"{value} is negative: give 0 or more")
    return number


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
    parser.add_argument(
        "--max-failures",
        type=int,
        default=0,
        help="go on past this many paid calls that did not finish their item (default 0: stop"
        " at the first); each is still counted under --max-calls",
    )
    parser.add_argument("--confirm-cost", action="store_true", help="acknowledge paid calls")
    parser.add_argument("--dry-run", action="store_true", help="print what is left, free")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="judge every pool item not checked under the rules in force again, from its stored"
        " scenario, and record the premise it was written from, withdrawing those that fail or"
        " whose entry changed (free, idempotent); refused, with nothing written, when it would"
        " leave a channel and answer below --floor templates with a live item; with --dry-run,"
        " writes nothing",
    )
    parser.add_argument(
        "--floor",
        type=_non_negative,
        default=BACKFILL_FLOOR,
        help=f"fewest templates with a live item of each channel and answer --backfill may"
        f" leave (default {BACKFILL_FLOOR}; 0 or more)",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="print what the next revalidation would withdraw and what replacing it costs"
        " (free, read-only)",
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
        sys.stdout.write(f"{audit(repository, clip_usd, args.floor)}\n")
        return 0
    if args.backfill:
        code, message = backfill(repository, args.floor, dry_run=args.dry_run)
        sys.stdout.write(f"{message}\n")
        if code or args.dry_run:
            return code
    return _run_templates(args, service, repository, clip_usd)


def _run_templates(
    args: argparse.Namespace,
    service: ProgressionService,
    repository: DynamoRepository,
    clip_usd: float,
) -> int:
    """What is left after any backfill, and the dry run or the capped paid top-up."""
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
    if args.max_failures:
        sys.stdout.write(
            f"Up to {args.max_failures} failed paid calls are allowed before the run stops: an"
            " item tried again is paid for again, so the estimate is a floor; the hard ceiling"
            " holds.\n"
        )
    outcomes = seed(service, args.max_calls, max_failures=args.max_failures)
    sys.stdout.write(f"Outcomes: {dict(outcomes)}\n")
    left = work_left(service, repository)
    sys.stdout.write(f"Still left: {left.fills} templates, {left.clips} voice clips.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
