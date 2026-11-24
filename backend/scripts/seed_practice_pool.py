"""Stock the shared practice pool once, before the round screens ship (owner only).

Not run in CI. It makes paid Bedrock calls against a deployed environment's table, so it
refuses to start without --confirm-cost and stops before exceeding --max-calls fills.
Each fill is one generation unit: one Converse call, or two when validation sends a
rejected scenario back once, plus guardrail text units. The cost ceiling is printed
before the first call.

It runs exactly what the scheduled filler runs (ProgressionService.stock_pool: the same
cells, reservations, template uniqueness, relative dates and validation), with this
script's own call cap in place of the daily `pool` quota, so seeding is not spread over
days. It stops when every cell (class, channel and tier) holds --per-cell items. Use the
same --per-cell as the environment's POOL_STOCK_PER_CELL, or the filler keeps going where
the seed stopped. --dry-run reads the pool and prints how many fills are left, for free.

The values are the function's own: read them with
    aws lambda get-function-configuration --function-name <function> \
        --query Environment.Variables
and run with credentials that may read and write the table and invoke the model and
guardrail. Logs and output carry counts only, never scenario text.

Usage:
    uv run python scripts/seed_practice_pool.py --table <TABLE_NAME> \
        --model-id <MODEL_ID> --guardrail-id <GUARDRAIL_ID> \
        --guardrail-version <GUARDRAIL_VERSION> --per-cell 4 --dry-run
    uv run python scripts/seed_practice_pool.py ... --per-cell 4 --max-calls 72 --confirm-cost
"""

import argparse
import secrets
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import cast

import boto3
from botocore.config import Config

from phishai.adapters.bedrock import BedrockModel
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import TIERS, generatable, unavailable_templates
from phishai.progression_service import ProgressionService, StockOutcome
from phishai.quota_gate import QuotaGate
from phishai.wiring import AWS_CONFIG, REGENERATION_CONFIG, UPSTREAM_CONFIG, scenario_generator

# Worst case of one fill at list prices: two Converse calls (a rejected or schema-invalid
# reply is sent back once). The first sends the system prompt, the channel's output
# schema and the prompt, at most about 6,800 characters with the pretext library; the
# second adds the first reply (at most GENERATION_MAX_TOKENS), and the corrective message,
# whose reason may quote at most all of that reply. Counting CHARS_PER_TOKEN characters a
# token (an upper estimate for this English and JSON text), that is about 2,300 and at
# most 4,700 input tokens, and each call answers at most 1,200 tokens: about 1.9 cents for
# Claude Haiku 4.5. The guardrail's content filters read at most 34 text units of up to
# 1,000 characters, about 0.5 cents. The total, about 2.4 cents, is rounded up;
# tests/unit/test_seed_practice_pool.py recomputes it from the longest request the
# library can produce and fails when it no longer fits. docs/architecture.md, Cost
# controls, keeps the same figure.
WORST_CASE_USD_PER_FILL = 0.025
INPUT_USD_PER_MILLION_TOKENS = 1.0
OUTPUT_USD_PER_MILLION_TOKENS = 5.0
GUARDRAIL_USD_PER_1000_TEXT_UNITS = 0.15
GUARDRAIL_CHARS_PER_TEXT_UNIT = 1000
CHARS_PER_TOKEN = 3
OUTPUT_CHARS_PER_TOKEN = 4  # what a reply of GENERATION_MAX_TOKENS can hold, for the guardrail
BUSY_PAUSE_SECONDS = 5
MAX_BUSY_RUNS = 3


class CallCapReachedError(Exception):
    """The run's --max-calls fills are used; nothing more is paid for."""


class _NoQuota:
    """The script pays from its own cap; counting the daily quota would be a defect."""

    def consume(self, *_: object) -> None:
        raise AssertionError("the seed script never counts the daily quota")

    consume_system = consume


def fills_left(pool: Sequence[PoolItem], per_cell: int) -> int:
    """Fills still needed before every cell holds per_cell items: per class and channel,
    what each tier's cell lacks, as far as templates are left in that cell, and never more
    than the channel's templates left (a template serves one cell)."""
    counts = Counter((i.answer, i.channel, i.tier) for i in pool if i.use is ItemUse.PRACTICE)
    unavailable = unavailable_templates(pool, ())
    left = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            room = len(generatable(verdict, channel, unavailable))
            want = sum(
                min(
                    max(0, per_cell - counts[(verdict, channel, t)]),
                    len(generatable(verdict, channel, unavailable, tier=t)),
                )
                for t in TIERS
            )
            left += min(room, want)
    return left


def ceiling(max_calls: int) -> str:
    return (
        f"Cost ceiling: {max_calls} fills x at most {WORST_CASE_USD_PER_FILL:.3f} USD = "
        f"{max_calls * WORST_CASE_USD_PER_FILL:.2f} USD at list prices "
        f"(at most {2 * max_calls} Converse calls)."
    )


def seed(
    service: ProgressionService, max_calls: int, sleep: Callable[[float], None] = time.sleep
) -> Counter[str]:
    """Run the filler until stocked or the cap is reached; returns the outcomes counted."""
    paid = 0

    def charge() -> None:
        nonlocal paid
        if paid >= max_calls:
            raise CallCapReachedError
        paid += 1

    outcomes: Counter[str] = Counter()
    busy = 0
    while True:
        try:
            result = service.stock_pool(charge=charge)
        except CallCapReachedError:
            outcomes["cap"] += 1
            return outcomes
        outcomes[result.outcome.value] += 1
        outcomes["adopted"] += result.adopted
        if result.outcome is StockOutcome.STOCKED:
            return outcomes
        if result.outcome is StockOutcome.BUSY:
            busy += 1
            if busy >= MAX_BUSY_RUNS:
                return outcomes
            sleep(BUSY_PAUSE_SECONDS)
        sys.stdout.write(f"fills paid: {paid}\n")


def build_service(args: argparse.Namespace) -> tuple[ProgressionService, DynamoRepository]:
    repository = DynamoRepository(boto3.client("dynamodb", config=AWS_CONFIG), args.table)

    def model(config: Config) -> BedrockModel:
        return BedrockModel(
            boto3.client("bedrock-runtime", config=config),
            model_id=args.model_id,
            guardrail_id=args.guardrail_id,
            guardrail_version=args.guardrail_version,
        )

    service = ProgressionService(
        store=repository,
        generator=scenario_generator(model(UPSTREAM_CONFIG), model(REGENERATION_CONFIG)),
        quota=cast("QuotaGate", _NoQuota()),
        clock=lambda: datetime.now(UTC),
        rng=secrets.SystemRandom(),
        new_id=lambda: str(uuid.uuid4()),
        sleep=time.sleep,
        stock_per_cell=args.per_cell,
    )
    return service, repository


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--table", required=True, help="the environment's TABLE_NAME")
    parser.add_argument("--model-id", required=True, help="the function's MODEL_ID")
    parser.add_argument("--guardrail-id", required=True, help="the function's GUARDRAIL_ID")
    parser.add_argument(
        "--guardrail-version", required=True, help="the function's GUARDRAIL_VERSION"
    )
    parser.add_argument(
        "--per-cell", type=int, required=True, help="the environment's POOL_STOCK_PER_CELL"
    )
    parser.add_argument("--max-calls", type=int, default=0, help="cap on fills this run")
    parser.add_argument("--confirm-cost", action="store_true", help="acknowledge paid calls")
    parser.add_argument("--dry-run", action="store_true", help="print the fills left, free")
    args = parser.parse_args(argv)
    if not 1 <= args.per_cell <= 100:  # noqa: PLR2004 - the setting's own bounds
        sys.stderr.write("Refusing to run: --per-cell must be 1 to 100.\n")
        return 2
    service, repository = build_service(args)
    left = fills_left(repository.get_pool(ItemUse.PRACTICE).items, args.per_cell)
    sys.stdout.write(f"Fills left to stock every cell to {args.per_cell}: {left}\n")
    if args.dry_run:
        sys.stdout.write(ceiling(left) + "\n")
        return 0
    if not args.confirm_cost:
        sys.stderr.write("Refusing to run: this makes paid Bedrock calls. Pass --confirm-cost.\n")
        return 2
    if args.max_calls < 1:
        sys.stderr.write("Refusing to run: pass --max-calls, the most fills to pay for.\n")
        return 2
    sys.stdout.write(ceiling(args.max_calls) + "\n")
    outcomes = seed(service, args.max_calls)
    sys.stdout.write(f"Outcomes: {dict(outcomes)}\n")
    left = fills_left(repository.get_pool(ItemUse.PRACTICE).items, args.per_cell)
    sys.stdout.write(f"Fills still left: {left}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
