"""Sample generated scenarios, built from model output by the real validation.

The model quotes red flag evidence with its own typography, case and spacing. The scenario
that is stored and returned carries the content's own words instead, so the site can
highlight every flag. tests/fixtures/generated_scenarios.json holds what build_scenario
makes of these samples; the frontend's tests read it and check that every red flag
highlights. Run with UPDATE_FIXTURES=1 to rewrite it after a deliberate change.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from phishai.domain.generation import GeneratedScenario, GenerationPlan
from phishai.domain.lookalikes import Technique
from phishai.domain.models import ScenarioType, Verdict
from tests.plans import PHISHING_EMAIL, PHISHING_VOICE, PHISHING_WEB, build, plan, structured

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "generated_scenarios.json"
RIGHT_QUOTE, LEFT_DOUBLE, RIGHT_DOUBLE = "\u2019", "\u201c", "\u201d"


def _sample(
    base: dict[str, Any], content: dict[str, Any], flags: list[list[str]]
) -> dict[str, Any]:
    return {
        **{k: v for k, v in base.items() if k != "requests"},  # the sample's flags' requests
        "content": {**base["content"], **content},
        "redFlags": [{"category": c, "evidence": e} for c, e in flags],
    }


SAMPLES: list[tuple[str, GenerationPlan, dict[str, Any]]] = [
    (
        "gen-email-0001",
        plan(),
        _sample(
            PHISHING_EMAIL,
            {
                "body": "Your account will be limited today unless you confirm your login.\n"
                f"We can{RIGHT_QUOTE}t hold it open. Call (312) 555-0142 with questions."
            },
            [
                ["credential_request", "Confirm your LOGIN"],
                # One flag per category (content_quality.flag_problem); the evidence
                # is written with a straight apostrophe where the content has a curly one.
                ["urgency_or_threat", "We can't hold it open."],
                ["lookalike_domain", f"{LEFT_DOUBLE}paypal-secure-login.test{RIGHT_DOUBLE}"],
                ["sender_mismatch", "fixture-only@paypal-secure-login.test"],
            ],
        ),
    ),
    (
        "gen-voice-0001",
        plan(ScenarioType.VOICE, organization="chase"),
        _sample(
            PHISHING_VOICE,
            {
                "transcript": "This is Marcus from Chase. Read me the code we just texted\n"
                "you right now, or we can\u2019t stop the transfer."
            },
            [
                ["code_request", "read me the code we just texted you"],
                ["urgency_or_threat", "\u201cwe can't stop the transfer.\u201d"],
            ],
        ),
    ),
    (
        "gen-web-0001",
        plan(ScenarioType.WEB, organization="netflix", technique=Technique.PATH),
        _sample(
            PHISHING_WEB,
            {"url": "https://secure-login.test/netflix/account"},
            [
                ["suspicious_link", "https://secure-login.test/netflix/account"],
                ["payment_or_gift_card_request", "card number"],
                ["urgency_or_threat", "'membership is on hold.'"],
            ],
        ),
    ),
]


def _built() -> list[dict[str, Any]]:
    return [
        # What the API side of a stored scenario carries: its structure and review stay
        # on the server, so the fixture the site reads leaves them out.
        build(
            GeneratedScenario.model_validate(structured(output)), sample_plan, scenario_id
        ).model_dump(mode="json", exclude_none=True, exclude={"structure", "review"})
        for scenario_id, sample_plan, output in SAMPLES
    ]


def test_the_fixture_is_what_validation_builds_from_the_samples() -> None:
    built = _built()
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(FIXTURE.read_text()) == built


@pytest.mark.parametrize("scenario", _built(), ids=lambda s: s["id"])
def test_every_sample_flag_is_a_literal_excerpt(scenario: dict[str, Any]) -> None:
    content = scenario["content"]
    fields = [v for v in content.values() if isinstance(v, str)] + content.get("formFields", [])
    assert scenario["answer"] == Verdict.PHISHING.value
    for flag in scenario["redFlags"]:
        assert any(flag["evidence"] in field for field in fields), flag["evidence"]
