"""Composition root: builds AWS clients, adapters and the HTTP app from validated settings."""

import secrets
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

import boto3
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from botocore.config import Config
from botocore.model import StringShape

from phishai.adapters.audio import PollyAudioStore
from phishai.adapters.bedrock import BedrockMessageAnalyzer, BedrockModel, BedrockScenarioGenerator
from phishai.adapters.dynamodb import DynamoRepository
from phishai.api.app import create_app
from phishai.service import TrainingService
from phishai.settings import ConfigurationError, Settings

if TYPE_CHECKING:
    from mypy_boto3_polly import PollyClient
    from mypy_boto3_polly.literals import VoiceIdType

AWS_CONFIG = Config(
    retries={"mode": "standard", "max_attempts": 3}, connect_timeout=3, read_timeout=10
)
# API Gateway HTTP APIs end every integration at 30 seconds, so a model read never
# waits longer than that; one retry absorbs throttling and transient errors.
BEDROCK_CONFIG = Config(
    retries={"mode": "standard", "max_attempts": 2}, connect_timeout=3, read_timeout=25
)
S3_CONFIG = Config(
    retries={"mode": "standard", "max_attempts": 3},
    connect_timeout=3,
    read_timeout=10,
    signature_version="s3v4",
)


def _polly_voice(polly: PollyClient, voice_id: str) -> VoiceIdType:
    """Fail at cold start, not on the first request, if the voice id is not a Polly voice."""
    shape = polly.meta.service_model.shape_for("VoiceId")
    if not isinstance(shape, StringShape) or voice_id not in shape.enum:
        raise ConfigurationError("invalid environment variables: POLLY_VOICE_ID")
    return cast("VoiceIdType", voice_id)


def build_service(settings: Settings) -> TrainingService:
    model = BedrockModel(
        boto3.client("bedrock-runtime", config=BEDROCK_CONFIG),
        model_id=settings.bedrock_model_id,
        guardrail_id=settings.bedrock_guardrail_id,
        guardrail_version=settings.bedrock_guardrail_version,
        max_tokens=settings.bedrock_max_tokens,
    )
    polly = boto3.client("polly", config=AWS_CONFIG)
    audio = PollyAudioStore(
        polly,
        boto3.client("s3", config=S3_CONFIG),
        bucket=settings.audio_bucket,
        voice_id=_polly_voice(polly, settings.polly_voice_id),
        engine=settings.polly_engine,
        url_ttl_seconds=settings.audio_url_ttl_seconds,
    )
    return TrainingService(
        repository=DynamoRepository(
            boto3.client("dynamodb", config=AWS_CONFIG), settings.table_name
        ),
        generator=BedrockScenarioGenerator(model),
        analyzer=BedrockMessageAnalyzer(model),
        audio=audio,
        daily_quota=settings.daily_quota,
        clock=lambda: datetime.now(UTC),
        rng=secrets.SystemRandom(),
        new_id=lambda: str(uuid.uuid4()),
    )


def build_app(settings: Settings) -> APIGatewayHttpResolver:
    return create_app(build_service(settings))
