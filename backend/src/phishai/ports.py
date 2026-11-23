"""Interfaces the service depends on. Adapters implement them; tests can substitute them."""

from typing import Protocol

from phishai.domain.analysis import Analysis, MessageKind
from phishai.domain.generation import GeneratedScenario, GenerationPlan
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioType
from phishai.domain.profile import LearnerProfile


class AttemptAlreadyRecordedError(Exception):
    """An attempt for this scenario already exists; the first one wins."""


class ProfileVersionConflictError(Exception):
    """The profile changed since it was read; re-read and retry."""


class Repository(Protocol):
    def list_demo(self, scenario_type: ScenarioType) -> list[Scenario]: ...

    def get_demo(self, scenario_id: str) -> Scenario | None: ...

    def get_scenario(self, user_id: str, scenario_id: str) -> Scenario | None: ...

    def put_scenario(self, user_id: str, scenario: Scenario) -> None: ...

    def get_attempt(self, user_id: str, scenario_id: str) -> Attempt | None: ...

    def get_profile(self, user_id: str) -> LearnerProfile: ...

    def save_attempt(
        self, user_id: str, attempt: Attempt, profile: LearnerProfile, expected_version: int
    ) -> None: ...

    def consume_quota(self, user_id: str, day: str, limit: int, expires_at: int) -> bool: ...


class ScenarioGenerator(Protocol):
    def generate(self, plan: GenerationPlan) -> GeneratedScenario: ...


class MessageAnalyzer(Protocol):
    def analyze(self, kind: MessageKind, content: str) -> Analysis: ...


class AudioStore(Protocol):
    """Audio per learner and scenario. The storage layout is the adapter's concern."""

    @property
    def url_ttl_seconds(self) -> int: ...

    def exists(self, user_id: str, scenario_id: str) -> bool: ...

    def synthesize(self, user_id: str, scenario_id: str, text: str) -> None: ...

    def presign(self, user_id: str, scenario_id: str) -> str: ...
