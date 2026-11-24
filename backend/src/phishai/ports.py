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
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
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


@dataclass(frozen=True, slots=True)
class ServedSets:
    """Every scenario and template a learner has been served, in practice, ever."""

    ids: frozenset[str]
    templates: frozenset[str]


@dataclass(frozen=True, slots=True)
class PoolEntry:
    """A pool scenario, with its answer, and the descriptor rounds choose it by."""

    scenario: Scenario
    item: PoolItem


@dataclass(frozen=True, slots=True)
class LearnerWrite:
    """What one progression event writes, all in one transaction with the learner state.

    `served` are the items a new round serves, numbered from `served_from` (the state's
    served count before the round), so each lands in its page of the served sets. `closed`
    is the round the event closed, kept until `closed_expires_at` so a retried completion
    returns what it earned.
    """

    state: LearnerState
    expected_version: int
    served: tuple[PoolItem, ...] = ()
    served_from: int = 0
    closed: ClosedRecord | None = None
    closed_expires_at: datetime | None = None


class ProgressionStore(Protocol):
    """Per learner progression and the shared scenario pool. Every read is consistent."""

    def get_learner(self, user_id: str) -> LearnerState: ...

    def get_served(self, user_id: str, served_count: int) -> ServedSets: ...

    def save_learner(self, user_id: str, write: LearnerWrite) -> None:
        """Write the state if its stored version is still `expected_version`, with the
        served sets and the closed round, all or nothing. Raises
        ProfileVersionConflictError when the state changed or the write met contention
        (re-read and retry); ServiceBusyError when throttled past the SDK's retries."""
        ...

    def get_closed_round(self, user_id: str, round_id: str) -> ClosedRecord | None: ...

    def get_pool(self, use: ItemUse) -> list[PoolItem]: ...

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None: ...

    def add_pool_item(self, use: ItemUse, scenario: Scenario, item: PoolItem) -> None:
        """Add a scenario and its descriptor to the pool, atomically; retried on
        contention, ServiceBusyError when it persists."""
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
