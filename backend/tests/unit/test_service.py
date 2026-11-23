from datetime import UTC, datetime
from random import Random

import pytest

from phishai.domain.analysis import Analysis, MessageKind
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import (
    ModelOutputError,
    NotAVoiceScenarioError,
    QuotaExceededError,
    ScenarioNotFoundError,
)
from phishai.domain.generation import GeneratedScenario, GenerationPlan
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioType, Verdict, VoiceContent
from phishai.domain.profile import LearnerProfile
from phishai.ports import AttemptAlreadyRecordedError, ProfileVersionConflictError
from phishai.service import MAX_SAVE_RETRIES, TrainingService

POOL = {s.id: s for s in load_demo_pool()}
NOW = datetime(2026, 11, 23, 23, 0, tzinfo=UTC)
USER = "user-1"


class FakeRepo:
    def __init__(self) -> None:
        self.demo = dict(POOL)
        self.scenarios: dict[tuple[str, str], Scenario] = {}
        self.attempts: dict[tuple[str, str], Attempt] = {}
        self.profiles: dict[str, LearnerProfile] = {}
        self.quota: dict[tuple[str, str], int] = {}
        self.conflicts = 0
        self.race_attempt: Attempt | None = None

    def list_demo(self, scenario_type: ScenarioType) -> list[Scenario]:
        return [s for s in reversed(self.demo.values()) if s.type is scenario_type]

    def get_demo(self, scenario_id: str) -> Scenario | None:
        return self.demo.get(scenario_id)

    def get_scenario(self, user_id: str, scenario_id: str) -> Scenario | None:
        return self.scenarios.get((user_id, scenario_id))

    def put_scenario(self, user_id: str, scenario: Scenario) -> None:
        self.scenarios[(user_id, scenario.id)] = scenario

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

    def consume_quota(self, user_id: str, day: str, limit: int, expires_at: int) -> bool:
        assert day == "2026-11-23"
        assert expires_at == int(datetime(2026, 11, 25, tzinfo=UTC).timestamp())
        used = self.quota.get((user_id, day), 0)
        if used >= limit:
            return False
        self.quota[(user_id, day)] = used + 1
        return True


class FakeGenerator:
    def __init__(self, output: GeneratedScenario) -> None:
        self.output = output
        self.plans: list[GenerationPlan] = []

    def generate(self, plan: GenerationPlan) -> GeneratedScenario:
        self.plans.append(plan)
        return self.output


class FakeAnalyzer:
    def __init__(self) -> None:
        self.calls: list[tuple[MessageKind, str]] = []

    def analyze(self, kind: MessageKind, content: str) -> Analysis:
        self.calls.append((kind, content))
        return Analysis.model_validate(
            {
                "verdict": "suspicious",
                "confidence": "low",
                "summary": "Mixed signals.",
                "indicators": [],
                "recommendedActions": ["Verify through a known channel."],
            }
        )


class FakeAudio:
    url_ttl_seconds = 300

    def __init__(self) -> None:
        self.objects: dict[str, str] = {}

    def exists(self, user_id: str, scenario_id: str) -> bool:
        return f"{user_id}/{scenario_id}" in self.objects

    def synthesize(self, user_id: str, scenario_id: str, text: str) -> None:
        self.objects[f"{user_id}/{scenario_id}"] = text

    def presign(self, user_id: str, scenario_id: str) -> str:
        return f"https://bucket.example/{user_id}/{scenario_id}?sig=1"


def _generated(scenario_id: str) -> GeneratedScenario:
    source = POOL[scenario_id]
    return GeneratedScenario(
        content=source.content, red_flags=source.red_flags, explanation=source.explanation
    )


class AlwaysPhishing(Random):
    def random(self) -> float:
        return 0.0  # below PHISHING_SHARE, so every plan asks for a phishing scenario


class Harness:
    def __init__(self, quota: int = 3, generated: str = "demo-voice-01") -> None:
        self.repo = FakeRepo()
        self.generator = FakeGenerator(_generated(generated))
        self.analyzer = FakeAnalyzer()
        self.audio = FakeAudio()
        self.ids = iter(
            ["1b0c6f0e-0000-4000-8000-00000000000a", "1b0c6f0e-0000-4000-8000-00000000000b"]
        )
        self.service = TrainingService(
            repository=self.repo,
            generator=self.generator,
            analyzer=self.analyzer,
            audio=self.audio,
            daily_quota=quota,
            clock=lambda: NOW,
            rng=AlwaysPhishing(),
            new_id=lambda: next(self.ids),
        )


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
    assert view.id == "1b0c6f0e-0000-4000-8000-00000000000a"
    stored = h.repo.scenarios[(USER, view.id)]
    assert stored.answer is Verdict.PHISHING
    assert stored.view() == view
    [plan] = h.generator.plans
    assert plan.difficulty == 1
    assert plan.verdict is Verdict.PHISHING
    assert h.repo.quota[(USER, "2026-11-23")] == 1


def test_generate_rejects_model_output_that_breaks_the_plan() -> None:
    h = Harness(generated="demo-voice-04")  # legitimate output for a phishing plan
    with pytest.raises(ModelOutputError):
        h.service.generate(USER, ScenarioType.VOICE)
    assert h.repo.scenarios == {}


def test_generate_over_quota_raises_with_retry_after_and_skips_the_model() -> None:
    h = Harness(quota=1)
    h.service.generate(USER, ScenarioType.VOICE)
    with pytest.raises(QuotaExceededError) as raised:
        h.service.generate(USER, ScenarioType.VOICE)
    assert raised.value.retry_after_seconds == 3600
    assert len(h.generator.plans) == 1


def _with_generated(h: Harness) -> Scenario:
    view = h.service.generate(USER, ScenarioType.VOICE)
    return h.repo.scenarios[(USER, view.id)]


def test_submit_grades_records_and_updates_profile() -> None:
    h = Harness()
    scenario = _with_generated(h)
    result = h.service.submit(USER, scenario.id, Verdict.PHISHING)
    assert result.correct
    assert h.repo.attempts[(USER, scenario.id)].verdict is Verdict.PHISHING
    assert h.service.progress(USER).total_attempts == 1


def test_submit_repeat_returns_the_first_result() -> None:
    h = Harness()
    scenario = _with_generated(h)
    first = h.service.submit(USER, scenario.id, Verdict.PHISHING)
    again = h.service.submit(USER, scenario.id, Verdict.LEGITIMATE)
    assert again == first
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
    assert h.service.submit(USER, scenario.id, Verdict.PHISHING).correct is False


def test_submit_retries_profile_conflicts() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.conflicts = MAX_SAVE_RETRIES - 1
    assert h.service.submit(USER, scenario.id, Verdict.PHISHING).correct


def test_submit_gives_up_after_repeated_conflicts() -> None:
    h = Harness()
    scenario = _with_generated(h)
    h.repo.conflicts = MAX_SAVE_RETRIES
    with pytest.raises(RuntimeError, match="concurrent"):
        h.service.submit(USER, scenario.id, Verdict.PHISHING)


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
    assert h.repo.quota[(USER, "2026-11-23")] == 2  # one generate + one synthesis


def test_audio_over_quota_does_not_synthesize() -> None:
    h = Harness(quota=1)
    scenario = _with_generated(h)
    with pytest.raises(QuotaExceededError):
        h.service.audio(USER, scenario.id)
    assert h.audio.objects == {}


def test_audio_for_non_voice_scenario_is_a_conflict() -> None:
    h = Harness(generated="demo-email-01")
    view = h.service.generate(USER, ScenarioType.EMAIL)
    with pytest.raises(NotAVoiceScenarioError):
        h.service.audio(USER, view.id)


def test_audio_for_unknown_scenario_is_not_found() -> None:
    with pytest.raises(ScenarioNotFoundError):
        Harness().service.audio(USER, "missing-scenario")


def test_analyze_counts_quota_and_passes_content_through() -> None:
    h = Harness(quota=1)
    assert (
        h.service.analyze(USER, MessageKind.SMS, "Your parcel is held").verdict.value
        == "suspicious"
    )
    with pytest.raises(QuotaExceededError):
        h.service.analyze(USER, MessageKind.SMS, "again")
    assert h.analyzer.calls == [(MessageKind.SMS, "Your parcel is held")]


def test_progress_for_new_learner_is_empty() -> None:
    progress = Harness().service.progress(USER)
    assert progress.total_attempts == 0
    assert progress.weakest_indicators == ()
