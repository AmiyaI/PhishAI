"""Configuration, read once from the environment and validated at cold start."""

from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ConfigurationError(RuntimeError):
    """Configuration is missing or invalid. Raised at import so the function never serves."""


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", validate_by_alias=True)

    table_name: Name = Field(alias="TABLE_NAME")
    audio_bucket: Name = Field(alias="AUDIO_BUCKET")
    bedrock_model_id: Name = Field(alias="BEDROCK_MODEL_ID")
    bedrock_guardrail_id: Name = Field(alias="BEDROCK_GUARDRAIL_ID")
    bedrock_guardrail_version: Annotated[str, Field(pattern=r"^(DRAFT|[1-9][0-9]*)$")] = Field(
        alias="BEDROCK_GUARDRAIL_VERSION"
    )
    bedrock_max_tokens: Annotated[int, Field(ge=256, le=16384)] = Field(alias="BEDROCK_MAX_TOKENS")
    polly_voice_id: Name = Field(alias="POLLY_VOICE_ID")
    polly_engine: Literal["generative", "neural", "long-form", "standard"] = Field(
        alias="POLLY_ENGINE"
    )
    daily_quota: Annotated[int, Field(ge=1, le=10_000)] = Field(alias="DAILY_QUOTA")
    audio_url_ttl_seconds: Annotated[int, Field(ge=60, le=3600)] = Field(
        alias="AUDIO_URL_TTL_SECONDS"
    )

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Self:
        names = [field.alias for field in cls.model_fields.values() if field.alias]
        missing = sorted(n for n in names if not environ.get(n, "").strip())
        if missing:
            raise ConfigurationError(f"missing environment variables: {', '.join(missing)}")
        try:
            return cls.model_validate({n: environ[n] for n in names})
        except ValidationError as error:
            invalid = sorted({str(e["loc"][0]) for e in error.errors()})
            raise ConfigurationError(
                f"invalid environment variables: {', '.join(invalid)}"
            ) from None
