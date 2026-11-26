from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest

from phishai.clips import AUDIO_CLAIM_SECONDS, AUDIO_RETRY_AFTER_SECONDS
from phishai.domain.analysis import (
    CHECKS_FAILED_ACTIONS,
    CHECKS_FAILED_NOTE,
    FLOOR_NOTE,
    Analysis,
    AnalysisVerdict,
    Level,
    MessageKind,
)
from phishai.domain.analyzer import checks as analyzer_checks
from phishai.domain.analyzer.checks import CheckReport
from phishai.domain.demo import DemoPool, load_demo_pool
from phishai.domain.errors import (
    BUSY_RETRY_AFTER_SECONDS,
    ModelOutputError,
    NotAVoiceScenarioError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
)
from phishai.domain.generation import SCENARIO_RETENTION, GenerationPlan
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioReview, ScenarioType, Verdict, VoiceContent
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import ItemUse
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy, QuotaScope
from phishai.ports import (
    AttemptAlreadyRecordedError,
    ProfileVersionConflictError,
    QuotaCounts,
    StoredScenario,
    pool_audio_owner,
)
from phishai.progression_service import ProgressionService
from phishai.quota_gate import QuotaGate
from phishai.service import (
    MAX_SAVE_RETRIES,
    SAVE_CONFLICT_BACKOFF_SECONDS,
    TrainingService,
)
from tests.unit.progression_fakes import FakeAudio, FakeProgressionStore

POOL = {s.id: s for s in load_demo_pool()}
NOW = datetime(2026, 11, 23, 23, 0, tzinfo=UTC)
USER = "user-1"
OTHER = "user-2"


class FakeRepo:
    """In-memory repository with the same quota semantics as DynamoDB: both or neither."""

    def __init__(self) -> None:
        self.scenarios: dict[tuple[str, str], StoredScenario] = {}
        self.attempts: dict[tuple[str, str], Attempt] = {}
        self.profiles: dict[str, LearnerProfile] = {}
        self.quota: dict[tuple[str, str, str], int] = {}
        self.conflicts = 0
        self.race_attempt: Attempt | None = None
        # (user, scenario) -> (token, expires_at): the same semantics as the DynamoDB claim.
        self.claims: dict[tuple[str, str], tuple[str, datetime]] = {}
        self.claim_calls = 0

    def get_scenario(self, user_id: str, scenario_id: str) -> StoredScenario | None:
        return self.scenarios.get((user_id, scenario_id))

    def put_scenario(self, user_id: str, scenario: Scenario, expires_at: datetime) -> None:
        self.scenarios[(user_id, scenario.id)] = StoredScenario(scenario, expires_at)

    def get_attempt(self, user_id: str, scenario_id: str) -> Attempt | None:
        return self.attempts.get((user_id, scenario_id))

    def get_profile(self, user_id: str) -> LearnerProfile:
        return self.profiles.get(user_id, LearnerProfile())

    def save_attempt(
        self, user_id: str, attempt: Attempt, profile: LearnerProfile, expected_version: int
    ) -> None:
        if self.race_attempt is not None:
            self.attempts[(user_id, attempt.scenario_id)] = self.race_attempt
            raise AttemptAlreadyRecordedError
        if self.conflicts:
            self.conflicts -= 1
            raise ProfileVersionConflictError
        assert self.get_profile(user_id).version == expected_version
        self.attempts[(user_id, attempt.scenario_id)] = attempt
        self.profiles[user_id] = profile

    def claim_audio(
        self, user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        self.claim_calls += 1
        held = self.claims.get((user_id, scenario_id))
        if held is not None and held[1] > now:
            return False
        self.claims[(user_id, scenario_id)] = (token, expires_at)
        return True

    def release_audio_claim(
        self, user_id: str, scenario_id: str, token: str, now: datetime
    ) -> None:
        held = self.claims.get((user_id, scenario_id))
        if held is not None and held[0] == token:
            self.claims[(user_id, scenario_id)] = (token, now)

    def claim_pool_audio(
        self, use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        return self.claim_audio(pool_audio_owner(use), item_id, token, now, expires_at)

    def release_pool_audio_claim(
        self, use: ItemUse, item_id: str, token: str, now: datetime
    ) -> None:
        self.release_audio_claim(pool_audio_owner(use), item_id, token, now)

    def consume_quota(
        self, user_id: str, kind: QuotaKind, day: str, limits: QuotaLimits, expires_at: int
    ) -> QuotaScope | None:
        assert day == "2026-11-23"
        assert expires_at == int(datetime(2026, 11, 25, tzinfo=UTC).timestamp())
        user, everyone = (user_id, kind, day), ("GLOBAL", kind, day)
        if self.quota.get(user, 0) >= limits.per_user:
            return QuotaScope.USER
        if self.quota.get(everyone, 0) >= limits.global_:
            return QuotaScope.GLOBAL
        self.quota[user] = self.quota.get(user, 0) + 1
        self.quota[everyone] = self.quota.get(everyone, 0) + 1
        return None

    def quota_counts(self, user_id: str, kind: QuotaKind, day: str) -> QuotaCounts:
        return QuotaCounts(
            user=self.quota.get((user_id, kind, day), 0),
            global_=self.quota.get(("GLOBAL", kind, day), 0),
        )


class FakeGenerator:
    """Returns a stored demo scenario under the requested id, or fails like the adapter."""

    def __init__(self, output: Scenario) -> None:
        self.output = output
        self.plans: list[GenerationPlan] = []
        self.failure: Exception | None = None

    def generate(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        self.plans.append(plan)
        if self.failure is not None:
            raise self.failure
        return self.output.model_copy(update={"id": scenario_id})

    def generate_reviewed(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        raise AssertionError("a learner's own scenario is never reviewed for the pool")

    def review(self, *_: object) -> ScenarioReview:
        raise AssertionError("a learner's own scenario is never reviewed for the pool")


class FakeAnalyzer:
    def __init__(self, verdict: str = "suspicious") -> None:
        self.verdict = verdict
        self.confidence = "low"
        self.summary = "Mixed signals."
        self.calls: list[tuple[MessageKind, str, CheckReport]] = []

    def analyze(self, kind: MessageKind, content: str, checks: CheckReport) -> Analysis:
        self.calls.append((kind, content, checks))
        return Analysis.model_validate(
            {
                "verdict": self.verdict,
                "confidence": self.confidence,
                "summary": self.summary,
                "indicators": [],
                "recommendedActions": ["Verify through a known channel."],
            }
        )


class AlwaysPhishing(Random):
    def random(self) -> float:
        return 0.0  # below PHISHING_SHARE, so every plan asks for a phishing scenario


class Harness:
    def __init__(
        self,
        quota: int = 3,
        global_quota: int = 10,
        audio_quota: int = 2,
        generated: str = "demo-voice-01",
        verdict: str = "suspicious",
    ) -> None:
        self.repo = FakeRepo()
        self.generator = FakeGenerator(POOL[generated])
        self.analyzer = FakeAnalyzer(verdict)
        self.audio = FakeAudio()
        self.now = NOW
        self.ids = iter(f"1b0c6f0e-0000-4000-8000-{n:012d}" for n in range(1, 100))
        self.sleeps: list[float] = []
        self.on_sleep: list[Callable[[], None]] = []  # run, in order, on each wait
        self.progression_store = FakeProgressionStore()
        quotas = QuotaPolicy(
            {
                QuotaKind.MODEL: QuotaLimits(per_user=quota, global_=global_quota),
                QuotaKind.AUDIO: QuotaLimits(per_user=audio_quota, global_=global_quota),
                QuotaKind.POOL: QuotaLimits(per_user=quota, global_=global_quota),
            }
        )
        self.progression = ProgressionService(
            store=self.progression_store,
            generator=self.generator,
            quota=QuotaGate(self.repo, quotas, lambda: self.now),
            clock=lambda: self.now,
            rng=AlwaysPhishing(),
            new_id=lambda: next(self.ids),
            sleep=self._sleep,
            audio=self.audio,
            filler_daily_quota=6,
        )
        self.service = TrainingService(
            demo=DemoPool(POOL.values()),
            repository=self.repo,
            generator=self.generator,
            analyzer=self.analyzer,
            audio=self.audio,
            quotas=quotas,
            progression=self.progression,
            clock=lambda: self.now,
            rng=AlwaysPhishing(),
            new_id=lambda: next(self.ids),
            sleep=self._sleep,
        )

    def _sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if self.on_sleep:
            self.on_sleep.pop(0)()


def test_demo_list_is_sorted_and_hides_answers() -> None:
    views = Harness().service.list_demo(ScenarioType.EMAIL)
    assert [v.id for v in views] == [f"demo-email-0{i}" for i in range(1, 6)]
    assert all(not hasattr(v, "answer") for v in views)


def test_demo_grading_and_unknown_demo() -> None:
    service = Harness().service
    assert service.grade_demo("demo-web-03", Verdict.LEGITIMATE).correct
    with pytest.raises(ScenarioNotFoundError):
        service.grade_demo("demo-web-99", Verdict.LEGITIMATE)


def test_generate_plans_from_profile_stores_full_scenario_and_returns_view() -> None:
    h = Harness()
    view = h.service.generate(USER, ScenarioType.VOICE)
    assert view.id == "1b0c6f0e-0000-4000-8000-000000000001"
    stored = h.repo.scenarios[(USER, view.id)]
    assert stored.scenario.answer is Verdict.PHISHING
    assert stored.scenario.view() == view
    assert stored.expires_at == NOW + SCENARIO_RETENTION
    [plan] = h.generator.plans
    assert plan.difficulty == 1
    assert plan.verdict is Verdict.PHISHING
    assert h.repo.quota[(USER, QuotaKind.MODEL, "2026-11-23")] == 1
    assert h.repo.quota[("GLOBAL", QuotaKind.MODEL, "2026-11-23")] == 1


def test_generate_passes_the_plan_and_a_fresh_id_to_the_generator() -> None:
    h = Harness()
    view = h.service.generate(USER, ScenarioType.VOICE)
    [plan] = h.generator.plans
    assert plan.scenario_type is ScenarioType.VOICE
    assert plan.organization.id  # the plan names the company
    assert view.id == "1b0c6f0e-0000-4000-8000-000000000001"


def test_the_plan_is_dated_by_the_injected_clock() -> None:
    h = Harness()
    h.now = datetime(2027, 3, 4, 23, 30, tzinfo=UTC)  # not the day the suite runs
    h.repo.consume_quota = lambda *_, **__: None  # type: ignore[method-assign]
    h.service.generate(USER, ScenarioType.EMAIL)
    [plan] = h.generator.plans
    assert plan.today == date(2027, 3, 4)
    assert plan.lookalike is not None  # a phishing plan carries the attacker's hosts


def test_unusable_model_output_stores_nothing_and_is_not_refunded() -> None:
    h = Harness(quota=2)
    h.generator.failure = ModelOutputError("regenerated scenario failed validation")
    with pytest.raises(ModelOutputError):
        h.service.generate(USER, ScenarioType.VOICE)
    assert h.repo.scenarios == {}
    # The unit stays spent: the model calls were made and paid for. Refunds would let a
    # systematic rejection turn the daily ceiling into unbounded paid calls.
    assert h.repo.quota[(USER, QuotaKind.MODEL, "2026-11-23")] == 1
    assert h.repo.quota[("GLOBAL", QuotaKind.MODEL, "2026-11-23")] == 1
    h.generator.failure = None
    h.service.generate(USER, ScenarioType.VOICE)
    with pytest.raises(QuotaExceededError):
        h.service.generate(USER, ScenarioType.VOICE)
    assert len(h.generator.plans) == 2


def test_generate_over_quota_raises_with_retry_after_and_skips_the_model() -> None:
    h = Harness(quota=1)
    h.service.generate(USER, ScenarioType.VOICE)
    with pytest.raises(QuotaExceededError) as raised:
        h.service.generate(USER, ScenarioType.VOICE)
    assert raised.value.retry_after_seconds == 3600
    assert (raised.value.kind, raised.value.scope) == (QuotaKind.MODEL, QuotaScope.USER)
    assert len(h.generator.plans) == 1


def test_global_quota_refuses_learners_under_their_own_limit() -> None:
    h = Harness(quota=2, global_quota=3)
    for user in (USER, USER, OTHER):
        h.service.generate(user, ScenarioType.VOICE)
    with pytest.raises(QuotaExceededError) as raised:
        h.service.generate(OTHER, ScenarioType.VOICE)
    assert raised.value.scope is QuotaScope.GLOBAL
    assert h.repo.quota[(OTHER, QuotaKind.MODEL, "2026-11-23")] == 1  # not incremented
    assert len(h.generator.plans) == 3


def _with_generated(h: Harness) -> Scenario:
    view = h.service.generate(USER, ScenarioType.VOICE)
    return h.repo.scenarios[(USER, view.id)].scenario


def test_submit_grades_records_and_updates_profile() -> None:
    h = Harness()
    scenario = _with_generated(h)
    result = h.service.submit(USER, scenario.id, Verdict.PHISHING)
    assert result.correct
    assert result.verdict is Verdict.PHISHING
    assert h.repo.attempts[(USER, scenario.id)].verdict is Verdict.PHISHING
    assert h.service.progress(USER).total_attempts == 1


def test_submit_repeat_returns_the_first_result() -> None:
    h = Harness()
    scenario = _with_generated(h)
    first = h.service.submit(USER, scenario.id, Verdict.PHISHING)
    again = h.service.submit(USER, scenario.id, Verdict.LEGITIMATE)
    assert again == first
    assert again.verdict is Verdict.PHISHING
    assert h.service.progress(USER).total_attempts == 1


def test_submit_race_with_another_request_returns_the_winner() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.race_attempt = Attempt(
        scenario_id=scenario.id,
        type=scenario.type,
        verdict=Verdict.LEGITIMATE,
        correct=False,
        attempted_at=NOW,
    )
    result = h.service.submit(USER, scenario.id, Verdict.PHISHING)
    assert (result.correct, result.verdict) == (False, Verdict.LEGITIMATE)


def test_expired_scenarios_are_not_found_even_before_ttl_deletes_them() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.now = NOW + SCENARIO_RETENTION - timedelta(seconds=1)
    assert h.service.submit(USER, scenario.id, Verdict.PHISHING).correct
    h.now = NOW + SCENARIO_RETENTION
    with pytest.raises(ScenarioNotFoundError):
        h.service.audio(USER, scenario.id)


def test_submit_retries_profile_conflicts() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.conflicts = MAX_SAVE_RETRIES - 1
    assert h.service.submit(USER, scenario.id, Verdict.PHISHING).correct
    # Backs off (with jitter) before each retry, never before the first write.
    assert len(h.sleeps) == MAX_SAVE_RETRIES - 1
    assert all(
        0 <= delay <= SAVE_CONFLICT_BACKOFF_SECONDS * 2**attempt
        for attempt, delay in enumerate(h.sleeps, start=1)
    )


def test_submit_without_conflicts_does_not_wait() -> None:
    h = Harness()
    scenario = _with_generated(h)
    assert h.service.submit(USER, scenario.id, Verdict.PHISHING).correct
    assert h.sleeps == []


def test_submit_gives_up_after_repeated_conflicts() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.conflicts = MAX_SAVE_RETRIES
    with pytest.raises(ServiceBusyError) as raised:
        h.service.submit(USER, scenario.id, Verdict.PHISHING)
    assert raised.value.retry_after_seconds == BUSY_RETRY_AFTER_SECONDS
    assert len(h.sleeps) == MAX_SAVE_RETRIES - 1


def test_submit_unknown_or_other_users_scenario_is_not_found() -> None:
    h = Harness()
    scenario = _with_generated(h)
    with pytest.raises(ScenarioNotFoundError):
        h.service.submit("someone-else", scenario.id, Verdict.PHISHING)
    with pytest.raises(ScenarioNotFoundError):
        h.service.submit(USER, "demo-email-01", Verdict.PHISHING)


def test_audio_synthesizes_once_and_counts_quota_only_when_it_does() -> None:
    h = Harness()
    scenario = _with_generated(h)
    first = h.service.audio(USER, scenario.id)
    second = h.service.audio(USER, scenario.id)
    assert first == second
    assert first.expires_in_seconds == 300
    assert first.url == f"https://bucket.example/{USER}/{scenario.id}?sig=1"
    assert isinstance(scenario.content, VoiceContent)
    assert h.audio.objects[f"{USER}/{scenario.id}"] == scenario.content.transcript
    assert h.repo.quota[(USER, QuotaKind.MODEL, "2026-11-23")] == 1
    assert h.repo.quota[(USER, QuotaKind.AUDIO, "2026-11-23")] == 1  # synthesis only


def test_audio_over_its_quota_does_not_synthesize() -> None:
    h = Harness(quota=1, audio_quota=1)
    first = _with_generated(h)
    h.service.audio(USER, first.id)
    h.repo.scenarios[(USER, "second-scenario")] = StoredScenario(
        first.model_copy(update={"id": "second-scenario"}), NOW + SCENARIO_RETENTION
    )
    with pytest.raises(QuotaExceededError) as raised:
        h.service.audio(USER, "second-scenario")
    assert raised.value.kind is QuotaKind.AUDIO
    assert list(h.audio.objects) == [f"{USER}/{first.id}"]


def _audio_quota(h: Harness) -> int:
    return h.repo.quota.get((USER, QuotaKind.AUDIO, "2026-11-23"), 0)


def test_audio_winner_holds_a_claim_that_outlives_the_function_timeout() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.service.audio(USER, scenario.id)
    _, expires_at = h.repo.claims[(USER, scenario.id)]
    assert expires_at == NOW + timedelta(seconds=AUDIO_CLAIM_SECONDS)
    assert AUDIO_CLAIM_SECONDS > 29  # a live synthesis is never taken over
    assert _audio_quota(h) == 1


def test_a_request_during_synthesis_does_not_synthesize_or_get_charged_twice() -> None:
    h = Harness()
    scenario = _with_generated(h)
    inner: list[BaseException] = []
    synthesize = h.audio.synthesize

    def synthesize_with_a_concurrent_request(owner: str, scenario_id: str, text: str) -> None:
        try:
            h.service.audio(USER, scenario.id)  # arrives while the winner is in Polly
        except ServiceBusyError as error:
            inner.append(error)
        synthesize(owner, scenario_id, text)

    h.audio.synthesize = synthesize_with_a_concurrent_request  # type: ignore[method-assign]
    h.service.audio(USER, scenario.id)
    assert len(inner) == 1
    assert len(h.audio.objects) == 1
    assert _audio_quota(h) == 1


def test_audio_loser_returns_the_url_if_the_clip_landed_after_it_lost_the_claim() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.claims[(USER, scenario.id)] = ("someone-else", NOW + timedelta(seconds=30))
    exists = h.audio.exists
    checks = []

    def landed_meanwhile(owner: str, scenario_id: str) -> bool:
        checks.append(1)
        if len(checks) == 2:  # the recheck after losing the claim
            h.audio.objects[f"{owner}/{scenario_id}"] = "x"
        return exists(owner, scenario_id)

    h.audio.exists = landed_meanwhile  # type: ignore[method-assign]
    link = h.service.audio(USER, scenario.id)
    assert link.url == f"https://bucket.example/{USER}/{scenario.id}?sig=1"
    assert _audio_quota(h) == 0
    assert h.sleeps == []


def test_audio_loser_never_waits_and_is_a_503_with_retry_after_and_not_charged() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.claims[(USER, scenario.id)] = ("someone-else", NOW + timedelta(seconds=30))
    with pytest.raises(ServiceBusyError) as raised:
        h.service.audio(USER, scenario.id)
    assert raised.value.retry_after_seconds == AUDIO_RETRY_AFTER_SECONDS
    assert h.sleeps == []
    assert h.audio.objects == {}
    assert _audio_quota(h) == 0
    assert h.repo.claims[(USER, scenario.id)][0] == "someone-else"


def test_an_expired_claim_is_taken_over() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.claims[(USER, scenario.id)] = ("crashed", NOW - timedelta(seconds=1))
    h.service.audio(USER, scenario.id)
    assert h.repo.claims[(USER, scenario.id)][0] != "crashed"
    assert len(h.audio.objects) == 1
    assert _audio_quota(h) == 1


def test_taking_over_an_expired_claim_after_the_clip_landed_pays_nothing() -> None:
    """A first request claims at second 0; a second finds no clip at second 28; the first
    saves the clip and finishes; at second 30 the second takes over the expired claim. It
    must find the clip, synthesize nothing, count nothing and free the claim."""
    h = Harness()
    scenario = _with_generated(h)
    h.repo.claims[(USER, scenario.id)] = ("first", NOW + timedelta(seconds=AUDIO_CLAIM_SECONDS))
    h.now = NOW + timedelta(seconds=28)
    claim, synthesize = h.repo.claim_audio, h.audio.synthesize
    syntheses: list[str] = []

    def first_finishes_then_claim(
        user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        synthesize(user_id, scenario_id, "the first request's clip")
        h.now = NOW + timedelta(seconds=AUDIO_CLAIM_SECONDS)
        return claim(user_id, scenario_id, token, h.now, h.now + (expires_at - now))

    def counted(owner: str, scenario_id: str, text: str) -> None:
        syntheses.append(scenario_id)
        synthesize(owner, scenario_id, text)

    h.repo.claim_audio = first_finishes_then_claim  # type: ignore[method-assign]
    h.audio.synthesize = counted  # type: ignore[method-assign]
    link = h.service.audio(USER, scenario.id)
    assert link.url == f"https://bucket.example/{USER}/{scenario.id}?sig=1"
    assert syntheses == []
    assert _audio_quota(h) == 0
    assert h.repo.claims[(USER, scenario.id)][1] <= h.now  # freed, not held for 30 s


def test_quota_refusal_releases_the_claim() -> None:
    h = Harness(quota=1, audio_quota=1)
    scenario = _with_generated(h)
    h.repo.quota[(USER, QuotaKind.AUDIO, "2026-11-23")] = 1  # already at the limit
    with pytest.raises(QuotaExceededError):
        h.service.audio(USER, scenario.id)
    _, expires_at = h.repo.claims[(USER, scenario.id)]
    assert expires_at <= h.now  # free again at once
    assert h.audio.objects == {}


def test_a_failed_synthesis_releases_the_claim() -> None:
    h = Harness()
    scenario = _with_generated(h)

    def fail(*_: object) -> None:
        raise RuntimeError("polly down")

    h.audio.synthesize = fail  # type: ignore[method-assign,assignment]
    with pytest.raises(RuntimeError):
        h.service.audio(USER, scenario.id)
    assert h.repo.claims[(USER, scenario.id)][1] <= h.now


def test_a_failing_release_does_not_hide_the_original_error() -> None:
    h = Harness(quota=1, audio_quota=1)
    scenario = _with_generated(h)
    h.repo.quota[(USER, QuotaKind.AUDIO, "2026-11-23")] = 1

    def broken(*_: object) -> None:
        raise OSError("storage down")

    h.repo.release_audio_claim = broken  # type: ignore[method-assign,assignment]
    with pytest.raises(QuotaExceededError):
        h.service.audio(USER, scenario.id)


def test_cached_audio_never_touches_the_claim() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.service.audio(USER, scenario.id)
    calls = h.repo.claim_calls
    h.service.audio(USER, scenario.id)
    assert h.repo.claim_calls == calls


def test_audio_for_non_voice_scenario_is_a_conflict() -> None:
    h = Harness(generated="demo-email-01")
    view = h.service.generate(USER, ScenarioType.EMAIL)
    with pytest.raises(NotAVoiceScenarioError):
        h.service.audio(USER, view.id)


def test_audio_for_unknown_scenario_is_not_found() -> None:
    with pytest.raises(ScenarioNotFoundError):
        Harness().service.audio(USER, "missing-scenario")


def test_analyze_counts_quota_and_passes_content_and_checks_through() -> None:
    h = Harness(quota=1)
    assert (
        h.service.analyze(USER, MessageKind.SMS, "Your parcel is held").verdict.value
        == "suspicious"
    )
    with pytest.raises(QuotaExceededError):
        h.service.analyze(USER, MessageKind.SMS, "again")
    [(kind, content, checks)] = h.analyzer.calls
    assert (kind, content) == (MessageKind.SMS, "Your parcel is held")
    assert checks.findings == ()


def test_analyze_applies_the_verdict_floor_to_the_model_answer() -> None:
    h = Harness(verdict="likely_legitimate")
    analysis = h.service.analyze(USER, MessageKind.URL, "https://bank.example@evil.test/")
    assert analysis.verdict is AnalysisVerdict.SUSPICIOUS
    assert analysis.summary == FLOOR_NOTE
    assert analysis.indicators[0].evidence == "https://bank.example@evil.test/"


def test_analyze_with_failed_checks_never_passes_a_safe_answer_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(analyzer_checks, "_run_checks", broken)
    h = Harness(verdict="likely_legitimate")
    h.analyzer.confidence, h.analyzer.summary = "high", "This message is safe."
    analysis = h.service.analyze(USER, MessageKind.EMAIL, "Your statement is ready.")
    [(_, _, report)] = h.analyzer.calls
    assert report.checks_failed
    assert (analysis.verdict, analysis.confidence) == (AnalysisVerdict.SUSPICIOUS, Level.LOW)
    assert analysis.summary == CHECKS_FAILED_NOTE
    assert analysis.recommended_actions == CHECKS_FAILED_ACTIONS


def test_progress_for_new_learner_is_empty() -> None:
    progress = Harness().service.progress(USER)
    assert progress.total_attempts == 0
    assert progress.weakest_indicators == ()
