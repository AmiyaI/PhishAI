"""Drive the real HTTP app with API Gateway HTTP API v2 events, backed by moto and Stubber."""

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from random import Random
from typing import TYPE_CHECKING, Any

import boto3
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.audio import PollyAudioStore
from phishai.adapters.bedrock import (
    BedrockMessageAnalyzer,
    BedrockModel,
    BedrockScenarioGenerator,
    Regeneration,
)
from phishai.adapters.dynamodb import DynamoRepository
from phishai.adapters.teams import DynamoTeamStore
from phishai.api.app import create_app
from phishai.domain.demo import DemoPool, load_demo_pool
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy, TeamShare
from phishai.domain.waitlist import SignupMode
from phishai.progression_service import ProgressionService
from phishai.quota_gate import QuotaGate, TeamQuotas
from phishai.service import TrainingService
from phishai.team_service import TeamService
from phishai.waitlist_service import WaitlistService
from phishai.wiring import REGENERATION_LATEST_START_SECONDS, S3_CONFIG
from tests.bedrock_stubs import GUARDRAIL_ID, GUARDRAIL_VERSION, MODEL_ID, bedrock_client
from tests.conftest import BUCKET, NETWORK_KEY, REGION, TABLE
from tests.contract.openapi import operations, validate_response

if TYPE_CHECKING:
    from _typeshed import SupportsLenAndGetItem

USER = "6f1c2d3e-4b5a-4c7d-8e9f-0a1b2c3d4e5f"
OTHER_USER = "6f1c2d3e-4b5a-4c7d-8e9f-000000000000"
NOW = datetime(2026, 11, 23, 22, 0, tzinfo=UTC)
USER_MODEL_QUOTA = 3
GLOBAL_MODEL_QUOTA = 5
USER_AUDIO_QUOTA = 2
GLOBAL_AUDIO_QUOTA = 3
USER_POOL_QUOTA = 3
GLOBAL_POOL_QUOTA = 4
# The filler's own cap: with a learner's 3 it fits the global 4.
FILLER_DAILY_QUOTA = 1
# The waitlist: requests per network and for everyone per UTC day, and the list's size.
WAITLIST_IP_QUOTA = 3
WAITLIST_GLOBAL_QUOTA = 6
WAITLIST_MAX_ENTRIES = 4
SOURCE_IP = "203.0.113.7"
QUOTAS = QuotaPolicy(
    {
        QuotaKind.MODEL: QuotaLimits(per_user=USER_MODEL_QUOTA, global_=GLOBAL_MODEL_QUOTA),
        QuotaKind.AUDIO: QuotaLimits(per_user=USER_AUDIO_QUOTA, global_=GLOBAL_AUDIO_QUOTA),
        QuotaKind.POOL: QuotaLimits(per_user=USER_POOL_QUOTA, global_=GLOBAL_POOL_QUOTA),
        QuotaKind.WAITLIST: QuotaLimits(per_user=WAITLIST_IP_QUOTA, global_=WAITLIST_GLOBAL_QUOTA),
    }
)
URL_TTL = 300
# Team mode, where a test turns it on: the seats of a team and its share of each global
# daily limit (of 5 model calls, 3: a person's own limit is the least a team ever gets).
TEAM_SEATS = 7
TEAM_QUOTA_PERCENT = 60
# Every (operationId, status) that Api.call has seen in this test session.
OBSERVED: set[tuple[str, int]] = set()


@dataclass(frozen=True)
class FakeLambdaContext:
    function_name: str = "phishai-api"
    function_version: str = "$LATEST"
    memory_limit_in_mb: int = 512
    invoked_function_arn: str = "arn:aws:lambda:us-east-1:123456789012:function:phishai-api"
    aws_request_id: str = "11111111-2222-4333-8444-555555555555"


@dataclass(frozen=True)
class ApiResponse:
    status: int
    headers: dict[str, str]
    body: Any

    @property
    def content_type(self) -> str:
        return self.headers.get("Content-Type", "")


def http_event(
    method: str,
    path: str,
    *,
    body: str | None = None,
    base64_encoded: bool = False,
    query: dict[str, str] | None = None,
    user_id: str | None = None,
    source_ip: str = SOURCE_IP,
) -> dict[str, Any]:
    """An HTTP API v2 event. With base64_encoded, body is already the base64 text."""
    context: dict[str, Any] = {
        "accountId": "123456789012",
        "apiId": "api1234",
        "domainName": "api.phishai.example",
        "domainPrefix": "api",
        "http": {
            "method": method,
            "path": path,
            "protocol": "HTTP/1.1",
            "sourceIp": source_ip,
            "userAgent": "pytest",
        },
        "requestId": "req-abc123",
        "routeKey": f"{method} {path}",
        "stage": "$default",
        "time": "23/Nov/2026:22:00:00 +0000",
        "timeEpoch": 1795471200000,
    }
    if user_id is not None:
        context["authorizer"] = {"jwt": {"claims": {"sub": user_id}, "scopes": None}}
    query_string = "&".join(f"{k}={v}" for k, v in (query or {}).items())
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "rawQueryString": query_string,
        "headers": {"content-type": "application/json", "host": "api.phishai.example"},
        "queryStringParameters": query,
        "requestContext": context,
        "body": body,
        "isBase64Encoded": base64_encoded,
    }


HARNESS_SEED = 20261126


def invoke(app: APIGatewayHttpResolver, event: dict[str, Any]) -> ApiResponse:
    raw = app.resolve(event, FakeLambdaContext())  # type: ignore[arg-type]
    headers = raw.get("headers") or {}
    body = json.loads(raw["body"]) if raw.get("body") else None
    return ApiResponse(status=raw["statusCode"], headers=headers, body=body)


class AlwaysPhishing(Random):
    """Every plan asks for phishing and takes the first choice: the first organization.
    Seeded, so the rest (a round's channels and coins, its order) is the same on every
    run: unseeded, a test that needs both kinds in a round failed one run in 128, when the
    coins gave it one kind only."""

    def __init__(self) -> None:
        super().__init__(HARNESS_SEED)

    def random(self) -> float:
        return 0.0

    def choice[T](self, seq: SupportsLenAndGetItem[T]) -> T:
        return seq[0]


@dataclass
class Api:
    app: APIGatewayHttpResolver
    bedrock: Stubber
    polly: Stubber
    dynamodb: DynamoDBClient
    bedrock_calls: list[dict[str, Any]]
    clock: list[datetime]
    progression: ProgressionService  # for the scheduled filler, which is not an HTTP route

    def call(
        self,
        operation_id: str,
        *,
        user: str | None = USER,
        json_body: object = None,
        raw_body: str | None = None,
        binary_body: bytes | None = None,
        query: dict[str, str] | None = None,
        source_ip: str = SOURCE_IP,
        **path_params: str,
    ) -> ApiResponse:
        """Invoke an operation by its contract id and check the response against the contract.

        binary_body is sent the way API Gateway forwards a non text payload: base64 encoded,
        with isBase64Encoded set.
        """
        method, template = operations()[operation_id]
        path = template.format(**path_params)
        body = (
            raw_body
            if raw_body is not None
            else (None if json_body is None else json.dumps(json_body))
        )
        if binary_body is not None:
            body = base64.b64encode(binary_body).decode("ascii")
        event = http_event(
            method,
            path,
            body=body,
            base64_encoded=binary_body is not None,
            query=query,
            user_id=user,
            source_ip=source_ip,
        )
        response = invoke(self.app, event)
        validate_response(
            operation_id, response.status, response.content_type, response.body, response.headers
        )
        OBSERVED.add((operation_id, response.status))
        if response.status >= 400:
            assert response.body["requestId"] == "req-abc123"
        return response


def build_api(
    dynamodb: DynamoDBClient,
    signup_mode: SignupMode = SignupMode.WAITLIST,
    *,
    team_mode: bool = False,
) -> Api:
    """The app with real adapters: moto DynamoDB and S3, stubbed Bedrock and Polly. The
    waitlist is open unless signup_mode says sign up is open. Team mode is off, as it is by
    default, unless asked for.

    `Api.clock[0]` is the service's current time; tests move it to cross days or expiry.
    """
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    s3 = boto3.client("s3", region_name=REGION, config=S3_CONFIG)
    s3.create_bucket(Bucket=BUCKET)
    bedrock, bedrock_stub, calls = bedrock_client()
    polly = boto3.client("polly", region_name=REGION)
    polly_stub = Stubber(polly)
    polly_stub.activate()
    model = BedrockModel(bedrock, MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION)
    ids = iter(f"5c0ffee0-0000-4000-8000-{n:012d}" for n in range(1, 1000))
    clock = [NOW]
    generator = BedrockScenarioGenerator(
        model, Regeneration(model, REGENERATION_LATEST_START_SECONDS, monotonic=lambda: 0.0)
    )
    audio = PollyAudioStore(
        polly,
        s3,
        bucket=BUCKET,
        voice_id="Ruth",
        engine="generative",
        url_ttl_seconds=URL_TTL,
    )
    team_store = DynamoTeamStore(dynamodb, TABLE, sleep=lambda _: None) if team_mode else None
    team_quotas = TeamQuotas(team_store, TeamShare(TEAM_QUOTA_PERCENT)) if team_store else None
    secret_numbers = iter(range(1, 1000))
    teams = (
        TeamService(
            store=team_store,
            clock=lambda: clock[0],
            rng=AlwaysPhishing(),
            new_id=lambda: next(ids),
            new_secret=lambda: f"invitation-secret-{next(secret_numbers):025d}",
            sleep=lambda _: None,
            seat_limit=TEAM_SEATS,
        )
        if team_store
        else None
    )
    progression = ProgressionService(
        store=repo,
        generator=generator,
        quota=QuotaGate(repo, QUOTAS, lambda: clock[0], team_quotas),
        clock=lambda: clock[0],
        rng=AlwaysPhishing(),
        new_id=lambda: next(ids),
        sleep=lambda _: None,
        audio=audio,
        filler_daily_quota=FILLER_DAILY_QUOTA,
        teams=team_store,
    )
    service = TrainingService(
        demo=DemoPool(load_demo_pool()),
        repository=repo,
        generator=generator,
        analyzer=BedrockMessageAnalyzer(model, nonce_factory=lambda: "n0nce"),
        audio=audio,
        quotas=QUOTAS,
        progression=progression,
        clock=lambda: clock[0],
        rng=AlwaysPhishing(),
        new_id=lambda: next(ids),
        sleep=lambda _: None,
        team_quotas=team_quotas,
    )
    waitlist = WaitlistService(
        store=repo,
        quota=QuotaGate(repo, QUOTAS, lambda: clock[0]),
        clock=lambda: clock[0],
        mode=signup_mode,
        max_entries=WAITLIST_MAX_ENTRIES,
        network_key=NETWORK_KEY,
    )
    return Api(
        create_app(service, progression, waitlist, teams),
        bedrock_stub,
        polly_stub,
        dynamodb,
        calls,
        clock,
        progression,
    )
