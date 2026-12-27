import base64

import pytest

from phishai.domain.b2b import PaidPlanTier
from phishai.domain.quota import QuotaKind, QuotaLimits
from phishai.domain.waitlist import SignupMode
from phishai.settings import ConfigurationError, Settings
from tests.conftest import NETWORK_KEY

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
    "USER_DAILY_POOL_QUOTA": "6",
    "GLOBAL_DAILY_POOL_QUOTA": "12",
    "POOL_FILLER_DAILY_QUOTA": "6",
    "SIGNUP_MODE": "open",
    "WAITLIST_IP_DAILY_QUOTA": "5",
    "WAITLIST_GLOBAL_DAILY_QUOTA": "500",
    "WAITLIST_MAX_ENTRIES": "10000",
    "WAITLIST_NETWORK_KEY": base64.b64encode(NETWORK_KEY).decode(),
    "LOG_LEVEL": "INFO",
    "STRIPE_SECRET_KEY": "",
    "STRIPE_WEBHOOK_SECRET": "",
    "STRIPE_PRICE_PRO": "",
    "STRIPE_PRICE_TEAM": "",
    "STRIPE_PRICE_BUSINESS": "",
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
    assert policy.for_kind(QuotaKind.POOL) == QuotaLimits(per_user=6, global_=12)
    assert policy.for_kind(QuotaKind.WAITLIST) == QuotaLimits(per_user=5, global_=500)
    assert settings.pool_filler_daily_quota == 6
    assert settings.signup_mode is SignupMode.OPEN
    assert settings.waitlist_max_entries == 10_000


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
        ("POOL_FILLER_DAILY_QUOTA", "-1"),
        ("POOL_FILLER_DAILY_QUOTA", "some"),
        ("SIGNUP_MODE", "closed"),
        ("SIGNUP_MODE", "OPEN"),
        ("SIGNUP_MODE", "true"),
        ("WAITLIST_IP_DAILY_QUOTA", "0"),
        ("WAITLIST_GLOBAL_DAILY_QUOTA", "plenty"),
        ("WAITLIST_MAX_ENTRIES", "0"),
        ("WAITLIST_MAX_ENTRIES", "-5"),
        ("GUARDRAIL_VERSION", "latest"),
        ("POLLY_ENGINE", "robot"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_invalid_values_are_rejected_with_the_variable_name(name: str, value: str) -> None:
    with pytest.raises(ConfigurationError, match=name):
        Settings.from_env({**VALID, name: value})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        # A learner could not fill the 12 items a first round needs within two days (6
        # places, an item of each kind behind each: RoundRules.first_round_items).
        ({"USER_DAILY_POOL_QUOTA": "5"}, "invalid environment variables: USER_DAILY_POOL_QUOTA"),
        # The filler could use room a learner's fills need.
        ({"POOL_FILLER_DAILY_QUOTA": "7"}, "POOL_FILLER_DAILY_QUOTA plus USER_DAILY_POOL_QUOTA"),
    ],
)
def test_the_filler_never_takes_a_learners_room(changes: dict[str, str], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        Settings.from_env({**VALID, **changes})


def test_a_filler_cap_of_zero_is_allowed_while_the_filler_is_off() -> None:
    off = Settings.from_env(
        {**VALID, "POOL_FILLER_DAILY_QUOTA": "0", "GLOBAL_DAILY_POOL_QUOTA": "6"}
    )
    assert off.pool_filler_daily_quota == 0


def test_draft_guardrail_version_is_allowed() -> None:
    assert Settings.from_env({**VALID, "GUARDRAIL_VERSION": "DRAFT"})


@pytest.mark.parametrize("mode", ["open", "waitlist"])
def test_the_signup_mode_is_read_exactly(mode: str) -> None:
    assert Settings.from_env({**VALID, "SIGNUP_MODE": mode}).signup_mode == SignupMode(mode)


def test_a_missing_signup_mode_refuses_to_start_instead_of_defaulting() -> None:
    """Fail closed and loudly: no mode is assumed, open or waitlist."""
    env = {k: v for k, v in VALID.items() if k != "SIGNUP_MODE"}
    with pytest.raises(ConfigurationError, match="missing environment variables: SIGNUP_MODE"):
        Settings.from_env(env)
    with pytest.raises(ConfigurationError, match="SIGNUP_MODE"):
        Settings.from_env({**VALID, "SIGNUP_MODE": " "})


def test_one_network_cannot_be_allowed_more_than_everyone() -> None:
    with pytest.raises(ConfigurationError, match="WAITLIST_IP_DAILY_QUOTA must not exceed"):
        Settings.from_env(
            {**VALID, "WAITLIST_IP_DAILY_QUOTA": "20", "WAITLIST_GLOBAL_DAILY_QUOTA": "10"}
        )


def test_the_network_key_is_read_as_bytes_and_never_shown() -> None:
    settings = Settings.from_env(VALID)
    assert settings.network_key() == NETWORK_KEY
    assert VALID["WAITLIST_NETWORK_KEY"] not in repr(settings)
    assert VALID["WAITLIST_NETWORK_KEY"] not in str(settings.model_dump())


@pytest.mark.parametrize(
    "value",
    [
        "not base64!",
        base64.b64encode(NETWORK_KEY[:31]).decode(),  # too short
        base64.urlsafe_b64encode(b"\xff" * 32).decode(),  # not the standard alphabet
    ],
)
def test_a_bad_network_key_refuses_to_start_without_showing_it(value: str) -> None:
    with pytest.raises(ConfigurationError, match="WAITLIST_NETWORK_KEY") as refused:
        Settings.from_env({**VALID, "WAITLIST_NETWORK_KEY": value})
    assert value not in str(refused.value)


def test_stripe_settings_are_optional_and_secrets_never_appear_in_repr() -> None:
    omitted = {k: v for k, v in VALID.items() if not k.startswith("STRIPE_")}
    settings = Settings.from_env(omitted)
    assert settings.stripe_secret_key.get_secret_value() == ""
    assert settings.stripe_webhook_secret.get_secret_value() == ""
    assert all(v == "" for v in settings.stripe_prices().values())

    configured = Settings.from_env(
        {
            **VALID,
            "STRIPE_SECRET_KEY": "sk_test_supersecret",
            "STRIPE_WEBHOOK_SECRET": "whsec_supersecret",
            "STRIPE_PRICE_PRO": "price_pro",
            "STRIPE_PRICE_TEAM": "price_team",
            "STRIPE_PRICE_BUSINESS": "price_biz",
        }
    )
    assert "sk_test_supersecret" not in repr(configured)
    assert "whsec_supersecret" not in repr(configured)
    assert configured.stripe_prices() == {
        PaidPlanTier.PRO: "price_pro",
        PaidPlanTier.TEAM: "price_team",
        PaidPlanTier.BUSINESS: "price_biz",
    }
