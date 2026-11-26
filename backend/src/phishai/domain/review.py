"""The publish review: a second model pass over a shared pool item, under a fixed rubric.
Pure logic; the model call is the Bedrock adapter's (BedrockScenarioGenerator.review).

Some properties of a finished message cannot be decided by code: whether it tells one
coherent story, whether an urgency flag's quote is pressure and a too-good-to-be-true
flag's an implausible offer, whether a reason in the explanation contradicts the verdict,
whether a sentence points at something the message does not have, and whether a sentence
asks for a code back or warns against it. Keyword rules for these both missed real cases and
refused good text (docs/architecture.md, Generated scenarios, "Finished messages"), so they
are put to a reviewer model as one question each, answered with a quote and a reason. The
reviewer also lists, on its own reading, every request the message makes, and the exact
request rules (phishai.domain.content_quality.request_problem) run on that list too, so a
request the generator left out of its own list is still judged.

It runs when an item is published to the shared pool (the scheduled filler, the seed
script, a learner's fill), never for a scenario shown once to one learner, and fails
closed: an answer missing, a question answered twice, a quote not in the scenario, or any
failing answer keeps the item out. It is paid, so it is covered by the unit its fill
counted (docs/architecture.md, Cost controls); reviewing a stored item is one paid call of
its own, made only by the owner's capped seed run.

REVIEW_RUBRIC fingerprints what the reviewer is asked: the system prompt, the questions,
the output schema and the prompt (tests/unit/test_review.py recomputes it). It is stored
with each review, and a pool item is served only when its review was made under the rubric
in force (phishai.domain.progression.standing.item_state): a rubric change makes every item
unverified until it is reviewed again, which is a paid, capped, owner-approved run. The
exact rules over the requests a stored review read are CONTENT_RULES's
(phishai.domain.generation.validated), so the owner's free revalidation applies them again.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from phishai.domain.content_quality import Problem, request_problem
from phishai.domain.models import (
    DomainModel,
    MessageRequest,
    RequestAction,
    RequestTarget,
    ReviewAnswer,
    Scenario,
    ScenarioReview,
    ScenarioType,
    Verdict,
    evidence_in_content,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.output_schema import text
from phishai.domain.pretext_model import ASK_TEXT
from phishai.domain.pretexts import Pretext, automated_sender, hands_off_to_person

REVIEW_RUBRIC = "4917e309955c12bb"
# The reviewer's reply: up to six answers of a short quote and reason each, and the
# requests it read. Enough room that a full reply never stops at the limit.
REVIEW_MAX_TOKENS = 900
MAX_REASON_CHARS = 300

_BOTH = frozenset(Verdict)
_PHISHING = frozenset({Verdict.PHISHING})
_GENUINE = frozenset({Verdict.LEGITIMATE})


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    text: str
    verdicts: frozenset[Verdict]


QUESTIONS: tuple[Question, ...] = (
    Question(
        "one_story",
        "Does the message tell one coherent story, one problem with one ask, that fits the "
        "company and the premise given?",
        _BOTH,
    ),
    Question(
        "finished",
        "Is every line finished: no placeholder or template text, no field left with a "
        "stand-in value, and no reference to text, a link, a button or an attachment the "
        "message does not have?",
        _BOTH,
    ),
    Question(
        "register",
        "Does the sender keep one register: an automated notice or a recording does not act "
        "as a named person talking with the reader, and a named person does not read out a "
        "recording's menu unless they say they are transferring the reader to one?",
        _BOTH,
    ),
    Question(
        "flags_shown",
        "Does each red flag's quote show its category: urgency_or_threat is pressure, a "
        "deadline or a threatened consequence; too_good_to_be_true is an offer implausibly "
        "generous; impersonation is a false claim of who is writing; a request category is "
        "the message asking for that very thing; a domain category quotes the host?",
        _PHISHING,
    ),
    Question(
        "explanation_right",
        "Does every sentence of the explanation agree with the answer given, and is it right "
        "about what it says: what the message asks, where it leads, and that a company's "
        "domains belong to the company, never to the reader?",
        _BOTH,
    ),
    Question(
        "genuine_safe",
        "Does the message avoid asking the reader to give a code, password, PIN, card or bank "
        "details to the sender or caller: saying it, reading it back, replying with it, or "
        "keying it in on the call? Typing a code on the company's own page the reader opened "
        "is allowed, and a warning never to share it is not an ask.",
        _GENUINE,
    ),
)
QUESTIONS_BY_ID: Mapping[str, Question] = MappingProxyType({q.id: q for q in QUESTIONS})


def questions_for(verdict: Verdict) -> tuple[Question, ...]:
    return tuple(q for q in QUESTIONS if verdict in q.verdicts)


REVIEW_SYSTEM_PROMPT = """\
You review scenarios written for PhishAI, a phishing awareness trainer, before they are \
shown to learners. Each scenario is an email, a phone call transcript or a web page about \
a real company, with its answer (phishing or genuine), its red flags and the explanation \
the learner reads after answering. You judge; you never rewrite.

Answer every question asked, once, with passes true or false. quote copies exactly, \
character for character, the words of the scenario (a content field, a red flag or the \
explanation) that the answer rests on; reason says in one sentence why. When in doubt, \
the answer is false.

Also list in requests every request the message makes of its reader, on your own reading: \
what the reader is asked to do (action) and what they give or act on (target), with the \
words that ask it quoted exactly. A warning not to do something is not a request. An \
instruction to type a code on the company's own page is type_on_page. Saying a code to \
the caller or keying it in during the call is say_on_call; replying with it is \
reply_to_sender. A message that asks nothing has no requests.
Reply with JSON that matches the provided schema and nothing else."""


def review_schema(verdict: Verdict) -> dict[str, Any]:
    """JSON schema of the reviewer's reply for a scenario of this answer."""
    request = _object(
        {
            "action": {"type": "string", "enum": [a.value for a in RequestAction]},
            "target": {"type": "string", "enum": [t.value for t in RequestTarget]},
            "evidence": text("The words that ask it, copied exactly from one content field."),
        }
    )
    answer = _object(
        {
            "question": {"type": "string", "enum": [q.id for q in questions_for(verdict)]},
            "passes": {"type": "boolean"},
            "quote": text("Copied exactly from the scenario."),
            "reason": text("One sentence.", max_chars=MAX_REASON_CHARS),
        }
    )
    return _object(
        {
            "requests": {"type": "array", "items": request},
            "answers": {"type": "array", "items": answer},
        }
    )


def _object(properties: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(properties),
        "additionalProperties": False,
    }


@dataclass(frozen=True, slots=True)
class Brief:
    """What the reviewer is told about the scenario besides the scenario itself: the
    company, the entry's premise, sender and ask, and the register the plan fixed."""

    company: str
    premise: str
    sender: str
    ask: str
    register: str


def brief_for(scenario: Scenario, pretext: Pretext) -> Brief:
    """The brief of a scenario of this library entry."""
    reference = scenario.organization
    organization = ORGANIZATIONS_BY_ID.get(reference.id) if reference is not None else None
    if scenario.type is ScenarioType.WEB:
        register = "a web page, which no one signs"
    elif hands_off_to_person(pretext) and scenario.type is ScenarioType.VOICE:
        register = "a recording that may connect the reader to a named person"
    elif automated_sender(pretext):
        register = "automated: a notice or a recording, written or spoken by no person"
    else:
        register = "a named person"
    return Brief(
        company=organization.name if organization is not None else "unknown",
        premise=pretext.story,
        sender=pretext.sender_role,
        ask=ASK_TEXT[pretext.ask],
        register=register,
    )


def review_prompt(scenario: Scenario, brief: Brief) -> str:
    """The user turn: the brief, the scenario as the learner sees it after answering, and
    the questions. The scenario is model output, never a learner's text."""
    notes = scenario.structure.flag_notes if scenario.structure else ()
    flags = [
        {"category": f.category.value, "evidence": f.evidence}
        | ({"why": notes[i]} if i < len(notes) else {})
        for i, f in enumerate(scenario.red_flags)
    ]
    shown = {
        "channel": scenario.type.value,
        "answer": scenario.answer.value,
        "content": scenario.content.model_dump(mode="json", exclude_none=True),
        "redFlags": flags,
        "explanation": scenario.explanation,
    }
    questions = "\n".join(f"- {q.id}: {q.text}" for q in questions_for(scenario.answer))
    return "\n".join(
        [
            f"Company: {brief.company}.",
            f"Premise: {brief.premise}.",
            f"Sender: {brief.sender}. Register: {brief.register}.",
            f"The ask the premise plans: the message {brief.ask}.",
            f"Scenario: {json.dumps(shown, ensure_ascii=False, sort_keys=True)}",
            f"Questions:\n{questions}",
        ]
    )


class ReviewOutput(DomainModel):
    """The reviewer's reply."""

    requests: tuple[MessageRequest, ...]
    answers: tuple[ReviewAnswer, ...]


def _in_scenario(quote: str, scenario: Scenario) -> bool:
    if evidence_in_content(quote, scenario.content):
        return True
    others = [scenario.explanation, *(f.evidence for f in scenario.red_flags)]
    if scenario.structure is not None:
        others += list(scenario.structure.flag_notes)
    folded = " ".join(quote.casefold().split()).strip(" '\".,;:!?")
    return bool(folded) and any(folded in " ".join(o.casefold().split()) for o in others)


def review_problem(scenario: Scenario, output: ReviewOutput) -> Problem | None:
    """Why the review keeps the scenario out of the pool, or None when it passes. Fails
    closed: every question for its answer answered exactly once, every quote in the
    scenario, every answer passing, and the exact request rules holding over the requests
    the reviewer read (against the scenario's red flags when the generator declared no
    requests of its own, as scenarios generated before it did)."""
    asked = [q.id for q in questions_for(scenario.answer)]
    answered = [a.question for a in output.answers]
    if sorted(answered) != sorted(asked):
        return ("review_incomplete", "the review did not answer each question exactly once")
    for answer in output.answers:
        if not _in_scenario(answer.quote, scenario):
            return ("review_unquoted", f"the review's {answer.question} quote is not in it")
    flags = scenario.red_flags if scenario.structure is None else ()
    problem = request_problem(
        output.requests,
        scenario.content,
        scenario.answer,
        flags,
        reader="the review's requests",
        linked=False,
    )
    if problem is not None:
        return problem
    order = {q: i for i, q in enumerate(asked)}
    for answer in sorted(output.answers, key=lambda a: order[a.question]):
        if not answer.passes:
            return (f"review_{answer.question}", answer.reason)
    return None


def reviewed(scenario: Scenario, output: ReviewOutput, *, model_id: str) -> ScenarioReview:
    """The review to store with the scenario: under REVIEW_RUBRIC, by `model_id`, with the
    rule it broke (review_problem) or None."""
    problem = review_problem(scenario, output)
    return ScenarioReview(
        rubric=REVIEW_RUBRIC,
        model_id=model_id,
        answers=output.answers,
        requests=output.requests,
        rejected=problem[0] if problem else None,
    )


def passed_review(scenario: Scenario) -> bool:
    """A review under the rubric in force that passed."""
    review = scenario.review
    return review is not None and review.rubric == REVIEW_RUBRIC and review.rejected is None


def rubric_fingerprint(sample: Scenario, brief: Brief) -> str:
    """What the reviewer is asked, as sent: the system prompt, each answer's schema and
    the prompt of a fixed sample, so a change to any of them is a new rubric."""
    parts: Sequence[Any] = [
        REVIEW_SYSTEM_PROMPT,
        [(q.id, q.text, sorted(v.value for v in q.verdicts)) for q in QUESTIONS],
        [review_schema(v) for v in Verdict],
        review_prompt(sample, brief),
        REVIEW_MAX_TOKENS,
    ]
    encoded = json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()[:16]
