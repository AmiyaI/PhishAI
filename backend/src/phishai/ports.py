"""Interfaces the service depends on. Adapters implement them; tests can substitute them."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from phishai.domain.analysis import Analysis, MessageKind
from phishai.domain.analyzer.checks import CheckReport
from phishai.domain.generation import GenerationPlan
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.profile import LearnerProfile
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope


class AttemptAlreadyRecordedError(Exception):
    """An attempt for this scenario already exists; the first one wins."""


class ProfileVersionConflictError(Exception):
    """The profile changed since it was read, or the write met contention; re-read and retry."""


@dataclass(frozen=True, slots=True)
class StoredScenario:
    """A learner's generated scenario and the moment it stops being available."""

    scenario: Scenario
    expires_at: datetime


class Repository(Protocol):
    def get_scenario(self, user_id: str, scenario_id: str) -> StoredScenario | None: ...

    def put_scenario(self, user_id: str, scenario: Scenario, expires_at: datetime) -> None: ...

    def get_attempt(self, user_id: str, scenario_id: str) -> Attempt | None: ...

    def get_profile(self, user_id: str) -> LearnerProfile: ...

    def save_attempt(
        self, user_id: str, attempt: Attempt, profile: LearnerProfile, expected_version: int
    ) -> None: ...

    def claim_audio(
        self, user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """Atomically claim the right to synthesize one scenario's audio until expires_at.

        True for exactly one of several concurrent callers; False while another live claim
        exists. A claim whose expiry has passed can be taken over, so a crashed synthesis
        never blocks forever. Storage errors raise, so callers fail closed.
        """
        ...

    def release_audio_claim(
        self, user_id: str, scenario_id: str, token: str, now: datetime
    ) -> None:
        """Free the claim at once if token still owns it; otherwise do nothing."""
        ...

    def consume_quota(
        self, user_id: str, kind: QuotaKind, day: str, limits: QuotaLimits, expires_at: int
    ) -> QuotaScope | None:
        """Count one call against the learner's and the global counter, atomically.

        Returns None when both were incremented, or the scope whose limit is reached, in
        which case neither was. Contention that outlasts the retries raises
        ServiceBusyError and other storage errors raise too, so callers fail closed.
        """
        ...


class ScenarioGenerator(Protocol):
    def generate(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        """A scenario for the plan that passed domain validation.

        Raises ModelOutputError when the model's output is unusable, after at most one
        corrected regeneration that the caller's single quota unit also covers.
        """
        ...


class MessageAnalyzer(Protocol):
    def analyze(self, kind: MessageKind, content: str, checks: CheckReport) -> Analysis: ...


class AudioStore(Protocol):
    """Audio per learner and scenario. The storage layout is the adapter's concern."""

    @property
    def url_ttl_seconds(self) -> int: ...

    def exists(self, user_id: str, scenario_id: str) -> bool: ...

    def synthesize(self, user_id: str, scenario_id: str, text: str) -> None: ...

    def presign(self, user_id: str, scenario_id: str) -> str: ...
