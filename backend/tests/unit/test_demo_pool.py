import re
from collections import Counter

import pytest

from phishai.domain.demo import DemoPool, load_demo_pool
from phishai.domain.generation import GeneratedScenario, GenerationPlan, build_scenario
from phishai.domain.models import CONTENT_MODELS, Scenario, ScenarioType, Verdict, VoiceContent

POOL = load_demo_pool()
SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
HOST = re.compile(r"(?:https?://|@|\bwww\.)([a-z0-9.-]+)", re.IGNORECASE)
RESERVED_SUFFIXES = (".example", ".test", ".invalid", "example.com", "example.net", "example.org")
# Real brands the original content imitated. None may appear in the curated pool.
REAL_BRANDS = (
    "facebook",
    "faceboock",
    "amazon",
    "amaz0n",
    "microsoft",
    "paypal",
    "paypa1",
    "chase",
    "google",
    "calendly",
    "social security",
)


def _all_text(scenario: Scenario) -> str:
    return " ".join(str(v) for v in scenario.content.model_dump().values())


def test_pool_has_five_scenarios_per_type() -> None:
    assert len(POOL) == 15
    assert Counter(s.type for s in POOL) == dict.fromkeys(ScenarioType, 5)


@pytest.mark.parametrize("scenario_type", list(ScenarioType))
def test_each_type_mixes_phishing_and_legitimate(scenario_type: ScenarioType) -> None:
    answers = Counter(s.answer for s in POOL if s.type is scenario_type)
    assert answers[Verdict.PHISHING] >= 2
    assert answers[Verdict.LEGITIMATE] >= 2


def test_ids_are_unique_and_match_the_contract_pattern() -> None:
    ids = [s.id for s in POOL]
    assert len(set(ids)) == len(ids)
    assert all(SCENARIO_ID.fullmatch(i) for i in ids)


def test_difficulties_cover_the_whole_range() -> None:
    assert {s.difficulty for s in POOL} == {1, 2, 3, 4, 5}


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_every_host_uses_a_reserved_domain(scenario: Scenario) -> None:
    hosts = HOST.findall(_all_text(scenario))
    for host in hosts:
        assert host.lower().rstrip(".").endswith(RESERVED_SUFFIXES), host


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_no_real_brand_names(scenario: Scenario) -> None:
    text = (_all_text(scenario) + scenario.explanation).lower()
    for brand in REAL_BRANDS:
        assert brand not in text, brand


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_content_matches_type_and_explanation_is_present(scenario: Scenario) -> None:
    assert isinstance(scenario.content, CONTENT_MODELS[scenario.type])
    assert len(scenario.explanation) > 40


def test_pool_lookup_by_type_is_sorted_and_by_id_is_exact() -> None:
    pool = DemoPool(POOL)
    assert [s.id for s in pool.of_type(ScenarioType.VOICE)] == [
        f"demo-voice-0{i}" for i in range(1, 6)
    ]
    assert pool.get("demo-web-04") == next(s for s in POOL if s.id == "demo-web-04")
    assert pool.get("demo-web-99") is None


def test_pool_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        DemoPool([POOL[0], POOL[0]])


def test_voice_scenarios_ship_without_audio_until_recordings_are_verified() -> None:
    voice = [s.content for s in POOL if isinstance(s.content, VoiceContent)]
    assert voice
    assert all(c.audio_url is None for c in voice)


def test_phone_numbers_use_the_fictional_555_01xx_range() -> None:
    numbers = re.findall(r"555-\d{4}", " ".join(_all_text(s) for s in POOL))
    assert numbers
    assert all(re.fullmatch(r"555-01\d\d", n) for n in numbers)


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_demo_content_passes_the_generated_content_safety_checks(scenario: Scenario) -> None:
    generated = GeneratedScenario(
        content=scenario.content, red_flags=scenario.red_flags, explanation=scenario.explanation
    )
    plan = GenerationPlan(scenario.type, scenario.difficulty, scenario.answer, ())
    assert build_scenario(generated, plan, scenario.id) == scenario
