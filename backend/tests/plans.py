"""Generation plans and matching model output for tests."""

import json
from typing import Any

from phishai.domain.generation import GeneratedScenario, GenerationPlan
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import Identities

IDENTITIES = Identities(
    learner_name="Priya",
    agent_name="Marcus Chen",
    sender_local_part="security-team",
    caller_id="(312) 555-0142",
)
TARGETS = (IndicatorCategory.URGENCY_OR_THREAT, IndicatorCategory.LOOKALIKE_DOMAIN)


def plan(
    scenario_type: ScenarioType = ScenarioType.EMAIL,
    verdict: Verdict = Verdict.PHISHING,
    organization: str = "paypal",
    difficulty: int = 3,
    targets: tuple[IndicatorCategory, ...] = TARGETS,
) -> GenerationPlan:
    phishing = verdict is Verdict.PHISHING
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=difficulty,
        verdict=verdict,
        targets=targets,
        organization=ORGANIZATIONS_BY_ID[organization],
        pretext="an alert about a sign in from an unrecognized device",
        identities=IDENTITIES,
        lookalike="a typosquat" if phishing else None,
    )


PHISHING_EMAIL: dict[str, Any] = {
    "content": {
        "fromName": "PayPal Security",
        "fromAddress": "security-team@paypa1-secure.com",
        "subject": "Unusual sign in on your account",
        "body": "Your account will be limited today unless you confirm your login. "
        "Call (312) 555-0142 with questions.",
        "linkText": "Confirm now",
        "linkUrl": "https://paypa1-secure.com/confirm",
    },
    "redFlags": [
        {"category": "urgency_or_threat", "evidence": "Your account will be limited today"},
        {"category": "lookalike_domain", "evidence": "paypa1-secure.com"},
    ],
    "explanation": "The link goes to paypa1-secure.com, not paypal.com.",
}
LEGITIMATE_EMAIL: dict[str, Any] = {
    "content": {
        "fromName": "PayPal",
        "fromAddress": "service@paypal.com",
        "subject": "Your password was changed",
        "body": "Hi Priya, your PayPal password was changed today. If this was not you, "
        "go to paypal.com and contact us from the Help Center.",
    },
    "redFlags": [],
    "explanation": "It comes from paypal.com and asks for nothing.",
}
PHISHING_VOICE: dict[str, Any] = {
    "content": {
        "callerId": "(312) 555-0142",
        "claimedIdentity": "Chase fraud department",
        "transcript": "This is Marcus from Chase. Read me the code we just texted you right now.",
    },
    "redFlags": [
        {"category": "credential_request", "evidence": "Read me the code we just texted you"},
        {"category": "urgency_or_threat", "evidence": "right now"},
    ],
    "explanation": "Banks never ask you to read back a one-time code.",
}
PHISHING_WEB: dict[str, Any] = {
    "content": {
        "url": "https://netflix-billing-update.com/account",
        "pageTitle": "Update your payment",
        "brandName": "Netflix",
        "formFields": ["Email", "Password", "Card number"],
        "submitLabel": "Update",
        "notice": "Your membership is on hold.",
    },
    "redFlags": [
        {"category": "lookalike_domain", "evidence": "netflix-billing-update.com"},
        {"category": "credential_request", "evidence": "Password"},
    ],
    "explanation": "Netflix pages live on netflix.com.",
}


def generated(base: dict[str, Any], **content: Any) -> GeneratedScenario:
    """The model output `base`, with content fields replaced (None removes one)."""
    data = json.loads(json.dumps(base))
    for name, value in content.items():
        if value is None:
            data["content"].pop(name, None)
        else:
            data["content"][name] = value
    return GeneratedScenario.model_validate(data)


def with_flags(base: dict[str, Any], flags: list[dict[str, str]]) -> GeneratedScenario:
    data = json.loads(json.dumps(base))
    data["redFlags"] = flags
    return GeneratedScenario.model_validate(data)
