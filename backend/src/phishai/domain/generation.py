"""Planning, prompting and validating generated training scenarios. Pure logic."""

import ipaddress
import re
import string
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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
# Output budget for one generated scenario: the longest transcript plus red flags and an
# explanation, with room to spare, while staying inside the Bedrock client's read timeout.
GENERATION_MAX_TOKENS = 1200
# Generated scenarios (with their answers) are deleted by DynamoDB TTL after this long.
# Attempts and the learner profile are kept.
SCENARIO_RETENTION = timedelta(days=90)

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
and northw1nd-secure.test. URLs use http or https only.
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
    match scenario_type:
        case ScenarioType.EMAIL:
            return _object(
                {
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
                    "callerId": _string("What the phone displays."),
                    "claimedIdentity": _string("Who the caller says they are."),
                    "transcript": _string("Only the caller's words."),
                }
            )
        case ScenarioType.WEB:
            return _object(
                {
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
# Labels are Unicode word characters, so IDN names (such as "paypal.com" spelled with
# Cyrillic lookalike letters) are read whole; the last label is letters in any script,
# or an A-label ("xn--p1ai").
_BARE_HOST = re.compile(
    r"(?<![\w.-])(?:[\w-]+\.)+(?:[^\W\d_]{2,63}|xn--[a-z0-9-]{1,59})(?![\w-])", re.IGNORECASE
)
# IP addresses written without a URL around them: "1.2.3.4/login", "[2001:db8::1]".
_BARE_IPV4 = re.compile(r"(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?!\.?\w)")
_BARE_IPV6 = re.compile(r"(?<![\w:.])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])", re.IGNORECASE)
# Besides ".", IDNA (UTS 46) separates labels with these; NFKC folds the last two to the
# first or to ".", and the first is mapped here.
_LABEL_SEPARATORS = str.maketrans(dict.fromkeys("\u3002\uff0e\uff61", "."))
_PHONE = re.compile(
    r"(?<![\w-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])?(\d{3})[\s.-](\d{4})(?![\w-])"
)
# Any "scheme://" in the text; only http and https may appear.
_ANY_SCHEME = re.compile(r"\b([a-z][a-z0-9+.-]*)://", re.IGNORECASE)
_WEB_SCHEMES = frozenset({"http", "https"})
# docs/architecture.md, Security: the only hosts generated content may name.
_RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
_RESERVED_TLDS = ("example", "test", "invalid")
_FICTIONAL_LINES = range(100, 200)


def _is_reserved_host(host: str) -> bool:
    """True for names under a reserved domain or TLD. IP literals are never reserved names."""
    host = host.lower().rstrip(".")
    if host.rpartition(".")[2] in _RESERVED_TLDS:
        return True
    return any(host == d or host.endswith(f".{d}") for d in _RESERVED_DOMAINS)


def _checked_text(content: Content) -> str:
    """The content as a reader, browser or resolver sees names in it.

    NFKC folds compatibility forms (fullwidth letters become ASCII ones) and every IDNA
    label separator becomes ".", so "paypal\u3002com" is checked as "paypal.com". Only the
    checks use this text; the stored content is unchanged.
    """
    values = content.model_dump().values()
    text = "\n".join(" ".join(v) if isinstance(v, tuple) else str(v) for v in values if v)
    return unicodedata.normalize("NFKC", text).translate(_LABEL_SEPARATORS)


def _bare_ip_addresses(text: str) -> list[str]:
    candidates = _BARE_IPV4.findall(text) + [
        m for m in _BARE_IPV6.findall(text) if any(c in string.hexdigits for c in m)
    ]
    addresses = []
    for candidate in candidates:
        try:
            ipaddress.ip_address(candidate)
        except ValueError:
            continue
        addresses.append(candidate)
    return addresses


def _absolute_urls(content: Content) -> list[str]:
    """The fields that hold a URL on their own. Each must be a complete http(s) URL."""
    match content:
        case EmailContent(link_url=str(url)):
            return [url]
        case WebContent(url=url):
            return [url]
        case _:
            return []


def _check_safe_content(content: Content) -> None:
    text = _checked_text(content)
    if any(m.lower() not in _WEB_SCHEMES for m in _ANY_SCHEME.findall(text)):
        raise ValueError("generated URLs must use http or https")
    fields = _absolute_urls(content)
    if any(parse_url(u).scheme not in _WEB_SCHEMES for u in fields):
        raise ValueError("generated link fields must be absolute http or https URLs")
    urls = extract_urls(text) + fields
    reports = [parse_url(u) for u in urls]
    if not all(r.valid for r in reports):
        raise ValueError("generated content has a URL whose host cannot be read as a reserved name")
    if any(r.is_ip_literal for r in reports) or _bare_ip_addresses(text):
        raise ValueError("generated content uses an IP address instead of a reserved domain")
    hosts = [r.host for r in reports if r.host] + _EMAIL.findall(text)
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


def scenario_expiry(created_at: datetime) -> datetime:
    """When a generated scenario stops being available and DynamoDB TTL may delete it."""
    if created_at.tzinfo is None:
        raise ValueError("scenario expiry needs a timezone aware datetime")
    return created_at.astimezone(UTC) + SCENARIO_RETENTION
