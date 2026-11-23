import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.domain.models import ScenarioType
from phishai.seed import main, sync_demo_pool
from tests.conftest import TABLE

POOL = load_demo_pool()


def test_sync_writes_the_pool_and_is_idempotent(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE)
    first = sync_demo_pool(repo, POOL)
    second = sync_demo_pool(repo, POOL)
    assert (first.written, first.deleted) == (15, 0)
    assert (second.written, second.deleted) == (15, 0)
    assert dynamodb.scan(TableName=TABLE)["Count"] == 15


def test_sync_removes_scenarios_no_longer_shipped(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE)
    sync_demo_pool(repo, POOL)
    kept = tuple(s for s in POOL if s.id != "demo-web-05")
    report = sync_demo_pool(repo, kept)
    assert report.deleted == 1
    assert "demo-web-05" not in repo.demo_ids(ScenarioType.WEB)


def test_main_seeds_the_named_table(dynamodb: DynamoDBClient) -> None:
    assert main(["--table", TABLE]) == 0
    assert dynamodb.scan(TableName=TABLE)["Count"] == 15


def test_main_requires_a_table() -> None:
    with pytest.raises(SystemExit):
        main([])
