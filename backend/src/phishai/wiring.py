"""Composition root: builds AWS clients, adapters and the HTTP app from validated settings."""

import secrets
import time
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, NamedTuple, cast

import boto3
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from botocore.config import Config
from botocore.model import StringShape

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
from phishai.domain.quota import TeamShare
from phishai.progression_service import ProgressionService
from phishai.quota_gate import QuotaGate, TeamQuotas
from phishai.service import TrainingService
from phishai.settings import ConfigurationError, Settings
from phishai.team_service import TeamService, new_secret
from phishai.waitlist_service import WaitlistService

if TYPE_CHECKING:
    from mypy_boto3_polly import PollyClient
    from mypy_boto3_polly.literals import VoiceIdType

# Time budget. The function times out at 29 seconds and API Gateway HTTP APIs end every
# integration at 30. A paid upstream call (Bedrock Converse or Polly SynthesizeSpeech) is
# made exactly once: neither is idempotent, and both bill a request they processed even when
# the answer never arrives, so botocore's standard retry of a read timeout (an
# HTTPClientError) would pay twice for one counted quota unit and double the spend ceiling.
# The one attempt gets the whole budget, connect plus read, 24 of 25 seconds. That leaves
# time for the DynamoDB and S3 calls around it. A throttled or failed call is a 502 the
# client may retry, which counts again. botocore's `max_attempts` counts retries only (it
# becomes total_max_attempts = max_attempts + 1), so attempts are set with
# `total_max_attempts`.
UPSTREAM_BUDGET_SECONDS = 25
UPSTREAM_MAX_ATTEMPTS = 1
UPSTREAM_CONNECT_TIMEOUT = 2
UPSTREAM_READ_TIMEOUT = 22
# Scenario generation may regenerate output that validation rejected, once. That second
# call is just as paid and just as unsafe to resend, so it also makes a single attempt,
# through its own client with a shorter read timeout: its worst case is one connect plus
# one read, 2 + 10 = 12 seconds, and it only starts while the time since the first call
# began leaves room for that worst case inside the same budget, (25 - 12) = 13 seconds. A
# measured call takes about 3, so a regeneration normally fits; after a slow first call it
# is skipped and the request fails as it would have without one. Either way the model calls
# of one request end within UPSTREAM_BUDGET_SECONDS.
REGENERATION_MAX_ATTEMPTS = 1
REGENERATION_READ_TIMEOUT = 10
REGENERATION_WORST_CASE_SECONDS = (
    UPSTREAM_CONNECT_TIMEOUT + REGENERATION_READ_TIMEOUT
) * REGENERATION_MAX_ATTEMPTS
REGENERATION_LATEST_START_SECONDS = UPSTREAM_BUDGET_SECONDS - REGENERATION_WORST_CASE_SECONDS
# How long a presigned audio URL stays valid.
AUDIO_URL_TTL_SECONDS = 300

UPSTREAM_CONFIG = Config(
    retries={"mode": "standard", "total_max_attempts": UPSTREAM_MAX_ATTEMPTS},
    connect_timeout=UPSTREAM_CONNECT_TIMEOUT,
    read_timeout=UPSTREAM_READ_TIMEOUT,
)
REGENERATION_CONFIG = Config(
    retries={"mode": "standard", "total_max_attempts": REGENERATION_MAX_ATTEMPTS},
    connect_timeout=UPSTREAM_CONNECT_TIMEOUT,
    read_timeout=REGENERATION_READ_TIMEOUT,
)
AWS_CONFIG = Config(
    retries={"mode": "standard", "total_max_attempts": 3}, connect_timeout=2, read_timeout=5
)
# Presigned audio URLs must use the bucket's regional virtual hosted origin
# (https://<bucket>.s3.<region>.amazonaws.com), the one origin the site's media-src allows
# (Terraform output audio_media_origins, infra/function-contract.json). Without these two
# settings boto3 presigns for the global s3.amazonaws.com endpoint.
S3_CONFIG = Config(
    retries={"mode": "standard", "total_max_attempts": 3},
    connect_timeout=2,
    read_timeout=5,
    signature_version="s3v4",
    s3={"addressing_style": "virtual", "us_east_1_regional_endpoint": "regional"},
)


def _polly_voice(polly: PollyClient, voice_id: str) -> VoiceIdType:
    """Fail at cold start, not on the first request, if the voice id is not a Polly voice."""
    shape = polly.meta.service_model.shape_for("VoiceId")
    if not isinstance(shape, StringShape) or voice_id not in shape.enum:
        raise ConfigurationError("invalid environment variables: POLLY_VOICE_ID")
    return cast("VoiceIdType", voice_id)


def _model(settings: Settings, config: Config) -> BedrockModel:
    return BedrockModel(
        boto3.client("bedrock-runtime", config=config),
        model_id=settings.model_id,
        guardrail_id=settings.guardrail_id,
        guardrail_version=settings.guardrail_version,
    )


def scenario_generator(
    model: BedrockModel, regeneration_model: BedrockModel
) -> BedrockScenarioGenerator:
    return BedrockScenarioGenerator(
        model, Regeneration(regeneration_model, REGENERATION_LATEST_START_SECONDS)
    )


class Services(NamedTuple):
    training: TrainingService
    progression: ProgressionService
    waitlist: WaitlistService
    teams: TeamService | None  # None while team mode is off


def build_services(settings: Settings) -> Services:
    model = _model(settings, UPSTREAM_CONFIG)
    polly = boto3.client("polly", config=UPSTREAM_CONFIG)
    audio = PollyAudioStore(
        polly,
        boto3.client("s3", config=S3_CONFIG),
        bucket=settings.audio_bucket,
        voice_id=_polly_voice(polly, settings.polly_voice_id),
        engine=settings.polly_engine,
        url_ttl_seconds=AUDIO_URL_TTL_SECONDS,
    )
    dynamodb = boto3.client("dynamodb", config=AWS_CONFIG)
    repository = DynamoRepository(dynamodb, settings.table_name)
    # Team mode's store and quota share exist only while it is on: otherwise nothing looks
    # for a team, and every request makes the calls it made before teams existed.
    team = settings.team
    team_store = DynamoTeamStore(dynamodb, settings.table_name) if team else None
    team_quotas = (
        TeamQuotas(team_store, TeamShare(team.daily_quota_percent)) if team and team_store else None
    )
    generator = scenario_generator(model, _model(settings, REGENERATION_CONFIG))
    clock = lambda: datetime.now(UTC)  # noqa: E731 - one clock shared by every service
    rng = secrets.SystemRandom()
    progression = ProgressionService(
        store=repository,
        generator=generator,
        quota=QuotaGate(repository, settings.quota_policy(), clock, team_quotas),
        clock=clock,
        rng=rng,
        new_id=lambda: str(uuid.uuid4()),
        sleep=time.sleep,
        audio=audio,
        filler_daily_quota=settings.pool_filler_daily_quota,
        teams=team_store,
    )
    training = TrainingService(
        demo=DemoPool(load_demo_pool()),
        repository=repository,
        generator=generator,
        analyzer=BedrockMessageAnalyzer(model),
        audio=audio,
        quotas=settings.quota_policy(),
        progression=progression,
        clock=clock,
        rng=rng,
        new_id=lambda: str(uuid.uuid4()),
        sleep=time.sleep,
        team_quotas=team_quotas,
    )
    teams = (
        TeamService(
            store=team_store,
            clock=clock,
            rng=rng,
            new_id=lambda: str(uuid.uuid4()),
            new_secret=new_secret,
            sleep=time.sleep,
            seat_limit=team.seat_limit,
        )
        if team and team_store
        else None
    )
    waitlist = WaitlistService(
        store=repository,
        quota=QuotaGate(repository, settings.quota_policy(), clock),
        clock=clock,
        mode=settings.signup_mode,
        max_entries=settings.waitlist_max_entries,
        network_key=settings.network_key(),
    )
    return Services(training, progression, waitlist, teams)


def build_app(settings: Settings) -> APIGatewayHttpResolver:
    return create_app(*build_services(settings))
