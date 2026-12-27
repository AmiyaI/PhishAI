"""Failures the API maps to documented problem responses.

Not content: nothing stored-scenario validation (phishai.domain.generation) reads imports
this module, so a new error or quota kind never moves CONTENT_RULES
(phishai.domain.content_rules). The one type validation shares with these errors,
SchemaProblem, lives in phishai.domain.output_schema.
"""

from phishai.domain.output_schema import SchemaProblem
from phishai.domain.quota import QuotaKind, QuotaScope

__all__ = [
    "BUSY_RETRY_AFTER_SECONDS",
    "ContentBlockedError",
    "CountedNotSavedError",
    "ForbiddenError",
    "InvalidModelOutputError",
    "ModelOutputError",
    "NotAVoiceScenarioError",
    "PhishAIError",
    "QuotaExceededError",
    "ScenarioNotFoundError",
    "SchemaProblem",
    "ServiceBusyError",
    "SignupOpenError",
    "UpstreamError",
    "UpstreamUnavailableError",
    "WaitlistBusyError",
    "WaitlistFullError",
]

# How long a client is asked to wait after storage stayed contended. Contention clears in
# milliseconds once the competing request finishes, so a short wait is enough.
BUSY_RETRY_AFTER_SECONDS = 2


class PhishAIError(Exception):
    """Base class for expected, documented failures."""


class ScenarioNotFoundError(PhishAIError):
    """The scenario does not exist for this caller, or it has expired."""


class ForbiddenError(PhishAIError):
    """The caller lacks permission or the required plan tier for this action."""

    def __init__(self, detail: str = "You do not have permission for this action.") -> None:
        super().__init__(detail)
        self.detail = detail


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


class CountedNotSavedError(ServiceBusyError):
    """A paid call ran and was counted, but storage stayed busy so its result was not
    saved (nothing else was written). The count is not refunded; retry later."""


class WaitlistBusyError(ServiceBusyError):
    """A waitlist join passed the daily limits, which counted it, but storage stayed busy
    through every retry of its admission: nothing was stored. Retry later."""


class SignupOpenError(PhishAIError):
    """The waitlist was asked for while sign up is open in this environment."""


class WaitlistFullError(PhishAIError):
    """The waitlist holds its maximum number of entries. Nothing was stored."""


class ContentBlockedError(PhishAIError):
    """A guardrail or content filter stopped the request or the answer."""


class UpstreamError(PhishAIError):
    """Bedrock or Polly did not produce a usable result."""


class UpstreamUnavailableError(UpstreamError):
    """The upstream service throttled, failed transiently, or did not answer in time."""


class ModelOutputError(UpstreamError):
    """The model answered, but not with output that passes validation."""


class InvalidModelOutputError(ModelOutputError):
    """The model answered with JSON that does not match the schema the domain validates.

    `output` is the model's own text, so a caller can send it back once with `problems`
    (paths and rule names only, safe to log) and ask for a corrected version.
    """

    def __init__(self, output: str, problems: tuple[SchemaProblem, ...]) -> None:
        super().__init__("model output failed validation")
        self.output = output
        self.problems = problems
