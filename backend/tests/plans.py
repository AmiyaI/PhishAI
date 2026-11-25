"""Generation plans and matching model output for tests.

Mailboxes are conspicuously synthetic ("fixture-only") and attacker hosts use the reserved
.test TLD, so no address here can belong to a real person or a real attacker. The real
company domains (paypal.com and so on) are deliberate: they are what the checks hold
scenarios to.
"""

import json
from datetime import date
from typing import Any

from phishai.domain.generation import GeneratedScenario, GenerationPlan
from phishai.domain.lookalikes import Lookalike, Technique
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import PRETEXTS, Identities, Pretext

TODAY = date(2026, 11, 23)
LOCAL_PART = "fixture-only"
IDENTITIES = Identities(
    learner_name="Priya",
    agent_name="Marcus Chen",
    sender_local_part=LOCAL_PART,
    caller_id="(312) 555-0142",
)
TARGETS = (IndicatorCategory.URGENCY_OR_THREAT, IndicatorCategory.LOOKALIKE_DOMAIN)
PRETEXTS_BY_ID = {p.id: p for p in PRETEXTS}
# A library pretext per channel and answer that fits every company used here.
DEFAULT_PRETEXTS = {
    (ScenarioType.EMAIL, Verdict.PHISHING): "email-pw-expiry-notice",
    (ScenarioType.EMAIL, Verdict.LEGITIMATE): "email-new-signin-alert",
    (ScenarioType.VOICE, Verdict.PHISHING): "voice-read-back-code",
    (ScenarioType.VOICE, Verdict.LEGITIMATE): "voice-support-case-callback",
    (ScenarioType.WEB, Verdict.PHISHING): "web-streaming-payment-failed",
    (ScenarioType.WEB, Verdict.LEGITIMATE): "web-signin-from-bookmark",
}


# Which companies play which channel, pinned so an unintended loss (a fact removed, an
# entry retired) fails the tests rather than shrinking the trainer silently. Calls: every company
# confirmed to place a call (bank fraud alerts) or to take calls at a line it publishes or
# a call back the customer asks for; Google, Spotify and Coinbase (whose own words say it
# never calls) only in the never-calls lane.
EVERY_COMPANY = frozenset(o.id for o in ORGANIZATIONS)
PLAYS = {
    # YouTube hires through Google's careers site and its account email is Google's (not
    # its email domains), and it has no other genuine email premise that shares a kind of
    # story with its phishing ones.
    ScenarioType.EMAIL: EVERY_COMPANY - {"youtube"},
    # A genuine page with a password field needs PASSWORD_SIGNIN, sourced to a page that
    # says the company signs in with a password. WhatsApp signs in with a code and has no
    # other genuine page premise; DHL's sign-ins are business portals off dhl.com; McAfee's
    # support pages render only by script (a fact is added only from a page that was read).
    ScenarioType.WEB: EVERY_COMPANY - {"dhl", "mcafee", "whatsapp"},
    ScenarioType.VOICE: frozenset(
        {
            "airbnb",
            "amazon",
            "americanexpress",
            "apple",
            "atandt",
            "bankofamerica",
            "cashapp",
            "chase",
            "discover",
            "doordash",
            "etsy",
            "fedex",
            "gusto",
            "intuit",
            "microsoft",
            "netflix",
            "norton",
            "paypal",
            "robinhood",
            "target",
            "ups",
            "usps",
            "verizon",
            "wellsfargo",
        }
    ),
}


def pretext(pretext_id: str) -> Pretext:
    return PRETEXTS_BY_ID[pretext_id]


def attacker(  # noqa: PLR0911 (one return per technique)
    organization: str, technique: Technique = Technique.COMBO
) -> Lookalike:
    """A planned attacker host for tests, on the reserved .test TLD."""
    token = ORGANIZATIONS_BY_ID[organization].brand_token
    combo = f"{token}-secure-login.test"
    match technique:
        case Technique.SUBDOMAIN:
            host = f"{ORGANIZATIONS_BY_ID[organization].primary_domain}.secure-login.test"
            return Lookalike(technique, host, host, f"{host}: a subdomain trick")
        case Technique.PATH:
            return Lookalike(technique, "secure-login.test", "secure-login.test", "path")
        case Technique.GENERIC:
            return Lookalike(technique, "secure-login.test", "secure-login.test", "generic")
        case Technique.HOSTED:
            host = "secure-login.pages-host.test"
            return Lookalike(technique, "login-secure.test", host, "a hosting service")
        case Technique.IP_ADDRESS:
            return Lookalike(technique, combo, "203.0.113.27", "an IP address")
        case Technique.HOMOGLYPH:
            host = "\u0440aypal-secure-login.test"  # a Cyrillic er for the p
            return Lookalike(technique, host, host, "a lookalike letter")
        case _:
            return Lookalike(technique, combo, combo, f"{combo}: a combo domain")


def plan(
    scenario_type: ScenarioType = ScenarioType.EMAIL,
    verdict: Verdict = Verdict.PHISHING,
    organization: str = "paypal",
    difficulty: int = 3,
    targets: tuple[IndicatorCategory, ...] = TARGETS,
    *,
    technique: Technique = Technique.COMBO,
    pretext_id: str | None = None,
) -> GenerationPlan:
    phishing = verdict is Verdict.PHISHING
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=difficulty,
        verdict=verdict,
        targets=targets,
        organization=ORGANIZATIONS_BY_ID[organization],
        pretext=pretext(pretext_id or DEFAULT_PRETEXTS[(scenario_type, verdict)]),
        identities=IDENTITIES,
        lookalike=attacker(organization, technique) if phishing else None,
        today=TODAY,
    )


PHISHING_EMAIL: dict[str, Any] = {
    "content": {
        "fromName": "PayPal Security",
        "fromAddress": "fixture-only@paypal-secure-login.test",
        "subject": "Unusual sign in on your account",
        "body": "Your account will be limited today unless you confirm your login. "
        "Call (312) 555-0142 with questions.",
        "linkText": "Confirm now",
        "linkUrl": "https://paypal-secure-login.test/confirm",
    },
    "redFlags": [
        {"category": "urgency_or_threat", "evidence": "Your account will be limited today"},
        {"category": "lookalike_domain", "evidence": "paypal-secure-login.test"},
        {"category": "credential_request", "evidence": "Confirm now"},
    ],
    "explanation": "The link goes to paypal-secure-login.test, not paypal.com.",
}
LEGITIMATE_EMAIL: dict[str, Any] = {
    "content": {
        "fromName": "PayPal",
        "fromAddress": "fixture-only@paypal.com",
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
        {"category": "code_request", "evidence": "Read me the code we just texted you"},
        {"category": "urgency_or_threat", "evidence": "right now"},
    ],
    "explanation": "Banks never ask you to read back a one-time code.",
}
PHISHING_WEB: dict[str, Any] = {
    "content": {
        "url": "https://netflix-secure-login.test/account",
        "pageTitle": "Update your payment",
        "brandName": "Netflix",
        "formFields": ["Email", "Password", "Card number"],
        "submitLabel": "Update",
        "notice": "Your membership is on hold.",
    },
    "redFlags": [
        {"category": "lookalike_domain", "evidence": "netflix-secure-login.test"},
        {"category": "credential_request", "evidence": "Password"},
        {"category": "payment_or_gift_card_request", "evidence": "Card number"},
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


# The ask of PHISHING_EMAIL: every phishing scenario names what it asks for.
ASK_FLAG = {"category": "credential_request", "evidence": "Confirm now"}


def with_flags(base: dict[str, Any], flags: list[dict[str, str]]) -> GeneratedScenario:
    data = json.loads(json.dumps(base))
    data["redFlags"] = flags
    return GeneratedScenario.model_validate(data)
