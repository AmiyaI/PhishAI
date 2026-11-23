"""Domain models shared by every layer. Field names serialize to the camelCase of the contract."""

import unicodedata
from collections.abc import Iterator, Mapping
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ModelWrapValidatorHandler,
    StringConstraints,
    model_validator,
)
from pydantic.alias_generators import to_camel

from phishai.domain.organizations import Organization

MAX_TRANSCRIPT_CHARS = 2800

Text = Annotated[str, StringConstraints(min_length=1)]
Difficulty = Annotated[int, Field(ge=1, le=5)]


class ScenarioType(StrEnum):
    EMAIL = "email"
    VOICE = "voice"
    WEB = "web"


class Verdict(StrEnum):
    PHISHING = "phishing"
    LEGITIMATE = "legitimate"


class IndicatorCategory(StrEnum):
    LOOKALIKE_DOMAIN = "lookalike_domain"
    SUSPICIOUS_LINK = "suspicious_link"
    URGENCY_OR_THREAT = "urgency_or_threat"
    CREDENTIAL_REQUEST = "credential_request"
    PAYMENT_OR_GIFT_CARD_REQUEST = "payment_or_gift_card_request"
    SENDER_MISMATCH = "sender_mismatch"
    IMPERSONATION = "impersonation"
    UNEXPECTED_ATTACHMENT = "unexpected_attachment"
    TOO_GOOD_TO_BE_TRUE = "too_good_to_be_true"
    POOR_GRAMMAR_OR_FORMATTING = "poor_grammar_or_formatting"


class DomainModel(BaseModel):
    """Immutable, strict about unknown fields, camelCase on the wire."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
    )


class EmailContent(DomainModel):
    from_name: Text
    from_address: Text
    subject: Text
    body: Text
    link_text: Text | None = None
    link_url: Text | None = None


class VoiceContent(DomainModel):
    caller_id: Text
    claimed_identity: Text
    transcript: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)]
    audio_url: Text | None = None


class WebContent(DomainModel):
    url: Text
    page_title: Text
    brand_name: Text
    form_fields: tuple[Text, ...]
    submit_label: Text
    notice: Text | None = None


# The scenario's `type` selects the content shape (the contract's discriminator is on the
# scenario, not on the content). The shapes share no required field and forbid unknown ones,
# so exactly one of them accepts any valid content object.
Content = EmailContent | VoiceContent | WebContent

CONTENT_MODELS: Mapping[ScenarioType, type[Content]] = {
    ScenarioType.EMAIL: EmailContent,
    ScenarioType.VOICE: VoiceContent,
    ScenarioType.WEB: WebContent,
}


class RedFlag(DomainModel):
    category: IndicatorCategory
    evidence: Text


class ScenarioView(DomainModel):
    """A scenario as the learner sees it before answering."""

    id: Text
    type: ScenarioType
    difficulty: Difficulty
    content: Content

    @model_validator(mode="after")
    def _content_matches_type(self) -> Self:
        if not isinstance(self.content, CONTENT_MODELS[self.type]):
            # Pydantic turns ValueError, not TypeError, into a validation error.
            raise ValueError(f"content is not {self.type.value} content")  # noqa: TRY004
        return self


# Typographic variants a writer (or a model) uses interchangeably with the ASCII forms,
# and invisible characters. NFKC leaves all of these alone.
_TYPOGRAPHY = str.maketrans(
    dict.fromkeys("\u2018\u2019\u201a\u201b\u2032\u02bc", "'")
    | dict.fromkeys("\u201c\u201d\u201e\u201f\u2033", '"')
    | dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
    | dict.fromkeys("\u00ad\u200b\u200c\u200d\u2060\ufeff")
)
# What may surround a quotation without being part of it.
_QUOTE_EDGES = " '\".,;:!?"


def _clusters(text: str) -> Iterator[tuple[int, int]]:
    """[start, end) of each character with the combining marks that follow it."""
    start = 0
    for index in range(1, len(text) + 1):
        if index == len(text) or not unicodedata.combining(text[index]):
            yield start, index
            start = index


def _normalized(text: str) -> tuple[str, list[tuple[int, int]]]:
    """The text with compatibility forms folded, quotes and dashes unified, whitespace
    collapsed and letters casefolded, and for each of its characters the span of the
    original text it came from."""
    chars: list[str] = []
    spans: list[tuple[int, int]] = []
    for start, end in _clusters(text):
        folded = unicodedata.normalize("NFKC", text[start:end]).translate(_TYPOGRAPHY).casefold()
        for char in folded:
            if char.isspace() and (not chars or chars[-1] == " "):
                continue
            chars.append(" " if char.isspace() else char)
            spans.append((start, end))
    while chars and chars[-1] == " ":
        chars.pop()
        spans.pop()
    return "".join(chars), spans


def _fields(content: Content) -> list[str]:
    """Every learner-visible string of the content, one per field or form field."""
    values: list[str] = []
    for value in content.model_dump(exclude={"audio_url"}).values():
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, tuple | list):
            values.extend(str(v) for v in value)
    return values


def evidence_excerpt(evidence: str, content: Content) -> str | None:
    """The exact text of one content field that the evidence quotes, or None.

    Both sides are compared normalized, so curly and straight quotes, dash variants,
    fullwidth forms, line breaks and letter case do not matter, and quotation marks or
    sentence punctuation around the quotation are ignored; the words themselves must
    match within one field. The result is that field's own text, character for character,
    so it is always a literal substring a highlighter can find.
    """
    needle = _normalized(evidence)[0].strip(_QUOTE_EDGES)
    if not needle:
        return None
    for field in _fields(content):
        haystack, spans = _normalized(field)
        at = haystack.find(needle)
        if at != -1:
            return field[spans[at][0] : spans[at + len(needle) - 1][1]]
    return None


def evidence_in_content(evidence: str, content: Content) -> bool:
    """True when the evidence quotes one field of what the learner sees."""
    return evidence_excerpt(evidence, content) is not None


class ScenarioOrganization(DomainModel):
    """The company a scenario, generated or demo, is about. Internal: in no API response yet.

    A reference to phishai.domain.organizations, which owns every fact about the company.
    """

    id: Text
    slug: Text | None = None  # the Simple Icons slug of its logo, when there is one

    @classmethod
    def of(cls, organization: Organization) -> Self:
        return cls(id=organization.id, slug=organization.slug)


class Scenario(ScenarioView):
    """A scenario with its answer. Never returned before an attempt is graded."""

    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
    # Set on generated and demo scenarios; None on scenarios stored before organizations.
    organization: ScenarioOrganization | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.answer is Verdict.PHISHING and not self.red_flags:
            raise ValueError("a phishing scenario needs at least one red flag")
        if self.answer is Verdict.LEGITIMATE and self.red_flags:
            raise ValueError("a legitimate scenario has no red flags")
        for flag in self.red_flags:
            if not evidence_in_content(flag.evidence, self.content):
                raise ValueError(f"red flag evidence for {flag.category} is not in the scenario")
        return self

    @model_validator(mode="wrap")
    @classmethod
    def _exact_evidence(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        """Every red flag's evidence becomes the exact excerpt of the field it quotes.

        So stored and returned evidence is always a literal substring of one content
        field, which the site's highlighter finds as is, also for scenarios stored before
        evidence was matched this way.
        """
        scenario = handler(data)
        exact = tuple(
            flag.model_copy(update={"evidence": evidence_excerpt(flag.evidence, scenario.content)})
            for flag in scenario.red_flags
        )
        if exact == scenario.red_flags:
            return scenario
        return scenario.model_copy(update={"red_flags": exact})

    def view(self) -> ScenarioView:
        return ScenarioView(
            id=self.id, type=self.type, difficulty=self.difficulty, content=self.content
        )


class AttemptResult(DomainModel):
    verdict: Verdict  # the verdict that was recorded (the first one for a learner's scenario)
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
