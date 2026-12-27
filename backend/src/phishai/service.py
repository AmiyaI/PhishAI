"""Use cases behind each API operation. Orchestrates the domain and the ports."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from random import Random

from phishai.backoff import full_jitter
from phishai.clips import (
    Claim,
    ClipRenderer,
    Release,
)
from phishai.domain.analysis import MessageKind, apply_verdict_floor
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.demo import DemoPool
from phishai.domain.errors import (
    ScenarioNotFoundError,
    ServiceBusyError,
)
from phishai.domain.generation import plan_generation, scenario_expiry
from phishai.domain.grading import Attempt, grade
from phishai.domain.models import (
    AttemptResult,
    Scenario,
    ScenarioType,
    ScenarioView,
    Verdict,
)
from phishai.domain.profile import Progress, apply_attempt, to_progress
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.views import AnalysisResult
from phishai.domain.quota import QuotaKind, QuotaPolicy
from phishai.observability import logger
from phishai.ports import (
    AttemptAlreadyRecordedError,
    AudioStore,
    MessageAnalyzer,
    ProfileVersionConflictError,
    Repository,
    ScenarioGenerator,
    pool_audio_owner,
)
from phishai.progression_service import ProgressionService
from phishai.quota_gate import QuotaGate, TeamQuotas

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
        progression: ProgressionService,
        clock: Callable[[], datetime],
        rng: Random,
        new_id: Callable[[], str],
        sleep: Callable[[float], None],
        team_quotas: TeamQuotas | None = None,
    ) -> None:
        self._demo = demo
        self._repo = repository
        self._generator = generator
        self._analyzer = analyzer
        self._audio = audio
        self._clips = ClipRenderer(audio, clock, new_id)
        self._quota = QuotaGate(repository, quotas, clock, team_quotas)
        self._progression = progression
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
        self._quota.consume(user_id, kind)

    def _scenario(self, user_id: str, scenario_id: str) -> Scenario:
        stored = self._repo.get_scenario(user_id, scenario_id)
        # TTL deletes expired items lazily, so an expired item may still be readable.
        if stored is None or stored.expires_at <= self._clock():
            raise ScenarioNotFoundError
        return stored.scenario

    def generate(self, user_id: str, scenario_type: ScenarioType) -> ScenarioView:
        # One unit per request, also when the generator regenerates rejected output, and
        # not refunded when generation fails: the counters bound spend, and a refund would
        # let a systematic rejection turn into unbounded paid calls.
        self._consume_quota(user_id, QuotaKind.MODEL)
        plan = plan_generation(
            self._repo.get_profile(user_id), scenario_type, self._rng, today=self._clock().date()
        )
        scenario = self._generator.generate(plan, self._new_id())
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
        """Audio of one of the learner's own generated scenarios, cached for them."""
        scenario = self._scenario(user_id, scenario_id)
        return self._audio_link(
            user_id,
            user_id,
            scenario,
            lambda token, now, until: self._repo.claim_audio(
                user_id, scenario.id, token, now, until
            ),
            lambda token, now: self._repo.release_audio_claim(user_id, scenario.id, token, now),
        )

    def pool_audio(self, user_id: str, item_id: str) -> AudioLink:
        """Audio of a pool item the learner was served. Cached per item, not per learner,
        and kept as long as the item: the scheduled filler renders every pooled voice
        item's clip under the pool's budget, and a learner who is served one before that
        renders it once, for everyone, against their own `audio` quota."""
        scenario = self._progression.pool_clip(user_id, item_id)
        owner = pool_audio_owner(ItemUse.PRACTICE)
        return AudioLink(
            url=self._audio.presign(owner, scenario.id),
            expires_in_seconds=self._audio.url_ttl_seconds,
        )

    def _audio_link(
        self,
        payer: str,
        owner: str,
        scenario: Scenario,
        claim: Claim,
        release: Release,
    ) -> AudioLink:
        """The clip's URL, synthesizing it first when no copy exists (rendered and counted
        once, against the payer's audio quota)."""
        self._clips.ensure(
            owner,
            scenario,
            claim=claim,
            release=release,
            charge=lambda: self._consume_quota(payer, QuotaKind.AUDIO),
        )
        return AudioLink(
            url=self._audio.presign(owner, scenario.id),
            expires_in_seconds=self._audio.url_ttl_seconds,
        )

    def progress(self, user_id: str) -> Progress:
        return to_progress(self._repo.get_profile(user_id))

    def analyze(self, user_id: str, kind: MessageKind, content: str) -> AnalysisResult:
        """Checks in code, one model call, then the floor, then the analysis XP. The content
        is never stored: the award records only that an analysis happened."""
        self._consume_quota(user_id, QuotaKind.MODEL)
        checks = run_checks(kind, content)
        analysis = apply_verdict_floor(
            self._analyzer.analyze(kind, content, checks),
            checks.findings,
            checks_failed=checks.checks_failed,
        )
        try:
            award = self._progression.record_analysis(user_id)
        except ServiceBusyError:
            # The paid analysis is complete; refusing it now would waste the call. The
            # response says the award was not recorded (progression absent).
            logger.warning("analysis award not recorded: storage busy")
            award = None
        return AnalysisResult(**dict(analysis), progression=award)
