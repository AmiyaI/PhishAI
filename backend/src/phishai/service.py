"""Use cases behind each API operation. Orchestrates the domain and the ports."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from random import Random

from phishai.backoff import full_jitter
from phishai.domain.analysis import MessageKind, apply_verdict_floor
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.demo import DemoPool
from phishai.domain.errors import (
    NotAVoiceScenarioError,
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
    VoiceContent,
)
from phishai.domain.profile import Progress, apply_attempt, to_progress
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.views import AnalysisResult
from phishai.domain.quota import QuotaKind, QuotaPolicy
from phishai.observability import error_fields, logger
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
from phishai.quota_gate import QuotaGate

# Recording an attempt is a versioned profile write; a concurrent submit by the same
# learner makes it fail and it is retried on a fresh read, after a jittered backoff.
# Contention that outlasts the retries is ServiceBusyError (503 with Retry-After).
MAX_SAVE_RETRIES = 4
SAVE_CONFLICT_BACKOFF_SECONDS = 0.025  # times 2^retry, with full jitter

# One synthesis per scenario. The winner of the claim synthesizes. A request that loses it
# never waits (a waiting request would hold a Lambda slot without using quota): it looks once
# more for the clip, and otherwise answers 503 with Retry-After. The claim outlives the
# function timeout (29 s), so a live synthesis is never taken over, while a crashed one
# blocks for at most this long.
AUDIO_CLAIM_SECONDS = 30
# A paid Polly call gets up to 22 s to read (wiring.UPSTREAM_READ_TIMEOUT); synthesizing
# the longest transcript (2,800 characters) takes several seconds. The client retries after
# this long, when the clip is usually there and, if not, the next try is cheap and counts
# nothing.
AUDIO_RETRY_AFTER_SECONDS = 5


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
    ) -> None:
        self._demo = demo
        self._repo = repository
        self._generator = generator
        self._analyzer = analyzer
        self._audio = audio
        self._quota = QuotaGate(repository, quotas, clock)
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
        """Audio of a pool item the learner was served. Cached per item, not per learner:
        one synthesis serves everyone, and the audio quota is charged once per item, to
        the learner whose request rendered it."""
        scenario = self._progression.served_pool_scenario(user_id, item_id)
        return self._audio_link(
            user_id,
            pool_audio_owner(ItemUse.PRACTICE),
            scenario,
            lambda token, now, until: self._repo.claim_pool_audio(
                ItemUse.PRACTICE, scenario.id, token, now, until
            ),
            lambda token, now: self._repo.release_pool_audio_claim(
                ItemUse.PRACTICE, scenario.id, token, now
            ),
        )

    def _audio_link(
        self,
        payer: str,
        owner: str,
        scenario: Scenario,
        claim: Callable[[str, datetime, datetime], bool],
        release: Callable[[str, datetime], None],
    ) -> AudioLink:
        """The clip's URL, synthesizing it first when no copy exists: one request claims
        the work, the others are told to retry, so it is rendered and counted once."""
        if not isinstance(scenario.content, VoiceContent):
            raise NotAVoiceScenarioError
        if not self._audio.exists(owner, scenario.id):
            token = self._new_id()
            now = self._clock()
            if claim(token, now, now + timedelta(seconds=AUDIO_CLAIM_SECONDS)):
                self._synthesize_claimed(
                    payer,
                    owner,
                    scenario_id=scenario.id,
                    text=scenario.content.transcript,
                    token=token,
                    release=release,
                )
            elif not self._audio.exists(owner, scenario.id):
                # Another request is synthesizing it right now; nothing was counted.
                raise ServiceBusyError(AUDIO_RETRY_AFTER_SECONDS)
        return AudioLink(
            url=self._audio.presign(owner, scenario.id),
            expires_in_seconds=self._audio.url_ttl_seconds,
        )

    def _synthesize_claimed(
        self,
        payer: str,
        owner: str,
        *,
        scenario_id: str,
        text: str,
        token: str,
        release: Callable[[str, datetime], None],
    ) -> None:
        """Count and synthesize while holding the claim. Counting comes after the claim, so
        only the winner is charged. If either step fails the claim is released so a retry
        is not blocked; after a success it stays until it expires and the clip exists."""
        try:
            self._consume_quota(payer, QuotaKind.AUDIO)
            self._audio.synthesize(owner, scenario_id, text)
        except BaseException:
            try:
                release(token, self._clock())
            except Exception as error:  # noqa: BLE001 - best effort: the claim expires; keep the real error
                logger.warning("audio claim release failed", extra=error_fields(error))
            raise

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
