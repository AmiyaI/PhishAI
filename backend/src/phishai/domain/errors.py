"""Failures the API maps to documented problem responses."""


class PhishAIError(Exception):
    """Base class for expected, documented failures."""


class ScenarioNotFoundError(PhishAIError):
    """The scenario does not exist for this caller."""


class NotAVoiceScenarioError(PhishAIError):
    """Audio was requested for a scenario that is not a voice scenario."""


class QuotaExceededError(PhishAIError):
    """The caller used their daily allowance of model or speech calls."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("daily quota exceeded")
        self.retry_after_seconds = retry_after_seconds


class ModelError(PhishAIError):
    """The model service failed to produce a usable answer."""


class ModelUnavailableError(ModelError):
    """The model service throttled or failed the request."""


class ModelBlockedError(ModelError):
    """A guardrail or content filter stopped the request or the answer."""


class ModelOutputError(ModelError):
    """The model answered, but not with output that passes validation."""
