"""Copy one environment's judged practice pool into another's, free (owner only).

Not run in CI. Production's practice pool starts empty (owner's decision, 2026-12-10), and
generating every scenario again costs about 32 US dollars, so the pool already generated and
judged in dev is copied instead. This makes no Bedrock or Polly call and no paid call of any
kind. It reads the source's table and bucket and writes the destination's, once, after the
destination's stack exists.

Which environments. --from and --to each name one of infra/environments.json and both are
verified, with reads only, by the same checks the seed script runs (environment_target.py:
names derived from infra/modules/names, the account the credentials resolve to (STS) must be
--account, the function must exist there and its own configuration must name that table and
bucket). prod needs --confirm-production, as either end. Only dev is a source: the pool goes
into production, never out of it (--from prod is refused), and the two must differ. Any
mismatch refuses with nothing read from a pool or written.

Which code judged it. Items are judged here (content rules, premises, item_state) but served by
the release deployed to the destination: an item this checkout stamps as checked reads as
unverified or withdrawn to an older release, and nobody is served it. Nothing in the
function's configuration carries the release, so --deployed-commit (the commit the destination
was deployed from: the Amplify branch's PHISHAI_RELEASE_COMMIT, set by the same apply as the
function) is required, and the run is refused, with nothing read, unless the code under
backend/src/phishai/domain, in this working tree, is identical to that commit's (git diff
against the commit, and no untracked file there). Run it from the deployed commit, or from one
that changes nothing under that directory.

What is copied: every live item of the source's practice pool, as this checkout judges it
(the destination will run this code): not withdrawn, not unverified under the content rules in
force (standing.item_state, PoolItem.checked and PoolItem.premise), not parked, and its stored
scenario passing the rules again (standing.revalidated: its company, CONTENT_RULES). Each goes
through the adapter's own write path (DynamoRepository.add_pool_item, with no reservation),
so the scenario, the claim of its template, the index page and the revision are written as a
fill writes them, under the same conditions; the descriptor keeps its company, premise and
`checked` fingerprint. A voice item's clip is copied first, bucket to bucket, under the same
key (pool-audio/practice/<id>.mp3: the key derives from the item id, so ids are kept; learners
differ between the environments, so no id can clash, and a clip needs no rewriting). A voice
item whose clip is missing or empty in the source is not copied: the destination's seed would
render its clip at a cost, and an item without one is only half there. A clip that cannot be
verified in the destination (its size differs from the source's) leaves the item out.

Never copied: anything about a learner (progression, served sets, rounds, answers, quotas,
profiles, the waitlist), reservations, parked items, rate counters, audio claims: only the
pool's items, their scenarios, claims, index and clips.

Never overwritten, never withdrawn, never duplicated: an item the destination already holds
(by id) is left as it is; a template the destination already holds a live item about the same
company of, or holds ITEMS_PER_TEMPLATE live items of, or has a fill in progress for, is left
out and counted. A copied item takes the next claim generation of its template in the
destination (the number of items the destination holds of it, withdrawn ones included, as
pool.claim_generation counts), so a template whose first item the source withdrew and
replaced does not leave a gap that would make the destination's own later replacement a
duplicate. Idempotent and resumable: rerun it and it copies what is left (a clip left by an
interrupted run is reused when its size matches, and put right when the item is there without
it); nothing is copied the second time.

Output carries counts only, never scenario text or learner data. Exit codes: 0 done (what was
left out is counted), 1 something did not finish or did not check out (the closing lines say
which reasons a rerun clears and which need inspection), 2 refused to start.

Usage, from backend/:
    uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> \
        --deployed-commit <COMMIT> --confirm-production --dry-run
    uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> \
        --deployed-commit <COMMIT> --confirm-production
"""

import argparse
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import boto3
from botocore.exceptions import ClientError

from environment_target import (
    TargetMismatchError,
    Verified,
    environments,
    verify_environment,
)
from phishai.adapters.audio import audio_key
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import Scenario, ScenarioType
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import ITEMS_PER_TEMPLATE, live_reservations
from phishai.domain.progression.standing import ItemState, item_state, revalidated
from phishai.ports import PoolAddOutcome, pool_audio_owner
from phishai.wiring import AWS_CONFIG, S3_CONFIG

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

PRACTICE = ItemUse.PRACTICE
# The only supported direction: dev's judged pool into production's empty one.
SOURCE_ENVIRONMENT = "dev"
REPOSITORY = Path(__file__).resolve().parents[2]
# Everything that judges a pooled item and reads it back: the content rules (CONTENT_RULES),
# the pretext library and its premises, the companies and their facts, item_state and the
# stored models. Production serves an item only if the code it RUNS agrees with the code
# that judged it here.
JUDGING_CODE = "backend/src/phishai/domain"
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_HTTP_NOT_FOUND = 404
PROGRESS_EVERY = 25


class Count(StrEnum):
    """Everything the report counts, by name."""

    # The source
    ITEMS = "source items"
    LIVE = "live"
    WITHDRAWN = "withdrawn"
    UNVERIFIED = "unverified"
    PARKED = "parked"
    NO_SCENARIO = "no stored scenario"
    FAILS_RULES = "fails the content rules"
    NO_CLIP = "voice without a clip"
    NOT_PRACTICE = "not a practice item"
    UNPARSEABLE = "stored scenario does not parse"
    # The destination
    ALREADY_THERE = "already in the destination"
    COMPANY_TAKEN = "template and company held"
    TEMPLATE_FULL = "template full"
    TEMPLATE_RESERVED = "template being filled"
    TEMPLATE_TAKEN = "claim taken"
    ID_CONFLICT = "id held by another item"
    CLIP_DIFFERS = "clip differs"
    # What was done
    COPIED = "items copied"
    CLIPS_COPIED = "clips copied"
    CLIPS_REUSED = "clips already there"
    CLIPS_REPAIRED = "clips put right"
    ADOPTED = "parked adopted"
    DUPLICATE = "duplicate"
    FAILED = "failed"


# What leaves the run unfinished or unchecked: exit 1.
_PROBLEMS = (
    Count.ID_CONFLICT,
    Count.CLIP_DIFFERS,
    Count.TEMPLATE_TAKEN,
    Count.DUPLICATE,
    Count.FAILED,
)


class CopyRefusedError(Exception):
    """Nothing can be copied: what was read does not hold together."""


@dataclass(frozen=True, slots=True)
class Side:
    """One end: its table's repository and its audio bucket."""

    repository: DynamoRepository
    s3: S3Client
    bucket: str


@dataclass(frozen=True, slots=True)
class Candidate:
    """A live source item, its scenario and its clip (voice), as read."""

    item: PoolItem
    scenario: Scenario
    clip_size: int | None


@dataclass(frozen=True, slots=True)
class Step:
    """One item to write: the descriptor as the destination will hold it (its claim
    generation), whether its clip is to be copied first, and for an item already there
    whether only its clip is missing."""

    candidate: Candidate
    item: PoolItem
    copy_clip: bool
    write_item: bool = True


@dataclass(slots=True)
class Report:
    counts: Counter[Count] = field(default_factory=Counter)
    steps: list[Step] = field(default_factory=list)
    adopt: bool = False  # an item of this copy is parked in the destination

    def problems(self) -> int:
        return sum(self.counts[c] for c in _PROBLEMS)


def clip_key(item_id: str) -> str:
    return audio_key(pool_audio_owner(PRACTICE), item_id)


def clip_size(side: Side, key: str) -> int | None:
    """The object's size, or None when it is not there. Only a 404 means missing: any other
    error (a 403 among them) stops the run, as the audio adapter's exists does."""
    try:
        head = side.s3.head_object(Bucket=side.bucket, Key=key)
    except ClientError as error:
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == _HTTP_NOT_FOUND:
            return None
        raise
    return head["ContentLength"]


def read_source(source: Side, counts: Counter[Count]) -> list[Candidate]:
    """The live items of the source's practice pool, in template and generation order, each
    with its scenario and (voice) its clip's size. Reads only. What is left out is counted."""
    snapshot = source.repository.get_pool(PRACTICE)
    if len(snapshot.items) < snapshot.count:
        raise CopyRefusedError("the source's index lists more items than could be read")
    # get_pool reads the index's pages first and appends the parked items after them.
    indexed, parked = snapshot.items[: snapshot.count], snapshot.items[snapshot.count :]
    counts[Count.ITEMS] = len(indexed)
    counts[Count.PARKED] = len(parked)
    found: list[Candidate] = []
    for item in sorted(indexed, key=lambda i: (i.template_id, i.generation, i.id)):
        candidate = _judge(source, item, counts)
        if candidate is not None:
            counts[Count.LIVE] += 1
            found.append(candidate)
    return found


def _judge(  # noqa: PLR0911 - one return per reason an item is left out
    source: Side, item: PoolItem, counts: Counter[Count]
) -> Candidate | None:
    if item.use is not PRACTICE:
        counts[Count.NOT_PRACTICE] += 1
        return None
    state = item_state(item)
    if state is ItemState.WITHDRAWN:
        counts[Count.WITHDRAWN] += 1
        return None
    if state is ItemState.UNVERIFIED:
        counts[Count.UNVERIFIED] += 1
        return None
    try:
        entry = source.repository.get_pool_entry(PRACTICE, item.id)
    except ValueError:  # pydantic's ValidationError: a stored scenario this checkout cannot read
        # Its message quotes the scenario, so it is counted and never printed.
        counts[Count.UNPARSEABLE] += 1
        return None
    if entry is None:
        counts[Count.NO_SCENARIO] += 1
        return None
    scenario = entry.scenario
    # The stamp on the descriptor is a record of an earlier judgement: judge the stored
    # scenario again under the rules this checkout runs, as the backfill would.
    judged = revalidated(item, scenario)
    if (
        judged.rejected is not None
        or judged.organization != item.organization
        or scenario.type is not item.channel
        or scenario.answer is not item.answer
    ):
        counts[Count.FAILS_RULES] += 1
        return None
    size = None
    if item.channel is ScenarioType.VOICE:
        size = clip_size(source, clip_key(item.id))
        if not size:  # missing, or empty
            counts[Count.NO_CLIP] += 1
            return None
    return Candidate(item=item, scenario=scenario, clip_size=size)


def plan(
    candidates: Sequence[Candidate], source: Side, dest: Side, now: datetime, report: Report
) -> None:
    """What the destination needs, from its own pool as it stands: reads only. Fills
    `report.steps` with the writes and counts what is left out, and why."""
    del source  # candidates carry what the source holds
    snapshot = dest.repository.get_pool(PRACTICE)
    counts = report.counts
    held = {i.id: i for i in snapshot.items}
    # The destination's parked items are in `snapshot.items` after the indexed ones.
    parked_here = {i.id for i in snapshot.items[snapshot.count :]}
    reserved = {r.template_id for r in live_reservations(snapshot.reserved, now)}
    total: Counter[str] = Counter(i.template_id for i in snapshot.items)
    claimed = {(i.template_id, i.generation) for i in snapshot.items}
    companies: dict[str, set[str | None]] = {}
    for i in snapshot.items:
        if item_state(i) is not ItemState.WITHDRAWN:
            companies.setdefault(i.template_id, set()).add(i.organization)
    for candidate in candidates:
        item = candidate.item
        there = held.get(item.id)
        if there is not None:
            _present(candidate, there, parked_here, dest, report)
            continue
        template = item.template_id
        taken = companies.setdefault(template, set())
        if template in reserved:
            counts[Count.TEMPLATE_RESERVED] += 1
        elif item.organization in taken:
            counts[Count.COMPANY_TAKEN] += 1
        elif len(taken) >= ITEMS_PER_TEMPLATE:
            counts[Count.TEMPLATE_FULL] += 1
        elif (template, total[template]) in claimed:
            counts[Count.TEMPLATE_TAKEN] += 1
        else:
            copy_clip = _clip_needed(candidate, dest, report)
            if copy_clip is None:
                continue
            written = item.model_copy(update={"generation": total[template]})
            report.steps.append(Step(candidate, written, copy_clip))
            claimed.add((template, total[template]))
            total[template] += 1
            taken.add(item.organization)


def _present(
    candidate: Candidate, there: PoolItem, parked_here: set[str], dest: Side, report: Report
) -> None:
    """An item the destination already holds: left as it is. Of a voice item only a clip
    that is missing is put right, and an item parked here is adopted."""
    item = candidate.item
    if there.template_id != item.template_id or there.organization != item.organization:
        report.counts[Count.ID_CONFLICT] += 1
        return
    report.counts[Count.ALREADY_THERE] += 1
    if item.id in parked_here:
        report.adopt = True
    if candidate.clip_size is not None:
        copy_clip = _clip_needed(candidate, dest, report)
        if copy_clip:
            report.steps.append(Step(candidate, there, copy_clip=True, write_item=False))


def _clip_needed(candidate: Candidate, dest: Side, report: Report) -> bool | None:
    """Whether the clip is to be copied: False for a clip already in the destination at the
    source's size (an earlier run's) or no clip at all; None, counted, for one that differs
    (never overwritten: the item is left out)."""
    if candidate.clip_size is None:
        return False
    here = clip_size(dest, clip_key(candidate.item.id))
    if here is None:
        return True
    if here != candidate.clip_size:
        report.counts[Count.CLIP_DIFFERS] += 1
        return None
    report.counts[Count.CLIPS_REUSED] += 1
    return False


def copy_clip(source: Side, dest: Side, item_id: str, size: int) -> None:
    """One clip, bucket to bucket, under its own key; the copy is S3's, so it exists whole
    or not at all, and its size is checked before the item that needs it is written."""
    key = clip_key(item_id)
    # No conditional write: nobody else writes this key (it derives from an id minted for one
    # item in the source, and only this tool puts that object in the destination), plan()
    # has just seen it absent, and a rerun leaves an object of the source's size alone.
    dest.s3.copy_object(
        Bucket=dest.bucket, Key=key, CopySource={"Bucket": source.bucket, "Key": key}
    )
    if clip_size(dest, key) != size:
        raise CopyRefusedError("a copied clip does not have the source's size")


def execute(report: Report, source: Side, dest: Side, write: Any = sys.stdout.write) -> None:
    """Write each step, in order: the clip, then the item, so an interruption leaves at
    most a clip the next run reuses. The first step that fails stops the run, counted."""
    counts = report.counts
    adopt = report.adopt
    for step in report.steps:
        item = step.candidate.item
        try:
            if step.copy_clip and step.candidate.clip_size is not None:
                copy_clip(source, dest, item.id, step.candidate.clip_size)
                counts[Count.CLIPS_REPAIRED if not step.write_item else Count.CLIPS_COPIED] += 1
            if step.write_item:
                outcome = dest.repository.add_pool_item(
                    PRACTICE, step.candidate.scenario, step.item
                )
                if outcome is PoolAddOutcome.DUPLICATE:
                    counts[Count.DUPLICATE] += 1
                    continue
                adopt = adopt or outcome is PoolAddOutcome.PARKED
                counts[Count.COPIED] += 1
        except Exception as error:  # noqa: BLE001 - counted by type, never its message
            counts[Count.FAILED] += 1
            write(f"Stopped on {type(error).__name__}: run again to finish.\n")
            return
        if counts[Count.COPIED] and counts[Count.COPIED] % PROGRESS_EVERY == 0 and step.write_item:
            write(f"items copied: {counts[Count.COPIED]}\n")
    if adopt:
        try:
            counts[Count.ADOPTED] = dest.repository.adopt_parked(PRACTICE)
        except Exception as error:  # noqa: BLE001 - counted by type, never its message
            counts[Count.FAILED] += 1
            write(f"Adopting parked items stopped on {type(error).__name__}: run again.\n")


def run(
    source: Side,
    dest: Side,
    *,
    dry_run: bool,
    now: datetime | None = None,
    write: Any = sys.stdout.write,
) -> Report:
    """Read both ends, plan and (unless dry_run) write. A dry run reads only."""
    report = Report()
    candidates = read_source(source, report.counts)
    plan(candidates, source, dest, now or datetime.now(UTC), report)
    if not dry_run:
        execute(report, source, dest, write)
    return report


def summary(report: Report, *, dry_run: bool) -> str:
    """The plan or the result, in counts only."""
    counts = report.counts
    steps = report.steps
    items = sum(s.write_item for s in steps)
    clips = sum(s.copy_clip for s in steps)
    lines = [
        f"Source: {counts[Count.ITEMS]} pool items, {counts[Count.LIVE]} live and copyable;"
        f" left out: {counts[Count.WITHDRAWN]} withdrawn, {counts[Count.UNVERIFIED]} unverified,"
        f" {counts[Count.PARKED]} parked, {counts[Count.NO_SCENARIO]} without a stored scenario,"
        f" {counts[Count.FAILS_RULES]} failing the content rules in force,"
        f" {counts[Count.NO_CLIP]} voice items without a clip.",
        f"Destination: {counts[Count.ALREADY_THERE]} already held (left as they are);"
        f" left out: {counts[Count.COMPANY_TAKEN]} template and company held,"
        f" {counts[Count.TEMPLATE_FULL]} template full, {counts[Count.TEMPLATE_RESERVED]}"
        f" template being filled, {counts[Count.TEMPLATE_TAKEN]} claim taken,"
        f" {counts[Count.ID_CONFLICT]} id held by another item,"
        f" {counts[Count.CLIP_DIFFERS]} clip differs from the source's.",
    ]
    if dry_run:
        lines.append(
            f"Dry run: would copy {items} items and {clips} clips"
            f" ({counts[Count.CLIPS_REUSED]} clips already there). Nothing was written."
        )
    else:
        lines.append(
            f"Result: {counts[Count.COPIED]} items copied, {counts[Count.CLIPS_COPIED]} clips"
            f" copied, {counts[Count.CLIPS_REPAIRED]} clips put right,"
            f" {counts[Count.CLIPS_REUSED]} clips already there, {counts[Count.ADOPTED]} parked"
            f" adopted, {counts[Count.DUPLICATE]} duplicates refused, {counts[Count.FAILED]}"
            " failed."
        )
    lines += advice(counts)
    return "\n".join(lines)


def advice(counts: Counter[Count]) -> list[str]:
    """What to do about each reason a run is left unfinished (exit 1): "run it again" only
    where a rerun can change the outcome."""
    lines = []
    if counts[Count.FAILED] or counts[Count.DUPLICATE] or counts[Count.TEMPLATE_TAKEN]:
        lines.append(
            "Run it again: a rerun finishes what stopped (failed), and clears an item that lost"
            " its template to a fill that raced the copy (duplicate, claim taken). A claim taken"
            " that persists after a rerun needs inspection."
        )
    if counts[Count.ID_CONFLICT] or counts[Count.CLIP_DIFFERS]:
        lines.append(
            "A rerun will not change these, nothing was overwritten: an id held by another item,"
            " or a clip in the destination that is not the source's (its object, under"
            " pool-audio/practice/, is to be inspected and removed by hand, then run again)."
        )
    return lines


class ReleaseMismatchError(TargetMismatchError):
    """The code that judges items here is not the code the destination runs."""


def check_release(commit: str, repository: Path = REPOSITORY) -> None:
    """Refuse unless the code that judges a pooled item (JUDGING_CODE) is, in this checkout's
    working tree, exactly what it was at `commit`, the one the destination's function runs.
    The pool is judged here (content rules, premises, item_state) but served by the deployed
    release: an item this checkout stamps as checked reads as unverified or withdrawn to an
    older release, and nobody is served it. Local reads only; raises TargetMismatchError."""
    if not _COMMIT.match(commit):
        raise ReleaseMismatchError("--deployed-commit must be a full 40 character commit id.")

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed arguments, this clone
            ["git", "-C", str(repository), *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )

    if git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        raise ReleaseMismatchError(
            "the deployed commit is not in this clone: fetch it, then run again."
        )
    same = git("diff", "--quiet", commit, "--", JUDGING_CODE).returncode
    new = git("ls-files", "--others", "--exclude-standard", "--", JUDGING_CODE)
    if same not in (0, 1) or new.returncode != 0:
        raise ReleaseMismatchError("could not compare this checkout with the deployed commit.")
    if same == 1 or new.stdout.strip():
        raise ReleaseMismatchError(
            f"the code under {JUDGING_CODE} differs from the deployed commit's: items judged here"
            " would not be served there. Check out the deployed commit (or deploy this one"
            " first) and run again."
        )


def verify_ends(args: argparse.Namespace, region: str) -> tuple[Verified, Verified]:
    """Both ends, by the checks the seed script runs. Reads only."""
    sts = boto3.client("sts", region_name=region)
    functions = boto3.client("lambda", region_name=region)
    return tuple(  # type: ignore[return-value]
        verify_environment(
            environment,
            args.account,
            confirm_production=args.confirm_production,
            sts=sts,
            functions=functions,
            region=region,
        )
        for environment in (args.source, args.destination)
    )


def build_sides(source: Verified, dest: Verified) -> tuple[Side, Side]:
    def side(target: Verified) -> Side:
        return Side(
            repository=DynamoRepository(
                boto3.client("dynamodb", region_name=target.region, config=AWS_CONFIG),
                target.names.table,
            ),
            s3=boto3.client("s3", region_name=target.region, config=S3_CONFIG),
            bucket=target.names.audio_bucket,
        )

    return side(source), side(dest)


def _refusal(message: str) -> int:
    sys.stderr.write(f"Refusing to run: {message}\n")
    return 2


def _described(error: BaseException) -> str:
    """An error as its type (and AWS's error code), never its message: a message may quote a
    scenario or an id."""
    code = error.response.get("Error", {}).get("Code") if isinstance(error, ClientError) else None
    return f"{type(error).__name__}{f' ({code})' if code else ''}"


def _checked(args: argparse.Namespace, region: str) -> tuple[Verified, Verified] | int:
    """Both ends verified, or the exit code of the refusal: the direction, the release, the
    environments. Nothing is read from a pool or written."""
    if args.source != SOURCE_ENVIRONMENT:
        return _refusal(f"the pool is copied only from {SOURCE_ENVIRONMENT}, never out of prod.")
    if args.source == args.destination:
        return _refusal("--from and --to are the same environment.")
    try:
        check_release(args.deployed_commit)
        return verify_ends(args, region)
    except TargetMismatchError as error:
        return _refusal(str(error))
    except Exception as error:  # noqa: BLE001 - STS, Lambda or a missing function: named, not quoted
        return _refusal(f"could not verify the environments ({_described(error)}).")


def main(argv: list[str]) -> int:
    region, defined = environments()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--from",
        dest="source",
        required=True,
        choices=sorted(defined),
        help=f"only {SOURCE_ENVIRONMENT}: the pool is copied into production, never out of it",
    )
    parser.add_argument("--to", dest="destination", required=True, choices=sorted(defined))
    parser.add_argument("--account", required=True, help="the AWS account id of both environments")
    parser.add_argument(
        "--deployed-commit",
        required=True,
        help="the full commit id the destination's function was deployed from (the Amplify"
        " branch's PHISHAI_RELEASE_COMMIT, set by the same apply); refused unless the code that"
        f" judges items ({JUDGING_CODE}) is identical in this checkout",
    )
    parser.add_argument(
        "--confirm-production", action="store_true", help="required when either end is prod"
    )
    parser.add_argument("--dry-run", action="store_true", help="print what would be copied, free")
    args = parser.parse_args(argv)
    checked = _checked(args, region)
    if isinstance(checked, int):
        return checked
    source, dest = checked
    sys.stdout.write(
        f"Copying the practice pool from {source.environment} (table {source.names.table}) to"
        f" {dest.environment} (table {dest.names.table}): account and region verified."
        f"{' Dry run.' if args.dry_run else ''}\n"
    )
    try:
        report = run(*build_sides(source, dest), dry_run=args.dry_run)
    except CopyRefusedError as error:
        return _refusal(str(error))
    except Exception as error:  # noqa: BLE001 - counts only: never a traceback or a message
        sys.stderr.write(
            f"Stopped on {_described(error)} before finishing: nothing is half written that a"
            " rerun does not finish. Run it again; if it repeats, inspect.\n"
        )
        return 1
    sys.stdout.write(f"{summary(report, dry_run=args.dry_run)}\n")
    return 1 if report.problems() else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
