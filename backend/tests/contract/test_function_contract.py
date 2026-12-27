"""The backend and infra/function-contract.json agree.

That file is what the infrastructure provides to the function: its environment, the table
keys and TTL attribute, the IAM actions it grants, the audio URL origin the site's
Content-Security-Policy allows and the log record its alarm counts. infra/tests/
security.tftest.hcl asserts the Terraform against the same file, so a renamed variable,
key format or AWS call fails a test on one side instead of at the first cold start.
"""

import ast
import json
import tomllib
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import boto3
import pytest
from pydantic import BaseModel

import phishai
from phishai.adapters.audio import PollyAudioStore, audio_key
from phishai.adapters.bedrock import UPSTREAM_MODEL_FAILURE
from phishai.adapters.dynamodb import (
    PARTITION_KEY,
    SORT_KEY,
    TTL_ATTRIBUTE,
    WAITLIST_COUNT_SK,
    WAITLIST_DISCARDED_SK,
    WAITLIST_PK,
    audio_claim_sort_key,
    quota_sort_key,
    team_pk,
    team_pointer_pk,
    waitlist_entry_sort_key,
)
from phishai.domain.progression.items import ItemUse
from phishai.domain.quota import QuotaKind
from phishai.ports import pool_audio_owner
from phishai.progression_service import POOL_ITEMS_UNVERIFIED
from phishai.settings import ConfigurationError, Settings, TeamSettings
from phishai.waitlist_service import (
    WAITLIST_COUNT_UNREADABLE,
    WAITLIST_DAILY_LIMIT_REACHED,
    WAITLIST_NEAR_CAPACITY,
)
from phishai.wiring import S3_CONFIG
from tests.conftest import REGION
from tests.unit.test_settings import VALID

BACKEND = Path(__file__).resolve().parents[2]
CONTRACT_PATH = BACKEND.parent / "infra" / "function-contract.json"
SOURCE = Path(phishai.__file__).resolve().parent

# Which attribute of which adapter holds which boto3 client.
CLIENT_ATTRIBUTES = {
    ("DynamoTable", "_client"): "dynamodb",
    ("DynamoRepository", "_client"): "dynamodb",
    ("DynamoTeamStore", "_client"): "dynamodb",
    ("PollyAudioStore", "_s3"): "s3",
    ("PollyAudioStore", "_polly"): "polly",
    ("BedrockModel", "_client"): "bedrock-runtime",
}
# The IAM actions each client call needs. HeadObject needs s3:ListBucket as well, so that a
# missing clip is a 404 rather than a 403 (the "not cached" signal). Converse with a
# guardrailConfig is authorized as InvokeModel plus ApplyGuardrail.
IAM_ACTIONS: dict[tuple[str, str], frozenset[str]] = {
    ("dynamodb", "get_item"): frozenset({"dynamodb:GetItem"}),
    ("dynamodb", "put_item"): frozenset({"dynamodb:PutItem"}),
    ("dynamodb", "update_item"): frozenset({"dynamodb:UpdateItem"}),
    ("s3", "head_object"): frozenset({"s3:GetObject", "s3:ListBucket"}),
    ("s3", "put_object"): frozenset({"s3:PutObject"}),
    ("polly", "synthesize_speech"): frozenset({"polly:SynthesizeSpeech"}),
    ("bedrock-runtime", "converse"): frozenset({"bedrock:InvokeModel", "bedrock:ApplyGuardrail"}),
}
# TransactWriteItems is authorized per item, by the action each item performs.
TRANSACTION_ITEM_ACTIONS = {
    "Put": "dynamodb:PutItem",
    "Update": "dynamodb:UpdateItem",
    "Delete": "dynamodb:DeleteItem",
    "ConditionCheck": "dynamodb:ConditionCheckItem",
}
# A presigned URL is authorized as the operation it names.
PRESIGNED_ACTIONS = {"get_object": "s3:GetObject", "put_object": "s3:PutObject"}


@cache
def contract() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(CONTRACT_PATH.read_text())
    return loaded


def _adapter_trees() -> list[ast.Module]:
    return [ast.parse(path.read_text()) for path in sorted((SOURCE / "adapters").glob("*.py"))]


def _client_calls() -> list[tuple[str, str, ast.Call]]:
    """(service, method, call node) for every call on an adapter's boto3 client."""
    found: list[tuple[str, str, ast.Call]] = []
    for tree in _adapter_trees():
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for call in (n for n in ast.walk(cls) if isinstance(n, ast.Call)):
                func = call.func
                if not (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Attribute)
                    and isinstance(func.value.value, ast.Name)
                    and func.value.value.id == "self"
                ):
                    continue
                service = CLIENT_ATTRIBUTES.get((cls.name, func.value.attr))
                if service is not None:
                    found.append((service, func.attr, call))
    return found


def _required_actions() -> set[str]:
    actions: set[str] = set()
    for service, method, call in _client_calls():
        if method == "transact_write_items":
            items = {
                key.value
                for tree in _adapter_trees()
                for node in ast.walk(tree)
                if isinstance(node, ast.Dict)
                for key in node.keys
                if isinstance(key, ast.Constant) and key.value in TRANSACTION_ITEM_ACTIONS
            }
            assert items, "transact_write_items is called but no transaction item was found"
            actions |= {TRANSACTION_ITEM_ACTIONS[item] for item in items}
        elif method == "generate_presigned_url":
            target = call.args[0]
            assert isinstance(target, ast.Constant), "presign a literal operation name"
            assert isinstance(target.value, str)
            actions.add(PRESIGNED_ACTIONS[target.value])
        else:
            assert (service, method) in IAM_ACTIONS, (
                f"{service}.{method} is new: add its IAM actions here, to "
                "infra/function-contract.json and to the Terraform"
            )
            actions |= IAM_ACTIONS[(service, method)]
    return actions


def test_settings_read_exactly_the_environment_the_function_is_given() -> None:
    aliases = [field.alias for field in Settings.model_fields.values()]
    assert sorted(a for a in aliases if a) == sorted(contract()["environment"])


def test_team_mode_reads_exactly_its_own_variables_within_its_bounds() -> None:
    team = contract()["teamMode"]
    fields = {f.alias: f for f in TeamSettings.model_fields.values()}
    assert sorted(str(a) for a in fields) == sorted(team["environment"])
    assert not set(team["environment"]) & set(contract()["environment"])
    assert {a for a, f in fields.items() if f.annotation is int} == set(team["bounds"])
    for name, bound in team["bounds"].items():
        assert _bounds(name, TeamSettings) == (bound["minimum"], bound["maximum"]), name


def test_function_handler_runtime_and_architecture() -> None:
    function = contract()["function"]
    module, _, name = function["handler"].rpartition(".")
    path = SOURCE.parent / Path(*module.split(".")).with_suffix(".py")
    tree = ast.parse(path.read_text())
    assert name in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    version = function["runtime"].removeprefix("python")
    major, minor = version.split(".")
    assert project["requires-python"] == f">={version},<{major}.{int(minor) + 1}"
    assert function["architecture"] == "arm64"  # the package is built for manylinux aarch64
    build_script = (BACKEND / "scripts/build_lambda.sh").read_text()
    assert 'PLATFORMS=("manylinux_2_28_aarch64" ' in build_script


def test_table_keys_and_ttl_attribute() -> None:
    table = contract()["table"]
    assert (table["partitionKey"], table["sortKey"]) == (PARTITION_KEY, SORT_KEY)
    assert table["ttlAttribute"] == TTL_ATTRIBUTE


def test_quota_kinds_and_sort_key_format() -> None:
    table = contract()["table"]
    assert sorted(table["quotaKinds"]) == sorted(k.value for k in QuotaKind)
    for kind in QuotaKind:
        template = table["quotaSortKey"].replace("<kind>", kind.value)
        assert quota_sort_key(kind, "2026-11-23") == template.replace("<yyyy-mm-dd>", "2026-11-23")


def test_audio_claim_sort_key_format() -> None:
    template = contract()["table"]["audioClaimSortKey"]
    assert audio_claim_sort_key("abc-123") == template.replace("<scenarioId>", "abc-123")


def test_every_aws_call_is_a_real_operation() -> None:
    calls = _client_calls()
    assert {service for service, _, _ in calls} == set(CLIENT_ATTRIBUTES.values())
    for service, method, _ in calls:
        client = boto3.client(service, region_name=REGION)  # type: ignore[call-overload]
        assert method == "generate_presigned_url" or method in client.meta.method_to_api_mapping


def test_the_wiring_creates_only_the_clients_the_adapters_use() -> None:
    tree = ast.parse((SOURCE / "wiring.py").read_text())
    created = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "client"
        and isinstance(node.args[0], ast.Constant)
    }
    assert created == set(CLIENT_ATTRIBUTES.values())


def test_the_aws_calls_need_exactly_the_granted_actions() -> None:
    """Every action the code needs is granted, and nothing is granted that it does not use."""
    permissions = contract()["permissions"]
    granted = {
        action
        for name, actions in permissions.items()
        if not name.endswith("ObjectPrefix")
        for action in actions
    }
    assert _required_actions() == granted


def test_audio_objects_live_under_the_granted_prefixes() -> None:
    permissions = contract()["permissions"]
    assert audio_key("user-1", "scenario-1").startswith(permissions["audioObjectPrefix"])
    pool = audio_key(pool_audio_owner(ItemUse.PRACTICE), "item-1")
    assert pool.startswith(permissions["poolAudioObjectPrefix"])


@pytest.mark.parametrize("region", [REGION, "eu-west-1"])
def test_presigned_audio_urls_have_the_origin_the_site_allows(aws: None, region: str) -> None:
    bucket = "phishai-prod-audio-111122223333"
    store = PollyAudioStore(
        boto3.client("polly", region_name=region),
        boto3.client("s3", region_name=region, config=S3_CONFIG),
        bucket=bucket,
        voice_id="Ruth",
        engine="generative",
        url_ttl_seconds=300,
    )
    template = contract()["audioUrlOrigin"].replace("<AUDIO_BUCKET>", bucket)
    origin = template.replace("<AWS_REGION>", region)
    parts = urlsplit(store.presign("user-1", "scenario-1"))
    assert f"{parts.scheme}://{parts.netloc}" == origin


def test_the_upstream_model_failure_record_is_the_one_the_alarm_counts() -> None:
    assert contract()["logMetrics"]["upstreamModelFailure"]["message"] == UPSTREAM_MODEL_FAILURE


def test_the_waitlist_near_capacity_records_are_the_ones_the_alarm_counts() -> None:
    """Near capacity, and a count that could not be read after a decided join (nearness
    unknown): the alarm counts both (review round four)."""
    metric = contract()["logMetrics"]["waitlistNearCapacity"]
    assert metric["message"] == WAITLIST_NEAR_CAPACITY
    assert metric["unknownCountMessage"] == WAITLIST_COUNT_UNREADABLE


def test_the_waitlist_daily_limit_record_is_the_one_the_alarm_counts() -> None:
    metric = contract()["logMetrics"]["waitlistDailyLimitReached"]
    assert metric["message"] == WAITLIST_DAILY_LIMIT_REACHED


def test_waitlist_keys_are_the_ones_the_operator_script_reads() -> None:
    table = contract()["table"]
    assert table["waitlistPartitionKey"] == WAITLIST_PK
    assert table["waitlistCountSortKey"] == WAITLIST_COUNT_SK
    assert table["waitlistDiscardedSortKey"] == WAITLIST_DISCARDED_SK
    template = table["waitlistEntrySortKey"]
    assert waitlist_entry_sort_key("ada@example.com") == template.replace(
        "<email>", "ada@example.com"
    )


def test_team_keys_are_the_documented_ones() -> None:
    table = contract()["table"]
    assert team_pk("abc") == table["teamPartitionKey"].replace("<teamId>", "abc")
    assert team_pointer_pk("abc") == table["teamPointerPartitionKey"].replace("<sub>", "abc")


def test_the_pool_items_without_a_company_record_is_the_one_the_alarm_counts() -> None:
    metric = contract()["logMetrics"]["poolItemsUnverified"]
    assert metric["message"] == POOL_ITEMS_UNVERIFIED


# The values the function accepts, stated once in function-contract.json (settings), which
# Terraform enforces before it plans (infra/lambda.tf). Codex's review of the waitlist:
# Terraform accepted waitlist_global_daily_quota = 1000001, which stopped the function at
# cold start on every route.


def _bounds(name: str, model: type[BaseModel] = Settings) -> tuple[int, int]:
    field = next(f for f in model.model_fields.values() if f.alias == name)
    low = next(m.ge for m in field.metadata if hasattr(m, "ge"))
    high = next(m.le for m in field.metadata if hasattr(m, "le"))
    return low, high


def test_every_bounded_setting_has_exactly_the_contract_s_bounds() -> None:
    bounds = contract()["settings"]["bounds"]
    for name, bound in bounds.items():
        assert _bounds(name) == (bound["minimum"], bound["maximum"]), name
    # Every integer setting is bounded there.
    integers = {f.alias for f in Settings.model_fields.values() if f.annotation is int}
    assert integers == set(bounds)


def test_every_choice_setting_has_exactly_the_contract_s_choices() -> None:
    choices = contract()["settings"]["choices"]
    for name, allowed in choices.items():
        field = next(f for f in Settings.model_fields.values() if f.alias == name)
        values = getattr(field.annotation, "__args__", None) or [m.value for m in field.annotation]  # type: ignore[union-attr]
        assert sorted(values) == sorted(allowed), name


@pytest.mark.parametrize(
    "rule",
    [tuple(r) for r in json.loads(CONTRACT_PATH.read_text())["settings"]["atMost"]],
    ids=lambda r: f"{r[0]}<={r[1]}",
)
def test_every_at_most_rule_is_the_function_s(rule: tuple[str, str]) -> None:
    low, high = rule
    env = {**VALID, low: "10", high: "10"}
    if low == "WAITLIST_IP_DAILY_QUOTA":
        env["WAITLIST_GLOBAL_DAILY_QUOTA"] = "10"
    Settings.from_env(env)
    with pytest.raises(ConfigurationError, match=f"{low} must not exceed {high}"):
        Settings.from_env({**env, low: "11"})


def test_every_sum_rule_is_the_function_s() -> None:
    for rule in contract()["settings"]["sumAtMost"]:
        first, second = rule["terms"]
        env = {**VALID, first: "6", second: "6", rule["limit"]: "12"}
        Settings.from_env(env)
        with pytest.raises(ConfigurationError, match=f"{first} plus {second} must not exceed"):
            Settings.from_env({**env, rule["limit"]: "11"})


def test_the_internal_tasks_are_the_ones_the_scheduled_rules_send() -> None:
    """infra/scheduler.tf builds each rule's input from internalTasks. Read from the source:
    importing the handler would validate a configuration this test does not have."""
    tree = ast.parse((SOURCE / "handler.py").read_text())
    constants = {
        target.id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    assert contract()["internalTasks"] == {
        "stockPracticePool": constants["STOCK_POOL_TASK"],
        "healthCheck": constants["HEALTH_CHECK_TASK"],
    }
