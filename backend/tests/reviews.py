"""Publish reviews for tests (phishai.domain.review): what a reviewer that passes a
scenario replies, and the scenario with that review stored, as a fill publishes it. No
model is called."""

from phishai.domain.content_quality import verdict_sentence
from phishai.domain.models import (
    MessageRequest,
    RequestAction,
    RequestTarget,
    ReviewAnswer,
    Scenario,
    ScenarioReview,
    ScenarioType,
    Verdict,
)
from phishai.domain.review import REVIEW_RUBRIC, ReviewOutput, questions_for, reviewed

FAKE_MODEL = "fake-reviewer"

# A request of the kind each request category is about, quoting the flag's evidence.
_REQUEST_OF: dict[str, tuple[RequestAction, RequestTarget]] = {
    "credential_request": (RequestAction.TYPE_ON_PAGE, RequestTarget.PASSWORD),
    "code_request": (RequestAction.SAY_ON_CALL, RequestTarget.ONE_TIME_CODE),
    "payment_or_gift_card_request": (RequestAction.PAY_OR_TRANSFER, RequestTarget.MONEY),
    "money_transfer_request": (RequestAction.PAY_OR_TRANSFER, RequestTarget.MONEY),
    "personal_information_request": (RequestAction.TYPE_ON_PAGE, RequestTarget.IDENTITY_DETAILS),
    "remote_access_request": (RequestAction.INSTALL_OR_ALLOW, RequestTarget.DEVICE),
    "callback_request": (RequestAction.CALL_NUMBER, RequestTarget.NOTHING),
    "unexpected_attachment": (RequestAction.OPEN_ATTACHMENT, RequestTarget.NOTHING),
    "secrecy_request": (RequestAction.KEEP_SECRET, RequestTarget.NOTHING),
}


def requests_of(scenario: Scenario) -> tuple[MessageRequest, ...]:
    """The requests a careful reader finds: one of its kind per request flag."""
    return tuple(
        MessageRequest(action=action, target=target, evidence=flag.evidence)
        for flag in scenario.red_flags
        if flag.category.value in _REQUEST_OF
        for action, target in [_REQUEST_OF[flag.category.value]]
    )


def passing_output(
    scenario: Scenario, requests: tuple[MessageRequest, ...] | None = None
) -> ReviewOutput:
    """A reviewer's reply that passes every question, quoting the explanation."""
    quote = scenario.explanation.split(".")[0]
    return ReviewOutput(
        requests=requests_of(scenario) if requests is None else requests,
        answers=tuple(
            ReviewAnswer(question=q.id, passes=True, quote=quote, reason="It holds.")
            for q in questions_for(scenario.answer)
        ),
    )


def passing_review(scenario: Scenario) -> ScenarioReview:
    review = reviewed(scenario, passing_output(scenario), model_id=FAKE_MODEL)
    assert review.rejected is None, review.rejected
    assert review.rubric == REVIEW_RUBRIC
    return review


def with_review(scenario: Scenario) -> Scenario:
    """The scenario as a fill publishes it: with a passing review under the rubric in force."""
    return scenario.model_copy(update={"review": passing_review(scenario)})


def passing_reply(channel: ScenarioType, verdict: Verdict) -> dict[str, object]:
    """The JSON a reviewer that passes every question replies with, for any scenario of
    this channel and answer: each answer quotes the code-written verdict sentence, which
    every generated explanation starts with, and it reads no request of its own."""
    quote = verdict_sentence(channel, verdict).rstrip(".")
    return {
        "requests": [],
        "answers": [
            {"question": q.id, "passes": True, "quote": quote, "reason": "It holds."}
            for q in questions_for(verdict)
        ],
    }
