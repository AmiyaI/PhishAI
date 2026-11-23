"""Use cases behind each API operation. Orchestrates the domain and the ports."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from random import Random

from phishai.domain.analysis import Analysis, MessageKind
from phishai.domain.errors import (
    ModelOutputError,
    NotAVoiceScenarioError,
    QuotaExceededError,
    ScenarioNotFoundError,
)
from phishai.domain.generation import build_scenario, plan_generation
from phishai.domain.grading import Attempt, grade
from phishai.domain.models import (
    AttemptResult,
    Scenario,
    ScenarioType,
    ScenarioView,
    Verdict,
    VoiceContent,
)
from phishai.domain.profile import Progress, apply_attempt, to_progress
from phishai.domain.quota import quota_day, quota_expiry, seconds_until_reset
from phishai.observability import logger
from phishai.ports import (
    AttemptAlreadyRecordedError,
    AudioStore,
    MessageAnalyzer,
    ProfileVersionConflictError,
    Repository,
    ScenarioGenerator,
)

MAX_SAVE_RETRIES = 3


class ConcurrentUpdateError(RuntimeError):
    """The learner profile kept changing underneath the attempt write."""


@dataclass(frozen=True, slots=True)
class AudioLink:
    url: str
    expires_in_seconds: int


class TrainingService:
    def __init__(
        self,
        *,
        repository: Repository,
        generator: ScenarioGenerator,
        analyzer: MessageAnalyzer,
        audio: AudioStore,
        daily_quota: int,
        clock: Callable[[], datetime],
        rng: Random,
        new_id: Callable[[], str],
    ) -> None:
        self._repo = repository
        self._generator = generator
        self._analyzer = analyzer
        self._audio = audio
        self._daily_quota = daily_quota
        self._clock = clock
        self._rng = rng
        self._new_id = new_id

    # Public demo: no account, no model, no quota.

    def list_demo(self, scenario_type: ScenarioType) -> list[ScenarioView]:
        scenarios = sorted(self._repo.list_demo(scenario_type), key=lambda s: s.id)
        return [s.view() for s in scenarios]

    def grade_demo(self, scenario_id: str, verdict: Verdict) -> AttemptResult:
        scenario = self._repo.get_demo(scenario_id)
        if scenario is None:
            raise ScenarioNotFoundError
        return grade(scenario, verdict)

    # Signed in learner.

    def _consume_quota(self, user_id: str) -> None:
        """Count one model or speech call. Storage errors propagate, so the call is refused."""
        now = self._clock()
        allowed = self._repo.consume_quota(
            user_id, quota_day(now), self._daily_quota, quota_expiry(now)
        )
        if not allowed:
            raise QuotaExceededError(seconds_until_reset(now))

    def _scenario(self, user_id: str, scenario_id: str) -> Scenario:
        scenario = self._repo.get_scenario(user_id, scenario_id)
        if scenario is None:
            raise ScenarioNotFoundError
        return scenario

    def generate(self, user_id: str, scenario_type: ScenarioType) -> ScenarioView:
        self._consume_quota(user_id)
        plan = plan_generation(self._repo.get_profile(user_id), scenario_type, self._rng)
        generated = self._generator.generate(plan)
        try:
            scenario = build_scenario(generated, plan, self._new_id())
        except ValueError as error:
            logger.warning("generated scenario rejected", extra={"reason": type(error).__name__})
            raise ModelOutputError("generated scenario failed validation") from error
        self._repo.put_scenario(user_id, scenario)
        return scenario.view()

    def submit(self, user_id: str, scenario_id: str, verdict: Verdict) -> AttemptResult:
        scenario = self._scenario(user_id, scenario_id)
        existing = self._repo.get_attempt(user_id, scenario_id)
        if existing is not None:
            return grade(scenario, existing.verdict)
        for _ in range(MAX_SAVE_RETRIES):
            profile = self._repo.get_profile(user_id)
            now = self._clock()
            correct = verdict is scenario.answer
            attempt = Attempt(
                scenario_id=scenario.id,
                type=scenario.type,
                verdict=verdict,
                correct=correct,
                attempted_at=now,
            )
            updated = apply_attempt(profile, scenario, correct=correct, attempted_at=now)
            try:
                self._repo.save_attempt(user_id, attempt, updated, profile.version)
            except AttemptAlreadyRecordedError:
                winner = self._repo.get_attempt(user_id, scenario_id)
                if winner is None:
                    raise
                return grade(scenario, winner.verdict)
            except ProfileVersionConflictError:
                continue
            return grade(scenario, verdict)
        raise ConcurrentUpdateError("learner profile changed by concurrent requests")

    def audio(self, user_id: str, scenario_id: str) -> AudioLink:
        scenario = self._scenario(user_id, scenario_id)
        if not isinstance(scenario.content, VoiceContent):
            raise NotAVoiceScenarioError
        if not self._audio.exists(user_id, scenario.id):
            self._consume_quota(user_id)
            self._audio.synthesize(user_id, scenario.id, scenario.content.transcript)
        return AudioLink(
            url=self._audio.presign(user_id, scenario.id),
            expires_in_seconds=self._audio.url_ttl_seconds,
        )

    def progress(self, user_id: str) -> Progress:
        return to_progress(self._repo.get_profile(user_id))

    def analyze(self, user_id: str, kind: MessageKind, content: str) -> Analysis:
        self._consume_quota(user_id)
        return self._analyzer.analyze(kind, content)
