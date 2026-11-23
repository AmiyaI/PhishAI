"""Planning, prompting and validating generated training scenarios. Pure logic.

The plan, not the model, decides what a scenario is: the channel, the difficulty, the
answer, the indicators it trains, the real company it is about, the story, and for
phishing how the attacker's domain is made. The model writes the message. Validation then
holds the output to the plan: the planned company is the one named, a legitimate message
uses only that company's true domains, a phishing one uses none of them, and every red
flag quotes the content.
"""

import ipaddress
import re
import string
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from random import Random
from typing import Any

from pydantic import ValidationError, model_validator

from phishai.domain.analyzer.urls import extract_urls, has_known_public_suffix, parse_url
from phishai.domain.models import (
    CONTENT_MODELS,
    MAX_TRANSCRIPT_CHARS,
    Content,
    DomainModel,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Text,
    Verdict,
    VoiceContent,
    WebContent,
    evidence_in_content,
)
from phishai.domain.organizations import ORGANIZATIONS, Organization
from phishai.domain.pretexts import (
    FICTIONAL_LINES,
    Identities,
    draw_identities,
    draw_lookalike,
    pretexts_for,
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

# The content fields a red flag may quote, per channel, as the model sees them.
EVIDENCE_FIELDS: Mapping[ScenarioType, str] = {
    ScenarioType.EMAIL: "fromName, fromAddress, subject, body, linkText or linkUrl",
    ScenarioType.VOICE: "callerId, claimedIdentity or transcript",
    ScenarioType.WEB: "url, pageTitle, brandName, one entry of formFields, submitLabel or notice",
}
# The field that says who the message is from: it must name the planned company.
_IDENTITY_FIELD: Mapping[ScenarioType, str] = {
    ScenarioType.EMAIL: "fromName",
    ScenarioType.VOICE: "claimedIdentity",
    ScenarioType.WEB: "brandName",
}

GENERATION_SYSTEM_PROMPT = f"""\
You write realistic scenarios for PhishAI, a phishing awareness training \
product. Every scenario is used only for training inside the product, which \
cannot send email, place calls or host pages, and shows every link as plain text \
that cannot be clicked.

Hard rules:
- Each scenario is about the real company named in the request. Use its name \
exactly as given. Name no other company.
- A legitimate scenario uses only the company's true domains given in the request, \
or subdomains of them, for every email address, link and website it mentions.
- A phishing scenario never writes any of the company's true domains, or the \
company's name under another ending (such as .net or .co.uk), anywhere. The \
attacker uses the lookalike described in the request.
- URLs use http or https only. An IP address, if used, is from 192.0.2.0/24, \
198.51.100.0/24 or 203.0.113.0/24.
- Phone numbers use the fictional range 555-0100 to 555-0199, for example \
(312) 555-0142, so no learner can reach a real line.
- No malware, working exploit, real payment details or instructions for \
committing fraud. Write the message a learner would receive, nothing more.
- Content is plain text. Do not use HTML or Markdown.
- Each red flag's evidence is copied exactly, character for character, from one \
content field: the shortest phrase that shows the warning sign. Quote, never \
describe or summarize, and do not shorten with an ellipsis.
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
    organization: Organization
    pretext: str
    identities: Identities
    lookalike: str | None  # how the attacker's domain is made; phishing only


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


def make_plan(
    scenario_type: ScenarioType,
    difficulty: int,
    verdict: Verdict,
    targets: tuple[IndicatorCategory, ...],
    rng: Random,
) -> GenerationPlan:
    """Pick the company, story, lookalike technique and identities with the given RNG."""
    organization = rng.choice(ORGANIZATIONS)
    pretext = rng.choice(pretexts_for(organization.sector, scenario_type, verdict, targets))
    lookalike = draw_lookalike(rng) if verdict is Verdict.PHISHING else None
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=difficulty,
        verdict=verdict,
        targets=targets,
        organization=organization,
        pretext=pretext.story,
        identities=draw_identities(verdict, rng),
        lookalike=lookalike,
    )


def plan_generation(
    profile: LearnerProfile, scenario_type: ScenarioType, rng: Random
) -> GenerationPlan:
    verdict = Verdict.PHISHING if rng.random() < PHISHING_SHARE else Verdict.LEGITIMATE
    return make_plan(
        scenario_type,
        profile.by_type[scenario_type].difficulty,
        verdict,
        target_indicators(profile, scenario_type),
        rng,
    )


def _channel_lines(plan: GenerationPlan) -> list[str]:
    org, ids = plan.organization, plan.identities
    phishing = plan.verdict is Verdict.PHISHING
    match plan.scenario_type:
        case ScenarioType.EMAIL:
            sender = (
                f"the mailbox {ids.sender_local_part} on the attacker's domain, or a free "
                "webmail address if that is the warning sign"
                if phishing
                else f"{ids.sender_local_part}@{org.primary_domain}"
            )
            return [
                f"fromName names {org.name}. fromAddress is {sender}. "
                f"Sign as {ids.agent_name} if the email is signed.",
                "Put the single link, if any, in linkText and linkUrl.",
            ]
        case ScenarioType.VOICE:
            return [
                f"callerId is {ids.caller_id}. claimedIdentity names {org.name}. The caller "
                f"is {ids.agent_name} and speaks to {ids.learner_name}.",
                "If the caller names a website, write its domain as text (name.com), "
                "never spelled out.",
            ]
        case ScenarioType.WEB:
            where = "on the attacker's domain" if phishing else f"on {org.primary_domain}"
            return [
                f"brandName is {org.name}. The address bar URL is {where}.",
                "formFields are the labels of the input fields, such as Email or Password.",
            ]


def build_generation_prompt(plan: GenerationPlan) -> str:
    org = plan.organization
    targets = ", ".join(t.value for t in plan.targets)
    true_domains = ", ".join(org.domains)
    lines = [
        f"Channel: {plan.scenario_type.value}.",
        f"Difficulty: {plan.difficulty} of 5, {DIFFICULTY_GUIDE[plan.difficulty]}.",
        f"Company: {org.name}. Its true domains: {true_domains}.",
        f"Story: {plan.pretext}.",
        f"The learner's first name is {plan.identities.learner_name}.",
        f"Answer: this scenario must be {plan.verdict.value}.",
    ]
    if plan.verdict is Verdict.PHISHING:
        lines += [
            f"An attacker impersonates {org.name}. Make the attacker's domain from "
            f"{org.primary_domain} as {plan.lookalike}. Never write {true_domains} or "
            f"{org.primary_domain.split('.')[0]} under another ending.",
            f"Build it around these indicators the learner often misses: {targets}.",
            "List every warning sign in redFlags, using the indicator categories.",
        ]
    else:
        lines += [
            f"This is a genuine, safe message from {org.name}. Every email address, link and "
            f"website in it is on {true_domains} or a subdomain of them, and no other domain.",
            f"It may superficially resemble these indicators without being one: {targets}.",
            "redFlags must be an empty array.",
        ]
    lines += _channel_lines(plan)
    lines.append(f"Red flag evidence is copied from one of: {EVIDENCE_FIELDS[plan.scenario_type]}.")
    return "\n".join(lines)


def correction_prompt(error: GenerationRejectedError) -> str:
    """The follow-up turn sent with the rejected output, asking for one corrected version."""
    return (
        f"That scenario was rejected: {error}. Write the whole scenario again for the same "
        "request, fixing this while following every rule. Reply with JSON only."
    )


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
                    "fromName": _string("Display name. Names the company."),
                    "fromAddress": _string(),
                    "subject": _string(),
                    "body": _string("Plain text body."),
                    "linkText": _string("Text of the single link, if the email has one."),
                    "linkUrl": _string("Real target of that link: a full http or https URL."),
                },
                optional=("linkText", "linkUrl"),
            )
        case ScenarioType.VOICE:
            return _object(
                {
                    "callerId": _string("What the phone displays."),
                    "claimedIdentity": _string("Who the caller says they are. Names the company."),
                    "transcript": _string("Only the caller's words."),
                }
            )
        case ScenarioType.WEB:
            return _object(
                {
                    "url": _string("Full http or https URL in the address bar."),
                    "pageTitle": _string(),
                    "brandName": _string("The company name shown on the page."),
                    "formFields": {
                        "type": "array",
                        "items": _string("The label of one input field, such as Password."),
                    },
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
            "evidence": _string(
                "Text copied exactly from one content field "
                f"({EVIDENCE_FIELDS[scenario_type]}). A quote, never a description."
            ),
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

    @model_validator(mode="before")
    @classmethod
    def _absent_optional_fields(cls, data: Any) -> Any:
        """An optional field sent as an empty string means the field is absent.

        The schema cannot require optional strings to be non-empty, and the model sometimes
        writes "notice": "" for a page without a banner. Required fields are untouched,
        so an empty subject or body is still rejected.
        """
        content = data.get("content") if isinstance(data, dict) else None
        if not isinstance(content, dict):
            return data
        kept = {
            k: v
            for k, v in content.items()
            if not (k in _OPTIONAL_CONTENT_FIELDS and isinstance(v, str) and not v.strip())
        }
        return {**data, "content": kept}


_OPTIONAL_CONTENT_FIELDS = frozenset({"linkText", "linkUrl", "notice"})


class GenerationRejectedError(ValueError):
    """Model output that must not be shown to a learner.

    `code` is a fixed identifier, safe to log. The message says what is wrong in terms
    the model can act on; it quotes only generated text and the plan, never user input.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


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
_SPOKEN_DOMAIN = re.compile(
    r"\b[\w-]+\s+dot\s+(?:com|net|org|co|us|uk|app|info|io|tv|biz|xyz|gov|edu)\b", re.IGNORECASE
)
# Any "scheme://" in the text; only http and https may appear.
_ANY_SCHEME = re.compile(r"\b([a-z][a-z0-9+.-]*)://", re.IGNORECASE)
_WEB_SCHEMES = frozenset({"http", "https"})
# RFC 5737 and RFC 3849: addresses reserved for documentation, which route nowhere.
_DOCUMENTATION_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
)


def _checked_text(content: Content) -> str:
    """The content as a reader, browser or resolver sees names in it.

    NFKC folds compatibility forms (fullwidth letters become ASCII ones) and every IDNA
    label separator becomes ".", so "paypal\u3002com" is checked as "paypal.com". Only the
    checks use this text; the stored content is unchanged.
    """
    values = content.model_dump().values()
    text = "\n".join(" ".join(v) if isinstance(v, tuple) else str(v) for v in values if v)
    return _fold(text)


def _fold(text: str) -> str:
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


def _is_documentation_address(literal: str) -> bool:
    try:
        address = ipaddress.ip_address(literal.strip("[]"))
    except ValueError:
        return False  # numeric forms such as 0x7f.1 or 3232235777
    return any(address in network for network in _DOCUMENTATION_NETWORKS)


def _absolute_urls(content: Content) -> list[str]:
    """The fields that hold a URL on their own. Each must be a complete http(s) URL."""
    match content:
        case EmailContent(link_url=str(url)):
            return [url]
        case WebContent(url=url):
            return [url]
        case _:
            return []


@dataclass(frozen=True, slots=True)
class NamedHost:
    name: str
    registrable: str | None  # None for an IP address
    is_ip: bool


def _named_hosts(content: Content) -> list[NamedHost]:
    """Every host the content names: in URLs, email addresses and bare domain names.

    Raises GenerationRejectedError for URLs that are not http(s) or cannot be read, so a
    host that a browser would see is never skipped.
    """
    text = _checked_text(content)
    if any(m.lower() not in _WEB_SCHEMES for m in _ANY_SCHEME.findall(text)):
        raise GenerationRejectedError("url_scheme", "every URL must use http or https")
    urls = extract_urls(text)
    fields = [parse_url(_fold(u)) for u in _absolute_urls(content)]
    reports = [parse_url(u) for u in urls] + fields
    if not all(r.valid and r.host for r in reports):
        raise GenerationRejectedError("url_unreadable", "a URL in the scenario has no valid host")
    if any(r.scheme not in _WEB_SCHEMES for r in fields):
        raise GenerationRejectedError(
            "url_scheme", "linkUrl and url must be complete http or https URLs"
        )
    hosts = [NamedHost(r.host or "", r.registrable_domain, r.is_ip_literal) for r in reports]
    # Hosts in a URL's path are not hosts, and an address's local part is not one either.
    rest = _EMAIL.sub(" ", text)
    for url in urls:
        rest = rest.replace(url, " ")
    names = _EMAIL.findall(text)
    names += [h for h in _BARE_HOST.findall(rest) if has_known_public_suffix(h)]
    for name in names:
        report = parse_url(name)
        hosts.append(NamedHost(report.host or name, report.registrable_domain, False))
    hosts += [NamedHost(ip, None, True) for ip in _bare_ip_addresses(rest)]
    return hosts


def check_safe_content(content: Content) -> list[NamedHost]:
    """Rules for any scenario content, whatever company it is about. Returns its hosts."""
    hosts = _named_hosts(content)
    if any(h.is_ip and not _is_documentation_address(h.name) for h in hosts):
        raise GenerationRejectedError(
            "ip_address",
            "an IP address must be from 192.0.2.0/24, 198.51.100.0/24 or 203.0.113.0/24",
        )
    for exchange, line in _PHONE.findall(_checked_text(content)):
        if exchange != "555" or int(line) not in FICTIONAL_LINES:
            raise GenerationRejectedError(
                "phone_number", "phone numbers must be in the range 555-0100 to 555-0199"
            )
    if _SPOKEN_DOMAIN.search(_checked_text(content)):
        # A domain spelled out ("chase dot com") would slip past every host check above.
        raise GenerationRejectedError(
            "spoken_domain", "write a website as a domain name such as name.com, not spelled out"
        )
    if isinstance(content, VoiceContent) and content.audio_url is not None:
        raise GenerationRejectedError("voice_audio", "generated voice content may not carry audio")
    return hosts


def _mentions(text: str, name: str) -> bool:
    """True when the name appears as whole words, ignoring case and typography."""
    pattern = r"(?<!\w)" + re.escape(_fold(name).casefold()) + r"(?!\w)"
    return re.search(pattern, _fold(text).casefold()) is not None


def _identity(content: Content) -> str:
    match content:
        case EmailContent():
            return content.from_name
        case VoiceContent():
            return content.claimed_identity
        case WebContent():
            return content.brand_name


def _check_organization(content: Content, plan: GenerationPlan, hosts: list[NamedHost]) -> None:
    org = plan.organization
    field = _IDENTITY_FIELD[plan.scenario_type]
    identity = _identity(content)
    if not any(_mentions(identity, name) for name in org.names):
        raise GenerationRejectedError(
            "organization_missing", f"{field} must name {org.name}, the planned company"
        )
    others = [
        o.name for o in ORGANIZATIONS if o != org and any(_mentions(identity, n) for n in o.names)
    ]
    if others:
        raise GenerationRejectedError(
            "organization_other", f"{field} names {others[0]}; name only {org.name}"
        )
    brand_labels = {d.split(".")[0] for d in org.domains}
    for host in hosts:
        true_domain = host.registrable in org.domains
        if plan.verdict is Verdict.LEGITIMATE and not true_domain:
            raise GenerationRejectedError(
                "legitimate_foreign_domain",
                f"a legitimate {org.name} scenario names {host.name}, which is not on "
                f"{', '.join(org.domains)}; use only those domains",
            )
        if plan.verdict is Verdict.PHISHING and true_domain:
            raise GenerationRejectedError(
                "phishing_true_domain",
                f"a phishing scenario names {host.name}, which really belongs to {org.name}; "
                "the attacker must use a lookalike domain",
            )
        label = (host.registrable or "").split(".")[0]
        if plan.verdict is Verdict.PHISHING and label in brand_labels:
            raise GenerationRejectedError(
                "phishing_brand_suffix",
                f"a phishing scenario names {host.name}: {org.name}'s name under another "
                "ending may belong to the company; make a lookalike that changes the name",
            )


def _check_evidence(generated: GeneratedScenario) -> None:
    for flag in generated.red_flags:
        if not evidence_in_content(flag.evidence, generated.content):
            raise GenerationRejectedError(
                "evidence_not_quoted",
                f"the {flag.category.value} evidence {flag.evidence!r} does not appear in the "
                "content; copy the words exactly as they appear in one field",
            )


def build_scenario(
    generated: GeneratedScenario, plan: GenerationPlan, scenario_id: str
) -> Scenario:
    """Combine model output with the plan. Raises GenerationRejectedError if it is unusable."""
    hosts = check_safe_content(generated.content)
    if isinstance(generated.content, CONTENT_MODELS[plan.scenario_type]):
        _check_organization(generated.content, plan, hosts)
    if plan.verdict is Verdict.LEGITIMATE and generated.red_flags:
        raise GenerationRejectedError(
            "red_flags_on_legitimate", "a legitimate scenario has no red flags; redFlags is []"
        )
    if plan.verdict is Verdict.PHISHING and not generated.red_flags:
        raise GenerationRejectedError(
            "no_red_flags", "a phishing scenario lists every warning sign in redFlags"
        )
    _check_evidence(generated)
    try:
        return Scenario.model_validate(
            {
                "id": scenario_id,
                "type": plan.scenario_type,
                "difficulty": plan.difficulty,
                "content": generated.content,
                "answer": plan.verdict,
                "red_flags": generated.red_flags,
                "explanation": generated.explanation,
                "organization": ScenarioOrganization(
                    id=plan.organization.id, slug=plan.organization.slug
                ),
            }
        )
    except ValidationError as error:
        problems = "; ".join(e["msg"].removeprefix("Value error, ") for e in error.errors())
        raise GenerationRejectedError("scenario_invalid", problems) from None


def scenario_expiry(created_at: datetime) -> datetime:
    """When a generated scenario stops being available and DynamoDB TTL may delete it."""
    if created_at.tzinfo is None:
        raise ValueError("scenario expiry needs a timezone aware datetime")
    return created_at.astimezone(UTC) + SCENARIO_RETENTION
