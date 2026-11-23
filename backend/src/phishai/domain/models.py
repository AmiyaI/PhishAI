"""Domain models shared by every layer. Field names serialize to the camelCase of the contract."""

import re
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic.alias_generators import to_camel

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
    kind: Literal["email"] = "email"
    from_name: Text
    from_address: Text
    subject: Text
    body: Text
    link_text: Text | None = None
    link_url: Text | None = None


class VoiceContent(DomainModel):
    kind: Literal["voice"] = "voice"
    caller_id: Text
    claimed_identity: Text
    transcript: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)]
    audio_url: Text | None = None


class WebContent(DomainModel):
    kind: Literal["web"] = "web"
    url: Text
    page_title: Text
    brand_name: Text
    form_fields: tuple[Text, ...]
    submit_label: Text
    notice: Text | None = None


Content = Annotated[EmailContent | VoiceContent | WebContent, Field(discriminator="kind")]


class RedFlag(DomainModel):
    category: IndicatorCategory
    evidence: Text


class ScenarioView(DomainModel):
    """A scenario as the learner sees it before answering."""

    id: Text
    type: ScenarioType
    difficulty: Difficulty
    content: Content


_WHITESPACE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip().casefold()


def content_text(content: EmailContent | VoiceContent | WebContent) -> str:
    """Every learner-visible string of the content, normalized for evidence matching."""
    values: list[str] = []
    for value in content.model_dump(exclude={"kind", "audio_url"}).values():
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, tuple | list):
            values.extend(str(v) for v in value)
    return _normalize("\n".join(values))


class Scenario(ScenarioView):
    """A scenario with its answer. Never returned before an attempt is graded."""

    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.content.kind != self.type.value:
            raise ValueError(f"content kind {self.content.kind!r} does not match type")
        if self.answer is Verdict.PHISHING and not self.red_flags:
            raise ValueError("a phishing scenario needs at least one red flag")
        if self.answer is Verdict.LEGITIMATE and self.red_flags:
            raise ValueError("a legitimate scenario has no red flags")
        text = content_text(self.content)
        for flag in self.red_flags:
            if _normalize(flag.evidence) not in text:
                raise ValueError(f"red flag evidence for {flag.category} is not in the scenario")
        return self

    def view(self) -> ScenarioView:
        return ScenarioView(
            id=self.id, type=self.type, difficulty=self.difficulty, content=self.content
        )


class AttemptResult(DomainModel):
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
