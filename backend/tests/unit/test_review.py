"""The publish review (phishai.domain.review): a fixed rubric, pinned; a reply that fails
closed; the review stored with the item; and the schema stating what validation needs. No
model is called: the reviewer's replies are written here."""

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import (
    MessageRequest,
    RequestAction,
    RequestTarget,
    ReviewAnswer,
    Scenario,
    Verdict,
)
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.standing import ItemState, item_state, revalidated
from phishai.domain.review import (
    QUESTIONS,
    REVIEW_RUBRIC,
    Brief,
    ReviewOutput,
    brief_for,
    passed_review,
    questions_for,
    review_problem,
    review_prompt,
    review_schema,
    reviewed,
    rubric_fingerprint,
)
from tests.plans import pretext
from tests.pool_templates import demo_template
from tests.reviews import passing_output, with_review
from tests.schema_rules import assert_structured_output_schema, schema_gaps

POOL = {s.id: s for s in load_demo_pool()}
GENUINE_CALL = POOL["demo-voice-04"]
PHISHING_CALL = POOL["demo-voice-03"]

_SAMPLE_BRIEF = Brief(
    company="Wells Fargo",
    premise="the bank's automated line calls about unusual card activity",
    sender="the bank's automated fraud line",
    ask="asks the learner for nothing",
    register="automated: a notice or a recording, written or spoken by no person",
)


def test_the_rubric_is_pinned_to_what_the_reviewer_is_asked() -> None:
    """A change to the system prompt, a question, the schema or the prompt is a new rubric:
    every item reviewed under the old one is unverified until it is reviewed again, a paid
    run the owner approves (docs/architecture.md, Generated scenarios). Update the pin to
    the printed value only with that run planned."""
    assert rubric_fingerprint(GENUINE_CALL, _SAMPLE_BRIEF) == REVIEW_RUBRIC, rubric_fingerprint(
        GENUINE_CALL, _SAMPLE_BRIEF
    )


@pytest.mark.parametrize("verdict", list(Verdict))
def test_the_review_schema_is_closed_and_states_what_validation_needs(verdict: Verdict) -> None:
    schema = review_schema(verdict)
    assert_structured_output_schema(schema)
    gaps = schema_gaps(schema, ReviewOutput.model_json_schema(by_alias=True))
    assert gaps == [], gaps
    asked = schema["properties"]["answers"]["items"]["properties"]["question"]["enum"]
    assert asked == [q.id for q in questions_for(verdict)]


def _answers(scenario: Scenario, **failing: bool) -> tuple[ReviewAnswer, ...]:
    return tuple(
        a.model_copy(update={"passes": not failing.get(a.question, False)})
        for a in passing_output(scenario).answers
    )


def test_a_passing_reply_passes_and_is_stored_with_its_rubric_and_model() -> None:
    review = reviewed(GENUINE_CALL, passing_output(GENUINE_CALL), model_id="model-a")
    assert review.rejected is None
    assert review.rubric == REVIEW_RUBRIC
    assert review.model_id == "model-a"
    assert passed_review(GENUINE_CALL.model_copy(update={"review": review}))


@pytest.mark.parametrize("question", [q.id for q in QUESTIONS])
def test_any_failing_answer_refuses_the_scenario(question: str) -> None:
    for scenario in (GENUINE_CALL, PHISHING_CALL):
        if question not in {q.id for q in questions_for(scenario.answer)}:
            continue
        output = ReviewOutput(
            requests=passing_output(scenario).requests,
            answers=_answers(scenario, **{question: True}),
        )
        problem = review_problem(scenario, output)
        assert problem is not None
        assert problem[0] == f"review_{question}"


def test_the_review_fails_closed() -> None:
    answers = passing_output(GENUINE_CALL).answers
    missing = ReviewOutput(requests=(), answers=answers[1:])
    twice = ReviewOutput(requests=(), answers=(*answers, answers[0]))
    unquoted = ReviewOutput(
        requests=(),
        answers=(
            answers[0].model_copy(update={"quote": "words the call never says"}),
            *answers[1:],
        ),
    )
    invented = ReviewOutput(
        requests=(
            MessageRequest(
                action=RequestAction.TYPE_ON_PAGE,
                target=RequestTarget.NOTHING,
                evidence="words the call never says",
            ),
        ),
        answers=answers,
    )
    wrong_question = ReviewOutput(
        requests=(),
        answers=(answers[0].model_copy(update={"question": "flags_shown"}), *answers[1:]),
    )
    codes = [
        review_problem(GENUINE_CALL, o)
        for o in (missing, twice, unquoted, invented, wrong_question)
    ]
    assert [c[0] if c else None for c in codes] == [
        "review_incomplete",
        "review_incomplete",
        "review_unquoted",
        "request_not_quoted",
        "review_incomplete",
    ]


def test_a_review_quote_may_come_from_the_flags_or_the_explanation() -> None:
    flag = PHISHING_CALL.red_flags[0].evidence
    answers = tuple(a.model_copy(update={"quote": flag}) for a in _answers(PHISHING_CALL))
    output = ReviewOutput(requests=passing_output(PHISHING_CALL).requests, answers=answers)
    assert review_problem(PHISHING_CALL, output) is None


def test_the_prompt_carries_the_brief_and_the_questions_and_never_a_learner() -> None:
    prompt = review_prompt(PHISHING_CALL, brief_for(PHISHING_CALL, pretext("voice-read-back-code")))
    assert "Chase" in prompt
    assert PHISHING_CALL.content.transcript in prompt  # type: ignore[union-attr]
    for q in questions_for(Verdict.PHISHING):
        assert q.id in prompt


def test_a_review_under_another_rubric_leaves_the_item_unverified() -> None:
    old = with_review(GENUINE_CALL)
    assert old.review is not None
    stale = old.model_copy(update={"review": old.review.model_copy(update={"rubric": "older"})})
    template = demo_template(GENUINE_CALL)
    assert item_state(pool_item(old, template, ItemUse.PRACTICE)) is ItemState.LIVE
    item = pool_item(stale, template, ItemUse.PRACTICE)
    assert item.reviewed is None
    assert item_state(item) is ItemState.UNVERIFIED
    assert item_state(revalidated(item, stale)) is ItemState.UNVERIFIED
