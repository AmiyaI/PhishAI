import json
import re
from collections import Counter
from importlib.resources import files
from urllib.parse import urlsplit

import pytest

from phishai.domain.demo import DemoPool, load_demo_pool
from phishai.domain.models import (
    CONTENT_MODELS,
    EmailContent,
    Scenario,
    ScenarioType,
    Verdict,
    WebContent,
)

POOL = load_demo_pool()
COMPANIES = json.loads(files("phishai.data").joinpath("demo_companies.json").read_bytes())
SCENARIO_ID = re.compile(r"^[a-z0-9-]{8,64}$")
HOST = re.compile(
    r"(?:https?://|@|\bwww\.)([a-z0-9.-]+)|\b([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|gov))\b",
    re.IGNORECASE,
)


def _all_text(scenario: Scenario) -> str:
    return " ".join(str(v) for v in scenario.content.model_dump().values())


def _is_true_host(scenario: Scenario, host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith(f".{d}") for d in COMPANIES[scenario.id]["trueDomains"])


def _linked_hosts(scenario: Scenario) -> list[str]:
    """Hosts that show where a scenario really comes from or leads: sender, link and page address.

    Display text, such as a link label that shows a different address, is not included.
    """
    content = scenario.content
    values: list[str] = []
    if isinstance(content, EmailContent):
        values += [content.from_address, content.link_url or ""]
    elif isinstance(content, WebContent):
        values.append(content.url)
    hosts = [urlsplit(v).hostname or v.rpartition("@")[2] for v in values if v]
    return [h for h in hosts if h]


def _text_hosts(scenario: Scenario) -> list[str]:
    return [a or b for a, b in HOST.findall(_all_text(scenario))]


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


def test_phone_numbers_use_the_fictional_555_01xx_range() -> None:
    numbers = re.findall(r"555-\d{4}", " ".join(_all_text(s) for s in POOL))
    assert numbers
    assert all(re.fullmatch(r"555-01\d\d", n) for n in numbers)


def test_every_scenario_records_its_company_slug_and_true_domains() -> None:
    assert set(COMPANIES) == {s.id for s in POOL}
    for company in COMPANIES.values():
        assert company["company"]
        # The company's Simple Icons slug, or null when it has none.
        assert company["slug"] is None or re.fullmatch(r"[a-z0-9]+", company["slug"])
        assert company["trueDomains"]
        assert all(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d) for d in company["trueDomains"])


def test_a_company_has_one_slug_everywhere() -> None:
    slugs: dict[str, str | None] = {}
    for company in COMPANIES.values():
        assert slugs.setdefault(company["company"], company["slug"]) == company["slug"]


def test_no_company_is_used_twice_in_a_channel() -> None:
    for scenario_type in ScenarioType:
        names = [COMPANIES[s.id]["company"] for s in POOL if s.type is scenario_type]
        assert len(set(names)) == len(names), scenario_type


@pytest.mark.parametrize(
    "scenario", [s for s in POOL if s.answer is Verdict.PHISHING], ids=lambda s: s.id
)
def test_phishing_never_uses_the_companys_true_domain(scenario: Scenario) -> None:
    hosts = _linked_hosts(scenario)
    assert hosts or scenario.type is ScenarioType.VOICE
    assert not [h for h in hosts if _is_true_host(scenario, h)]


@pytest.mark.parametrize(
    "scenario", [s for s in POOL if s.answer is Verdict.LEGITIMATE], ids=lambda s: s.id
)
def test_legitimate_always_uses_the_companys_true_domain(scenario: Scenario) -> None:
    hosts = _linked_hosts(scenario) + _text_hosts(scenario)
    assert hosts or scenario.type is ScenarioType.VOICE
    assert all(_is_true_host(scenario, h) for h in hosts), hosts


@pytest.mark.parametrize("scenario", POOL, ids=lambda s: s.id)
def test_demo_content_is_plain_text_with_web_links_only(scenario: Scenario) -> None:
    text = _all_text(scenario)
    schemes = re.findall(r"\b([a-z][a-z0-9+.-]*)://", text, re.IGNORECASE)
    assert {s.lower() for s in schemes} <= {"http", "https"}
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)
