"""Configuration, read once from the environment and validated at cold start.

The variable names are shared with the infrastructure (infra/lambda.tf) and must match it.
"""

import base64
import binascii
from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretBytes,
    StringConstraints,
    ValidationError,
    model_validator,
)

from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy
from phishai.domain.waitlist import MIN_NETWORK_KEY_BYTES, SignupMode

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# The bounds infra/function-contract.json states (settings), which Terraform enforces
# before it plans; tests/contract/test_function_contract.py holds these to it.
MAX_DAILY_LIMIT = 1_000_000
DailyLimit = Annotated[int, Field(ge=1, le=MAX_DAILY_LIMIT)]
# One learner can always fill what an empty pool needs before a first round
# (RoundRules.first_round_items, 12: an item of each kind behind each of a counting round's
# 6 places) within FIRST_ROUND_DAYS of their quota; one short of it after a day's fills is
# told to come back tomorrow, never refused.
FIRST_ROUND_DAYS = 2
MIN_USER_DAILY_POOL_QUOTA = -(-DEFAULT_ROUND_RULES.first_round_items // FIRST_ROUND_DAYS)


def _network_key(raw: object) -> bytes:
    """WAITLIST_NETWORK_KEY: standard base64 of at least MIN_NETWORK_KEY_BYTES random
    bytes (Terraform's random_bytes, infra/lambda.tf). Errors never repeat the value."""
    if not isinstance(raw, str):
        raise TypeError("is not text")
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except binascii.Error:
        raise ValueError("is not base64") from None
    if len(key) < MIN_NETWORK_KEY_BYTES:
        raise ValueError(f"must decode to at least {MIN_NETWORK_KEY_BYTES} bytes")
    return key


NetworkKey = Annotated[SecretBytes, BeforeValidator(_network_key)]


class ConfigurationError(RuntimeError):
    """Configuration is missing or invalid. Raised at import so the function never serves."""


class TeamSettings(BaseModel):
    """Team mode, when it is on (function-contract.json, teamMode): all of these variables
    are set, or none is and the backend has no teams. Some without the others is a
    misconfiguration, never half a feature."""

    model_config = ConfigDict(frozen=True, extra="ignore", validate_by_alias=True)

    mode: Literal["on"] = Field(alias="TEAM_MODE")
    # The most people a team may have. The one place to look when seats are sold: nothing
    # else in the backend decides how many a team gets.
    seat_limit: Annotated[int, Field(ge=1, le=250)] = Field(alias="TEAM_SEAT_LIMIT")
    # How much of each global daily limit one team may use (domain/quota.py, TeamShare).
    daily_quota_percent: Annotated[int, Field(ge=1, le=100)] = Field(
        alias="TEAM_DAILY_QUOTA_PERCENT"
    )

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Self | None:
        names = [field.alias for field in cls.model_fields.values() if field.alias]
        missing = [n for n in names if not environ.get(n, "").strip()]
        if len(missing) == len(names):
            return None
        if missing:
            raise ConfigurationError(f"missing environment variables: {', '.join(missing)}")
        try:
            return cls.model_validate({n: environ[n] for n in names})
        except ValidationError as error:
            invalid = sorted({str(e["loc"][0]) for e in error.errors()})
            raise ConfigurationError(
                f"invalid environment variables: {', '.join(invalid)}"
            ) from None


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
    user_daily_pool_quota: Annotated[
        int, Field(ge=MIN_USER_DAILY_POOL_QUOTA, le=MAX_DAILY_LIMIT)
    ] = Field(alias="USER_DAILY_POOL_QUOTA")
    global_daily_pool_quota: DailyLimit = Field(alias="GLOBAL_DAILY_POOL_QUOTA")
    # The scheduled pool filler's own daily cap within the global pool limit (0 when the
    # filler is off). It never takes the room a learner's fills need: see _pool_room.
    pool_filler_daily_quota: Annotated[int, Field(ge=0, le=MAX_DAILY_LIMIT)] = Field(
        alias="POOL_FILLER_DAILY_QUOTA"
    )
    # How the environment takes new accounts (Terraform's signup_mode, which also sets
    # Cognito self sign up and the site build). Required, never defaulted: a function that
    # cannot tell whether sign up is closed refuses to start.
    signup_mode: SignupMode = Field(alias="SIGNUP_MODE")
    waitlist_ip_daily_quota: DailyLimit = Field(alias="WAITLIST_IP_DAILY_QUOTA")
    waitlist_global_daily_quota: DailyLimit = Field(alias="WAITLIST_GLOBAL_DAILY_QUOTA")
    # The most entries the list may ever hold, so a flood cannot grow it without bound.
    waitlist_max_entries: Annotated[int, Field(ge=1, le=MAX_DAILY_LIMIT)] = Field(
        alias="WAITLIST_MAX_ENTRIES"
    )
    # The secret the waitlist keys each network's hash with (domain/waitlist.py). Held as
    # SecretBytes, so neither repr nor a validation error ever shows it.
    waitlist_network_key: NetworkKey = Field(alias="WAITLIST_NETWORK_KEY", repr=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(alias="LOG_LEVEL")
    team: TeamSettings | None = None  # None: team mode is off

    @model_validator(mode="after")
    def _pool_room(self) -> Self:
        """The filler can never use the room a learner's fills need: its cap plus a
        learner's limit fits in the global limit."""
        if self.pool_filler_daily_quota + self.user_daily_pool_quota > self.global_daily_pool_quota:
            raise ValueError(
                "POOL_FILLER_DAILY_QUOTA plus USER_DAILY_POOL_QUOTA must not exceed"
                " GLOBAL_DAILY_POOL_QUOTA"
            )
        return self

    @model_validator(mode="after")
    def _one_caller_within_everyone(self) -> Self:
        """No caller may be allowed more than everyone together (function-contract.json,
        settings.atMost)."""
        pairs = (
            (
                "USER_DAILY_QUOTA",
                self.user_daily_quota,
                "GLOBAL_DAILY_QUOTA",
                self.global_daily_quota,
            ),
            (
                "USER_DAILY_AUDIO_QUOTA",
                self.user_daily_audio_quota,
                "GLOBAL_DAILY_AUDIO_QUOTA",
                self.global_daily_audio_quota,
            ),
            (
                "WAITLIST_IP_DAILY_QUOTA",
                self.waitlist_ip_daily_quota,
                "WAITLIST_GLOBAL_DAILY_QUOTA",
                self.waitlist_global_daily_quota,
            ),
        )
        broken = [f"{low} must not exceed {high}" for low, a, high, b in pairs if a > b]
        if broken:
            raise ValueError("; ".join(broken))
        return self

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Self:
        names = [field.alias for field in cls.model_fields.values() if field.alias]
        missing = sorted(n for n in names if not environ.get(n, "").strip())
        if missing:
            raise ConfigurationError(f"missing environment variables: {', '.join(missing)}")
        try:
            return cls.model_validate(
                {n: environ[n] for n in names} | {"team": TeamSettings.from_env(environ)}
            )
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

    def network_key(self) -> bytes:
        return self.waitlist_network_key.get_secret_value()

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
