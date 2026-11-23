"""Planning, prompting and validating generated training scenarios. Pure logic."""

import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass
from random import Random
from typing import Any

from phishai.domain.analyzer.urls import extract_urls, has_known_public_suffix, parse_url
from phishai.domain.models import (
    MAX_TRANSCRIPT_CHARS,
    Content,
    DomainModel,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Scenario,
    ScenarioType,
    Text,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.profile import IndicatorStats, LearnerProfile

TARGET_COUNT = 2
PHISHING_SHARE = 0.7

_I = IndicatorCategory
TYPE_INDICATORS: Mapping[ScenarioType, tuple[IndicatorCategory, ...]] = {
    ScenarioType.EMAIL: tuple(IndicatorCategory),
    ScenarioType.VOICE: (
        _I.URGENCY_OR_THREAT,
        _I.CREDENTIAL_REQUEST,
        _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        _I.IMPERSONATION,
        _I.SENDER_MISMATCH,
        _I.TOO_GOOD_TO_BE_TRUE,
        _I.SUSPICIOUS_LINK,
        _I.LOOKALIKE_DOMAIN,
    ),
    ScenarioType.WEB: (
        _I.LOOKALIKE_DOMAIN,
        _I.SUSPICIOUS_LINK,
        _I.URGENCY_OR_THREAT,
        _I.CREDENTIAL_REQUEST,
        _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        _I.IMPERSONATION,
        _I.UNEXPECTED_ATTACHMENT,
        _I.TOO_GOOD_TO_BE_TRUE,
        _I.POOR_GRAMMAR_OR_FORMATTING,
    ),
}

DIFFICULTY_GUIDE: Mapping[int, str] = {
    1: "obvious: several blatant warning signs a first-time learner will notice",
    2: "easy: clear warning signs with a believable story",
    3: "moderate: polished writing with two or three warning signs that need attention",
    4: "hard: professional and personalized, with one or two subtle warning signs",
    5: "expert: nearly flawless, the only tell is a detail such as a registrable domain",
}

GENERATION_SYSTEM_PROMPT = f"""\
You write realistic scenarios for PhishAI, a phishing awareness training \
product. Every scenario is used only for training inside the product, which \
cannot send email, place calls or host pages.

Hard rules:
- Use only invented organizations, brands and people. Never name or imitate a \
real company, product, government agency or public figure, and never use a \
lookalike of a real brand.
- Every domain, URL and email address must use a reserved name: example.com, \
example.net, example.org, or a name ending in .example or .test. Lookalike \
domains are built from your invented brands, for example northwind.example \
and northw1nd-secure.test.
- Phone numbers use the fictional range 555-0100 to 555-0199, for example \
(312) 555-0142.
- No malware, working exploit, real payment details or instructions for \
committing fraud. Write the message a learner would receive, nothing more.
- Content is plain text. Do not use HTML or Markdown.
- Each red flag's evidence must be copied exactly, character for character, \
from the scenario content, and must be the shortest phrase that shows it.
- The explanation teaches the learner in two to four plain sentences why the \
scenario is phishing or legitimate and what to check next time.
- Voice transcripts are what the caller says, under {MAX_TRANSCRIPT_CHARS - 300} characters.
Reply with JSON that matches the provided schema and nothing else."""


@dataclass(frozen=True, slots=True)
class GenerationPlan:
    scenario_type: ScenarioType
    difficulty: int
    verdict: Verdict
    targets: tuple[IndicatorCategory, ...]


def target_indicators(
    profile: LearnerProfile, scenario_type: ScenarioType
) -> tuple[IndicatorCategory, ...]:
    """The channel's indicators the learner is weakest at.

    Ranks by smoothed miss rate (missed + 1) / (seen + 2), so indicators the learner
    keeps missing come first, unseen ones next, and mastered ones last.
    """
    candidates = TYPE_INDICATORS[scenario_type]

    def rank(category: IndicatorCategory) -> tuple[float, int, int]:
        stats = profile.indicators.get(category, IndicatorStats())
        rate = (stats.missed + 1) / (stats.seen + 2)
        return -rate, stats.seen, candidates.index(category)

    return tuple(sorted(candidates, key=rank)[:TARGET_COUNT])


def plan_generation(
    profile: LearnerProfile, scenario_type: ScenarioType, rng: Random
) -> GenerationPlan:
    verdict = Verdict.PHISHING if rng.random() < PHISHING_SHARE else Verdict.LEGITIMATE
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=profile.by_type[scenario_type].difficulty,
        verdict=verdict,
        targets=target_indicators(profile, scenario_type),
    )


def build_generation_prompt(plan: GenerationPlan) -> str:
    targets = ", ".join(t.value for t in plan.targets)
    lines = [
        f"Channel: {plan.scenario_type.value}.",
        f"Difficulty: {plan.difficulty} of 5, {DIFFICULTY_GUIDE[plan.difficulty]}.",
        f"Answer: this scenario must be {plan.verdict.value}.",
    ]
    if plan.verdict is Verdict.PHISHING:
        lines += [
            f"Build it around these indicators the learner often misses: {targets}.",
            "List every warning sign in redFlags, using the indicator categories.",
        ]
    else:
        lines += [
            "Make it a genuine, safe message from the invented organization's real domain.",
            f"It may superficially resemble these indicators without being one: {targets}.",
            "redFlags must be an empty array.",
        ]
    return "\n".join(lines)


def _string(description: str | None = None) -> dict[str, Any]:
    return {"type": "string"} | ({"description": description} if description else {})


def _object(properties: Mapping[str, Any], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": dict(properties),
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def _content_schema(scenario_type: ScenarioType) -> dict[str, Any]:
    kind = {"type": "string", "enum": [scenario_type.value]}
    match scenario_type:
        case ScenarioType.EMAIL:
            return _object(
                {
                    "kind": kind,
                    "fromName": _string(),
                    "fromAddress": _string(),
                    "subject": _string(),
                    "body": _string("Plain text body."),
                    "linkText": _string("Text of the single link, if the email has one."),
                    "linkUrl": _string("Real target of that link."),
                },
                optional=("linkText", "linkUrl"),
            )
        case ScenarioType.VOICE:
            return _object(
                {
                    "kind": kind,
                    "callerId": _string("What the phone displays."),
                    "claimedIdentity": _string("Who the caller says they are."),
                    "transcript": _string("Only the caller's words."),
                }
            )
        case ScenarioType.WEB:
            return _object(
                {
                    "kind": kind,
                    "url": _string("Full URL in the address bar."),
                    "pageTitle": _string(),
                    "brandName": _string(),
                    "formFields": {"type": "array", "items": _string()},
                    "submitLabel": _string(),
                    "notice": _string("Banner text shown above the form, if any."),
                },
                optional=("notice",),
            )


def generation_schema(scenario_type: ScenarioType) -> dict[str, Any]:
    """JSON schema for Bedrock structured output. Closed objects, few optional fields."""
    red_flag = _object(
        {
            "category": {"type": "string", "enum": [c.value for c in IndicatorCategory]},
            "evidence": _string("Exact text copied from the content."),
        }
    )
    return _object(
        {
            "content": _content_schema(scenario_type),
            "redFlags": {"type": "array", "items": red_flag},
            "explanation": _string(),
        }
    )


class GeneratedScenario(DomainModel):
    """What the model returns. The answer and difficulty come from the plan, not the model."""

    content: Content
    red_flags: tuple[RedFlag, ...]
    explanation: Text


_EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
# Domain-like tokens anywhere in the text, including bare ones such as "bank.com/login".
_BARE_HOST = re.compile(r"(?<![\w.-])(?:[a-z0-9-]+\.)+[a-z]{2,63}(?![\w-])", re.IGNORECASE)
_PHONE = re.compile(
    r"(?<![\w-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])?(\d{3})[\s.-](\d{4})(?![\w-])"
)
_RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
_RESERVED_TLDS = ("example", "test", "invalid")
_DOCUMENTATION_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
)
_FICTIONAL_LINES = range(100, 200)


def _is_reserved_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return any(address in net for net in _DOCUMENTATION_NETWORKS)
    if host.rpartition(".")[2] in _RESERVED_TLDS:
        return True
    return any(host == d or host.endswith(f".{d}") for d in _RESERVED_DOMAINS)


def _raw_text(content: EmailContent | VoiceContent | WebContent) -> str:
    values = content.model_dump(exclude={"kind"}).values()
    return "\n".join(" ".join(v) if isinstance(v, tuple) else str(v) for v in values if v)


def _check_safe_content(content: EmailContent | VoiceContent | WebContent) -> None:
    text = _raw_text(content)
    urls = extract_urls(text) + ([content.url] if isinstance(content, WebContent) else [])
    hosts = [h for u in urls if (h := parse_url(u).host)] + _EMAIL.findall(text)
    # Bare tokens only count when their suffix is a real TLD, so "report.xlsx" is not a host.
    # Addresses are removed first so a local part such as "help.support" is not read as one.
    bare = _BARE_HOST.findall(_EMAIL.sub(" ", text))
    hosts += [h for h in bare if has_known_public_suffix(h)]
    if any(not _is_reserved_host(h) for h in hosts):
        raise ValueError("generated content uses a domain outside the reserved names")
    for exchange, line in _PHONE.findall(text):
        if exchange != "555" or int(line) not in _FICTIONAL_LINES:
            raise ValueError("generated phone numbers must use 555-0100 to 555-0199")
    if isinstance(content, VoiceContent) and content.audio_url is not None:
        raise ValueError("generated voice content may not carry audio")


def build_scenario(
    generated: GeneratedScenario, plan: GenerationPlan, scenario_id: str
) -> Scenario:
    """Combine model output with the plan. Raises ValueError if the output is unusable."""
    _check_safe_content(generated.content)
    return Scenario.model_validate(
        {
            "id": scenario_id,
            "type": plan.scenario_type,
            "difficulty": plan.difficulty,
            "content": generated.content,
            "answer": plan.verdict,
            "red_flags": generated.red_flags,
            "explanation": generated.explanation,
        }
    )
