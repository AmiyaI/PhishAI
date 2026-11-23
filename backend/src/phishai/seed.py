"""Make the DynamoDB demo pool match the pool shipped in this package.

Usage: uv run python -m phishai.seed --table <table name>
Safe to run repeatedly: scenarios are upserted and ones no longer shipped are removed.
"""

import argparse
import logging
from collections.abc import Sequence
from dataclasses import dataclass

import boto3

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.domain.models import Scenario, ScenarioType

log = logging.getLogger("phishai.seed")


@dataclass(frozen=True, slots=True)
class SeedReport:
    written: int
    deleted: int


def sync_demo_pool(repo: DynamoRepository, pool: Sequence[Scenario]) -> SeedReport:
    deleted = 0
    for scenario_type in ScenarioType:
        shipped = {s.id for s in pool if s.type is scenario_type}
        for stale in sorted(repo.demo_ids(scenario_type) - shipped):
            repo.delete_demo(scenario_type, stale)
            deleted += 1
    for scenario in pool:
        repo.put_demo(scenario)
    return SeedReport(written=len(pool), deleted=deleted)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", required=True, help="DynamoDB table name")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    repo = DynamoRepository(boto3.client("dynamodb"), args.table)
    report = sync_demo_pool(repo, load_demo_pool())
    log.info("demo pool synced: %d written, %d removed", report.written, report.deleted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
