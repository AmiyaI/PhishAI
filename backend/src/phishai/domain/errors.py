"""Failures the API maps to documented problem responses."""

from phishai.domain.quota import QuotaKind, QuotaScope

# How long a client is asked to wait after storage stayed contended. Contention clears in
# milliseconds once the competing request finishes, so a short wait is enough.
BUSY_RETRY_AFTER_SECONDS = 2


class PhishAIError(Exception):
    """Base class for expected, documented failures."""


class ScenarioNotFoundError(PhishAIError):
    """The scenario does not exist for this caller, or it has expired."""


class NotAVoiceScenarioError(PhishAIError):
    """Audio was requested for a scenario that is not a voice scenario."""


class QuotaExceededError(PhishAIError):
    """A daily limit for this kind of paid call is used up. Nothing was counted."""

    def __init__(self, kind: QuotaKind, scope: QuotaScope, retry_after_seconds: int) -> None:
        super().__init__(f"daily {kind} quota exceeded ({scope})")
        self.kind = kind
        self.scope = scope
        self.retry_after_seconds = retry_after_seconds


class ServiceBusyError(PhishAIError):
    """Storage stayed contended through every retry. Nothing was written; retry later.

    Raised when the transactions that record an attempt or count a paid call keep colliding
    with concurrent requests or are throttled while the table scales, after the SDK's and
    the application's own retries.
    """

    def __init__(self, retry_after_seconds: int = BUSY_RETRY_AFTER_SECONDS) -> None:
        super().__init__("storage is busy")
        self.retry_after_seconds = retry_after_seconds


class ContentBlockedError(PhishAIError):
    """A guardrail or content filter stopped the request or the answer."""


class UpstreamError(PhishAIError):
    """Bedrock or Polly did not produce a usable result."""


class UpstreamUnavailableError(UpstreamError):
    """The upstream service throttled, failed transiently, or did not answer in time."""


class ModelOutputError(UpstreamError):
    """The model answered, but not with output that passes validation."""
