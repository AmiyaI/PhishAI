"""Use cases behind each API operation. Orchestrates the domain and the ports."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from random import Random

from phishai.backoff import full_jitter
from phishai.domain.analysis import Analysis, MessageKind, apply_verdict_floor
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.demo import DemoPool
from phishai.domain.errors import (
    ModelOutputError,
    NotAVoiceScenarioError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
)
from phishai.domain.generation import build_scenario, plan_generation, scenario_expiry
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
from phishai.domain.quota import (
    QuotaKind,
    QuotaPolicy,
    quota_day,
    quota_expiry,
    seconds_until_reset,
)
from phishai.observability import logger
from phishai.ports import (
    AttemptAlreadyRecordedError,
    AudioStore,
    MessageAnalyzer,
    ProfileVersionConflictError,
    Repository,
    ScenarioGenerator,
)

# Recording an attempt is a versioned profile write; a concurrent submit by the same
# learner makes it fail and it is retried on a fresh read, after a jittered backoff.
# Contention that outlasts the retries is ServiceBusyError (503 with Retry-After).
MAX_SAVE_RETRIES = 4
SAVE_CONFLICT_BACKOFF_SECONDS = 0.025  # times 2^retry, with full jitter


@dataclass(frozen=True, slots=True)
class AudioLink:
    url: str
    expires_in_seconds: int


class TrainingService:
    def __init__(
        self,
        *,
        demo: DemoPool,
        repository: Repository,
        generator: ScenarioGenerator,
        analyzer: MessageAnalyzer,
        audio: AudioStore,
        quotas: QuotaPolicy,
        clock: Callable[[], datetime],
        rng: Random,
        new_id: Callable[[], str],
        sleep: Callable[[float], None],
    ) -> None:
        self._demo = demo
        self._repo = repository
        self._generator = generator
        self._analyzer = analyzer
        self._audio = audio
        self._quotas = quotas
        self._clock = clock
        self._rng = rng
        self._new_id = new_id
        self._sleep = sleep

    # Public demo: served from the package, graded in memory. No account, model or storage.

    def list_demo(self, scenario_type: ScenarioType) -> list[ScenarioView]:
        return [s.view() for s in self._demo.of_type(scenario_type)]

    def grade_demo(self, scenario_id: str, verdict: Verdict) -> AttemptResult:
        scenario = self._demo.get(scenario_id)
        if scenario is None:
            raise ScenarioNotFoundError
        return grade(scenario, verdict)

    # Signed in learner.

    def _consume_quota(self, user_id: str, kind: QuotaKind) -> None:
        """Count one paid call. Storage errors propagate, so the call is refused.

        Persistent contention on the counters raises ServiceBusyError (retry later)."""
        now = self._clock()
        exhausted = self._repo.consume_quota(
            user_id, kind, quota_day(now), self._quotas.for_kind(kind), quota_expiry(now)
        )
        if exhausted is not None:
            logger.info("quota exhausted", extra={"quota_kind": kind, "quota_scope": exhausted})
            raise QuotaExceededError(kind, exhausted, seconds_until_reset(now))

    def _scenario(self, user_id: str, scenario_id: str) -> Scenario:
        stored = self._repo.get_scenario(user_id, scenario_id)
        # TTL deletes expired items lazily, so an expired item may still be readable.
        if stored is None or stored.expires_at <= self._clock():
            raise ScenarioNotFoundError
        return stored.scenario

    def generate(self, user_id: str, scenario_type: ScenarioType) -> ScenarioView:
        self._consume_quota(user_id, QuotaKind.MODEL)
        plan = plan_generation(self._repo.get_profile(user_id), scenario_type, self._rng)
        generated = self._generator.generate(plan)
        try:
            scenario = build_scenario(generated, plan, self._new_id())
        except ValueError as error:
            logger.warning("generated scenario rejected", extra={"reason": type(error).__name__})
            raise ModelOutputError("generated scenario failed validation") from error
        self._repo.put_scenario(user_id, scenario, scenario_expiry(self._clock()))
        return scenario.view()

    def submit(self, user_id: str, scenario_id: str, verdict: Verdict) -> AttemptResult:
        scenario = self._scenario(user_id, scenario_id)
        existing = self._repo.get_attempt(user_id, scenario_id)
        if existing is not None:
            return grade(scenario, existing.verdict)
        for retry in range(MAX_SAVE_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, SAVE_CONFLICT_BACKOFF_SECONDS, self._rng))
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
        # The profile kept changing underneath the write: nothing was recorded.
        raise ServiceBusyError

    def audio(self, user_id: str, scenario_id: str) -> AudioLink:
        scenario = self._scenario(user_id, scenario_id)
        if not isinstance(scenario.content, VoiceContent):
            raise NotAVoiceScenarioError
        if not self._audio.exists(user_id, scenario.id):
            self._consume_quota(user_id, QuotaKind.AUDIO)
            self._audio.synthesize(user_id, scenario.id, scenario.content.transcript)
        return AudioLink(
            url=self._audio.presign(user_id, scenario.id),
            expires_in_seconds=self._audio.url_ttl_seconds,
        )

    def progress(self, user_id: str) -> Progress:
        return to_progress(self._repo.get_profile(user_id))

    def analyze(self, user_id: str, kind: MessageKind, content: str) -> Analysis:
        """Checks in code, one model call, then the floor. The content is never stored."""
        self._consume_quota(user_id, QuotaKind.MODEL)
        checks = run_checks(kind, content)
        analysis = self._analyzer.analyze(kind, content, checks)
        return apply_verdict_floor(analysis, checks.findings)
