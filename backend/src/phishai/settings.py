"""Configuration, read once from the environment and validated at cold start.

The variable names are shared with the infrastructure (infra/lambda.tf) and must match it.
"""

from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
DailyLimit = Annotated[int, Field(ge=1, le=1_000_000)]


class ConfigurationError(RuntimeError):
    """Configuration is missing or invalid. Raised at import so the function never serves."""


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", validate_by_alias=True)

    table_name: Name = Field(alias="TABLE_NAME")
    audio_bucket: Name = Field(alias="AUDIO_BUCKET")
    model_id: Name = Field(alias="MODEL_ID")
    guardrail_id: Name = Field(alias="GUARDRAIL_ID")
    guardrail_version: Annotated[str, Field(pattern=r"^(DRAFT|[1-9][0-9]*)$")] = Field(
        alias="GUARDRAIL_VERSION"
    )
    polly_voice_id: Name = Field(alias="POLLY_VOICE_ID")
    polly_engine: Literal["generative", "neural", "long-form", "standard"] = Field(
        alias="POLLY_ENGINE"
    )
    user_daily_quota: DailyLimit = Field(alias="USER_DAILY_QUOTA")
    global_daily_quota: DailyLimit = Field(alias="GLOBAL_DAILY_QUOTA")
    user_daily_audio_quota: DailyLimit = Field(alias="USER_DAILY_AUDIO_QUOTA")
    global_daily_audio_quota: DailyLimit = Field(alias="GLOBAL_DAILY_AUDIO_QUOTA")
    user_daily_pool_quota: DailyLimit = Field(alias="USER_DAILY_POOL_QUOTA")
    global_daily_pool_quota: DailyLimit = Field(alias="GLOBAL_DAILY_POOL_QUOTA")
    # Practice items the scheduled filler keeps in every cell (class, channel and tier).
    pool_stock_per_cell: Annotated[int, Field(ge=1, le=100)] = Field(alias="POOL_STOCK_PER_CELL")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(alias="LOG_LEVEL")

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

    def quota_policy(self) -> QuotaPolicy:
        return QuotaPolicy(
            {
                QuotaKind.MODEL: QuotaLimits(
                    per_user=self.user_daily_quota, global_=self.global_daily_quota
                ),
                QuotaKind.AUDIO: QuotaLimits(
                    per_user=self.user_daily_audio_quota, global_=self.global_daily_audio_quota
                ),
                QuotaKind.POOL: QuotaLimits(
                    per_user=self.user_daily_pool_quota, global_=self.global_daily_pool_quota
                ),
            }
        )
