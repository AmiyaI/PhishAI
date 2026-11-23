import pytest

from phishai.settings import ConfigurationError, Settings

VALID = {
    "TABLE_NAME": "phishai",
    "AUDIO_BUCKET": "phishai-audio",
    "BEDROCK_MODEL_ID": "global.anthropic.claude-haiku-5-5",
    "BEDROCK_GUARDRAIL_ID": "gr-abc123",
    "BEDROCK_GUARDRAIL_VERSION": "2",
    "BEDROCK_MAX_TOKENS": "2048",
    "POLLY_VOICE_ID": "Ruth",
    "POLLY_ENGINE": "generative",
    "DAILY_QUOTA": "25",
    "AUDIO_URL_TTL_SECONDS": "300",
}


def test_settings_load_from_environment() -> None:
    settings = Settings.from_env({**VALID, "UNRELATED": "ignored"})
    assert settings.table_name == "phishai"
    assert settings.bedrock_max_tokens == 2048
    assert settings.daily_quota == 25
    assert settings.audio_url_ttl_seconds == 300


def test_missing_variables_are_all_named() -> None:
    env = {k: v for k, v in VALID.items() if k not in {"TABLE_NAME", "DAILY_QUOTA"}}
    with pytest.raises(ConfigurationError, match="DAILY_QUOTA, TABLE_NAME"):
        Settings.from_env(env)


def test_blank_values_count_as_missing() -> None:
    with pytest.raises(ConfigurationError, match="BEDROCK_MODEL_ID"):
        Settings.from_env({**VALID, "BEDROCK_MODEL_ID": "  "})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("BEDROCK_MAX_TOKENS", "lots"),
        ("BEDROCK_MAX_TOKENS", "100000"),
        ("DAILY_QUOTA", "0"),
        ("AUDIO_URL_TTL_SECONDS", "5"),
        ("BEDROCK_GUARDRAIL_VERSION", "latest"),
        ("POLLY_ENGINE", "robot"),
    ],
)
def test_invalid_values_are_rejected_with_the_variable_name(name: str, value: str) -> None:
    with pytest.raises(ConfigurationError, match=name):
        Settings.from_env({**VALID, name: value})


def test_draft_guardrail_version_is_allowed() -> None:
    assert Settings.from_env({**VALID, "BEDROCK_GUARDRAIL_VERSION": "DRAFT"})
