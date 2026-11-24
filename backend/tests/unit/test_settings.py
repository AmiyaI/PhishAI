import pytest

from phishai.domain.quota import QuotaKind, QuotaLimits
from phishai.settings import ConfigurationError, Settings

# The exact variable names the infrastructure sets on the function.
VALID = {
    "TABLE_NAME": "phishai",
    "AUDIO_BUCKET": "phishai-audio",
    "MODEL_ID": "global.anthropic.claude-haiku-4-5-20251001-v1:0",
    "GUARDRAIL_ID": "gr-abc123",
    "GUARDRAIL_VERSION": "2",
    "POLLY_VOICE_ID": "Ruth",
    "POLLY_ENGINE": "generative",
    "USER_DAILY_QUOTA": "20",
    "GLOBAL_DAILY_QUOTA": "50",
    "USER_DAILY_AUDIO_QUOTA": "5",
    "GLOBAL_DAILY_AUDIO_QUOTA": "10",
    "USER_DAILY_POOL_QUOTA": "4",
    "GLOBAL_DAILY_POOL_QUOTA": "12",
    "POOL_STOCK_PER_CELL": "4",
    "LOG_LEVEL": "INFO",
}


def test_the_variable_names_are_exactly_the_shared_ones() -> None:
    aliases = {field.alias for field in Settings.model_fields.values()}
    assert aliases == set(VALID)


def test_settings_load_from_environment() -> None:
    settings = Settings.from_env({**VALID, "UNRELATED": "ignored"})
    assert settings.table_name == "phishai"
    assert settings.model_id == "global.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert settings.log_level == "INFO"
    policy = settings.quota_policy()
    assert policy.for_kind(QuotaKind.MODEL) == QuotaLimits(per_user=20, global_=50)
    assert policy.for_kind(QuotaKind.AUDIO) == QuotaLimits(per_user=5, global_=10)
    assert policy.for_kind(QuotaKind.POOL) == QuotaLimits(per_user=4, global_=12)
    assert settings.pool_stock_per_cell == 4


def test_missing_variables_are_all_named() -> None:
    env = {k: v for k, v in VALID.items() if k not in {"TABLE_NAME", "GLOBAL_DAILY_QUOTA"}}
    with pytest.raises(ConfigurationError, match="GLOBAL_DAILY_QUOTA, TABLE_NAME"):
        Settings.from_env(env)


def test_blank_values_count_as_missing() -> None:
    with pytest.raises(ConfigurationError, match="MODEL_ID"):
        Settings.from_env({**VALID, "MODEL_ID": "  "})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("USER_DAILY_QUOTA", "0"),
        ("USER_DAILY_QUOTA", "lots"),
        ("GLOBAL_DAILY_QUOTA", "-1"),
        ("USER_DAILY_AUDIO_QUOTA", "0"),
        ("GLOBAL_DAILY_AUDIO_QUOTA", "2.5"),
        ("USER_DAILY_POOL_QUOTA", "0"),
        ("GLOBAL_DAILY_POOL_QUOTA", "many"),
        ("POOL_STOCK_PER_CELL", "0"),
        ("POOL_STOCK_PER_CELL", "101"),
        ("GUARDRAIL_VERSION", "latest"),
        ("POLLY_ENGINE", "robot"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_invalid_values_are_rejected_with_the_variable_name(name: str, value: str) -> None:
    with pytest.raises(ConfigurationError, match=name):
        Settings.from_env({**VALID, name: value})


def test_draft_guardrail_version_is_allowed() -> None:
    assert Settings.from_env({**VALID, "GUARDRAIL_VERSION": "DRAFT"})
