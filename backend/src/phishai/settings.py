"""Configuration, read once from the environment and validated at cold start.

The variable names are shared with the infrastructure (infra/lambda.tf) and must match it.
"""

from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy
from phishai.domain.waitlist import SignupMode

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
    # The scheduled pool filler's own daily cap within the global pool limit (0 when the
    # filler is off). It never takes the room a learner's fills need: see _pool_room.
    pool_filler_daily_quota: Annotated[int, Field(ge=0, le=1_000_000)] = Field(
        alias="POOL_FILLER_DAILY_QUOTA"
    )
    # How the environment takes new accounts (Terraform's signup_mode, which also sets
    # Cognito self sign up and the site build). Required, never defaulted: a function that
    # cannot tell whether sign up is closed refuses to start.
    signup_mode: SignupMode = Field(alias="SIGNUP_MODE")
    waitlist_ip_daily_quota: DailyLimit = Field(alias="WAITLIST_IP_DAILY_QUOTA")
    waitlist_global_daily_quota: DailyLimit = Field(alias="WAITLIST_GLOBAL_DAILY_QUOTA")
    # The most entries the list may ever hold, so a flood cannot grow it without bound.
    waitlist_max_entries: Annotated[int, Field(ge=1, le=1_000_000)] = Field(
        alias="WAITLIST_MAX_ENTRIES"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(alias="LOG_LEVEL")

    @model_validator(mode="after")
    def _pool_room(self) -> Self:
        """One learner can always fill what a first round needs in one day (an item of
        each class for every slot a start needs), and the filler can never use that room:
        its cap plus a learner's limit fits in the global limit."""
        start = 2 * DEFAULT_ROUND_RULES.min_per_class
        if self.user_daily_pool_quota < start:
            raise ValueError(f"USER_DAILY_POOL_QUOTA must be at least {start}")
        if self.pool_filler_daily_quota + self.user_daily_pool_quota > self.global_daily_pool_quota:
            raise ValueError(
                "POOL_FILLER_DAILY_QUOTA plus USER_DAILY_POOL_QUOTA must not exceed"
                " GLOBAL_DAILY_POOL_QUOTA"
            )
        return self

    @model_validator(mode="after")
    def _waitlist_room(self) -> Self:
        if self.waitlist_ip_daily_quota > self.waitlist_global_daily_quota:
            raise ValueError("WAITLIST_IP_DAILY_QUOTA must not exceed WAITLIST_GLOBAL_DAILY_QUOTA")
        return self

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Self:
        names = [field.alias for field in cls.model_fields.values() if field.alias]
        missing = sorted(n for n in names if not environ.get(n, "").strip())
        if missing:
            raise ConfigurationError(f"missing environment variables: {', '.join(missing)}")
        try:
            return cls.model_validate({n: environ[n] for n in names})
        except ValidationError as error:
            errors = error.errors()
            invalid = sorted({str(e["loc"][0]) for e in errors if e["loc"]})
            if invalid:
                raise ConfigurationError(
                    f"invalid environment variables: {', '.join(invalid)}"
                ) from None
            # A rule across variables (_pool_room): its message names them, never a value.
            rules = "; ".join(sorted({str(e["ctx"]["error"]) for e in errors}))
            raise ConfigurationError(f"invalid environment variables: {rules}") from None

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
                QuotaKind.WAITLIST: QuotaLimits(
                    per_user=self.waitlist_ip_daily_quota,
                    global_=self.waitlist_global_daily_quota,
                ),
            }
        )
