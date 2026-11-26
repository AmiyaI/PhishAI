"""Finished, coherent scenarios: every string of the independent review of PR 31 (round
one), both directions, through the real validation paths, and property tests of the
structured rules.

Each property is decided by one mechanism (phishai.domain.content_quality, docstring):
- exact structure of the text: template leftovers, a date field holding a relative offset;
- exact structure the generator commits to: the requests it declares
  (ScenarioStructure.requests) and its register (planned_register), held to exact rules;
- the explanation's verdict sentence, written by code;
- the publish review (phishai.domain.review) for what needs reading: one story, whether a
  quote shows urgency or an offer too good to be true, a reason that contradicts the
  verdict, a reference to something absent, and on its own reading the requests the
  generator may have left out.

The paths: generation (build_scenario, as the Bedrock adapter runs it on model output), the
stored scenario (check_stored_scenario and standing.revalidated, what the owner's free
revalidation runs), and the publish review (review.reviewed, with a fake reviewer's reply,
as the adapter runs it on the reviewer's). No model is called: whether the configured model
answers a rubric question rightly is not something a test here can show.
"""

from collections.abc import Sequence
from random import Random
from typing import Any

import pytest

from phishai.domain.content_quality import (
    REQUEST_FITS,
    explanation_of,
    flag_problem,
    request_problem,
    stated_verdict,
    unfilled_content,
    verdict_sentence,
)
from phishai.domain.generation import (
    AUTOMATED,
    GeneratedScenario,
    GenerationPlan,
    GenerationRejectedError,
    check_stored_scenario,
    generation_schema,
    planned_register,
)
from phishai.domain.models import (
    DISCLOSING_ACTIONS,
    SECRET_TARGETS,
    EmailContent,
    IndicatorCategory,
    MessageRequest,
    RedFlag,
    RegisterKind,
    RequestAction,
    RequestTarget,
    ReviewAnswer,
    Scenario,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.standing import ItemState, item_state, revalidated
from phishai.domain.review import ReviewOutput, questions_for, reviewed
from tests.plans import build, plan, pretext
from tests.reviews import passing_output

_A, _T = RequestAction, RequestTarget


def _request(action: RequestAction, target: RequestTarget, evidence: str) -> dict[str, str]:
    return {"action": action.value, "target": target.value, "evidence": evidence}


def _output(
    content: dict[str, Any],
    *,
    requests: Sequence[dict[str, str]] = (),
    flags: Sequence[tuple[str, str]] = (),
    explanation: str = "It asks for nothing sensitive, and every address is the company's own.",
) -> GeneratedScenario:
    return GeneratedScenario.model_validate(
        {
            "content": content,
            "requests": list(requests),
            "redFlags": [
                {"category": c, "evidence": e, "why": f"The quote shows {c}."} for c, e in flags
            ],
            "explanation": explanation,
        }
    )


def _plan(entry: str, organization: str) -> GenerationPlan:
    p = pretext(entry)
    assert p.scenario_type is not None
    return plan(
        p.scenario_type,
        p.verdict,
        organization,
        p.difficulty[0],
        (),
        pretext_id=entry,
    )


def _built(entry: str, organization: str, output: GeneratedScenario) -> Scenario:
    return build(output, _plan(entry, organization), "gen-1")


def _rule(entry: str, organization: str, output: GeneratedScenario) -> str | None:
    try:
        _built(entry, organization, output)
    except GenerationRejectedError as error:
        return error.code
    return None


def _stored_rule(scenario: Scenario, entry: str) -> str | None:
    """What the owner's free revalidation records for the stored scenario."""
    item = pool_item(scenario, f"tpl-{entry}", ItemUse.PRACTICE).model_copy(
        update={"checked": None}
    )
    return revalidated(item, scenario).rejected


def _old(scenario: Scenario) -> Scenario:
    """The scenario as one generated before structure was asked for stores it."""
    return scenario.model_copy(update={"structure": None, "review": None})


# 1. A genuine message never asks for a secret back (review blocker 1, should-fix 6).

_PAYPAL_CODE_CALL = (
    "Hello Jordan, this is an automated call from PayPal. You asked for a sign-in code moments "
    "ago. Your one-time code is 8 4 7 5 9 3. {middle} No one from PayPal will ever ask you for "
    "this code."
)
_PAYPAL_CALL = "voice-code-call-learner-chose"


def _paypal_call(middle: str) -> dict[str, Any]:
    return {
        "callerId": "(312) 555-0142",
        "claimedIdentity": "PayPal",
        "transcript": _PAYPAL_CODE_CALL.format(middle=middle),
    }


# Each string the review found the keyword rule let through, with the request it makes.
_ASKED_BACK = [
    ("Please read me the code so nobody else can access your account.", _T.ONE_TIME_CODE),
    ("We can read the code out again, then tell me your password.", _T.PASSWORD),
    ("Please read\nthe code back to me.", _T.ONE_TIME_CODE),
    ("Read me the number.", _T.ONE_TIME_CODE),
]


@pytest.mark.parametrize(("sentence", "target"), _ASKED_BACK)
def test_a_genuine_call_declaring_a_secret_said_back_is_refused(
    sentence: str, target: RequestTarget
) -> None:
    asked = sentence.rsplit(",", maxsplit=1)[-1].strip() if "tell me" in sentence else sentence
    output = _output(_paypal_call(sentence), requests=[_request(_A.SAY_ON_CALL, target, asked)])
    assert _rule(_PAYPAL_CALL, "paypal", output) == "genuine_secret_ask"


@pytest.mark.parametrize(("sentence", "target"), _ASKED_BACK)
def test_the_review_reads_a_secret_ask_the_generator_left_out(
    sentence: str, target: RequestTarget
) -> None:
    """The generator may leave the request out of its list: the deterministic rules then
    have nothing to hold, and the publish review's own reading catches it, at publish time
    and in every later free revalidation of the stored review."""
    unlisted = _output(_paypal_call(sentence))
    scenario = _built(_PAYPAL_CALL, "paypal", unlisted)  # nothing exact can see the prose
    asked = sentence.rsplit(",", maxsplit=1)[-1].strip() if "tell me" in sentence else sentence
    reading = (MessageRequest(action=_A.SAY_ON_CALL, target=target, evidence=asked),)
    review = reviewed(scenario, passing_output(scenario, reading), model_id="fake")
    assert review.rejected == "genuine_secret_ask"
    stored = scenario.model_copy(update={"review": review})
    assert _stored_rule(stored, _PAYPAL_CALL) == "genuine_secret_ask"
    # The same reading of a scenario stored before structure was asked for.
    old = _old(scenario)
    assert reviewed(old, passing_output(old, reading), model_id="fake").rejected == (
        "genuine_secret_ask"
    )


def test_the_reviews_genuine_safe_answer_refuses_it_too() -> None:
    sentence = "Please read me the code so nobody else can access your account."
    scenario = _built(_PAYPAL_CALL, "paypal", _output(_paypal_call(sentence)))
    answers = tuple(
        a if a.question != "genuine_safe" else a.model_copy(update={"passes": False})
        for a in passing_output(scenario).answers
    )
    output = ReviewOutput(requests=(), answers=answers)
    assert reviewed(scenario, output, model_id="fake").rejected == "review_genuine_safe"


@pytest.mark.parametrize(
    "middle",
    [
        "Again, your code is 8 4 7 5 9 3.",
        "Enter it on the sign-in screen you have open.",
        "We will never ask you to read this code back to us.",
        "Never\nshare this code.",
    ],
)
def test_a_genuine_call_that_reads_the_code_out_or_warns_passes(middle: str) -> None:
    requests = (
        [_request(_A.TYPE_ON_PAGE, _T.ONE_TIME_CODE, middle)] if middle.startswith("Enter") else []
    )
    assert _rule(_PAYPAL_CALL, "paypal", _output(_paypal_call(middle), requests=requests)) is None


_INTUIT_PAGE = {
    "url": "https://accounts.intuit.com/sign-in-verify",
    "pageTitle": "Verify it's you",
    "brandName": "Intuit",
    "formFields": ["Authenticator code"],
    "submitLabel": "Verify",
}


@pytest.mark.parametrize(
    "notice", ["Provide your one-time code to continue.", "Enter your one-time code to continue."]
)
def test_a_genuine_sign_in_page_may_ask_for_the_code_on_the_page(notice: str) -> None:
    page = {**_INTUIT_PAGE, "notice": notice}
    output = _output(page, requests=[_request(_A.TYPE_ON_PAGE, _T.ONE_TIME_CODE, notice)])
    assert _rule("web-authenticator-code-prompt", "intuit", output) is None


def test_a_non_secret_repeated_back_on_a_genuine_call_passes() -> None:
    said = "Repeat your delivery address back to me."
    call = {
        "callerId": "(312) 555-0142",
        "claimedIdentity": "PayPal support",
        "transcript": "Hi Jordan, this is Marcus Chen from PayPal support, calling back about "
        f"the case you opened this morning. {said} Thanks, the case is now closed.",
    }
    output = _output(call, requests=[_request(_A.SAY_ON_CALL, _T.CONTACT_DETAILS, said)])
    assert _rule("voice-support-case-callback", "paypal", output) is None


# 2. The explanation's verdict is code's; a contradicting reason is the review's (blocker 2).


@pytest.mark.parametrize(
    ("entry", "organization", "content", "reasons"),
    [
        (
            _PAYPAL_CALL,
            "paypal",
            _paypal_call("Again, your code is 8 4 7 5 9 3."),
            "This call is phishing because it claims to be PayPal.",
        ),
        (
            _PAYPAL_CALL,
            "paypal",
            _paypal_call("Again, your code is 8 4 7 5 9 3."),
            "The domain belongs to you.",
        ),
    ],
)
def test_a_reason_that_contradicts_the_verdict_is_the_reviews_to_refuse(
    entry: str, organization: str, content: dict[str, Any], reasons: str
) -> None:
    scenario = _built(entry, organization, _output(content, explanation=reasons))
    # The verdict the learner reads first is the plan's, written by code.
    assert scenario.explanation.startswith(verdict_sentence(scenario.type, Verdict.LEGITIMATE))
    assert stated_verdict(scenario.explanation) is Verdict.LEGITIMATE
    answers = tuple(
        a if a.question != "explanation_right" else a.model_copy(update={"passes": False})
        for a in passing_output(scenario).answers
    )
    review = reviewed(scenario, ReviewOutput(requests=(), answers=answers), model_id="fake")
    assert review.rejected == "review_explanation_right"


_VERIZON_REFUND = "email-refund-reply-bank-details"
_REFUND_BODY = (
    "Hi Ravi,\n\nWe found a duplicate charge on your account from within the past month. Reply "
    "with your bank account and routing numbers within 48 hours so we can pay your refund of "
    "$25. No password is required.\n\nVerizon Refunds"
)
_REFUND = {
    "fromName": "Verizon Refunds",
    "fromAddress": "fixture-only@verizon-secure-login.test",
    "subject": "A refund is waiting for you",
    "body": _REFUND_BODY,
}
_ASK = "Reply with your bank account and routing numbers"
_REFUND_REQUESTS = [_request(_A.REPLY_TO_SENDER, _T.BANK_DETAILS, _ASK)]
_REFUND_FLAGS = [
    ("personal_information_request", _ASK),
    ("lookalike_domain", "verizon-secure-login.test"),
]


def _refund(
    extra: Sequence[tuple[str, str]] = (),
    requests: Sequence[dict[str, str]] = tuple(_REFUND_REQUESTS),
    body: str = _REFUND_BODY,
) -> GeneratedScenario:
    return _output(
        {**_REFUND, "body": body},
        requests=requests,
        flags=[*_REFUND_FLAGS, *extra],
        explanation="It asks you to email your bank details, which Verizon never asks for.",
    )


def test_a_phishing_explanation_starts_with_the_phishing_verdict() -> None:
    scenario = _built(_VERIZON_REFUND, "verizon", _refund())
    assert scenario.explanation.startswith("This email is phishing. ")
    assert stated_verdict(scenario.explanation) is Verdict.PHISHING


# 3. A request flag points at a request of its kind; other flags are the review's (blocker 3).


def test_a_credential_flag_quoting_no_request_for_one_is_refused_on_every_path() -> None:
    no_password = _refund([("credential_request", "No password is required.")])
    assert _rule(_VERIZON_REFUND, "verizon", no_password) == "flag_request_unsupported"
    # Stored before structure was asked for: the review's reading holds it the same way.
    scenario = _built(_VERIZON_REFUND, "verizon", _refund())
    old = _old(scenario).model_copy(
        update={
            "red_flags": (
                *scenario.red_flags,
                RedFlag(
                    category=IndicatorCategory.CREDENTIAL_REQUEST,
                    evidence="No password is required.",
                ),
            )
        }
    )
    reading = (MessageRequest(action=_A.REPLY_TO_SENDER, target=_T.BANK_DETAILS, evidence=_ASK),)
    assert reviewed(old, passing_output(old, reading), model_id="fake").rejected == (
        "flag_request_unsupported"
    )


@pytest.mark.parametrize(
    ("category", "evidence"),
    [("urgency_or_threat", "duplicate charge on your account"), ("too_good_to_be_true", "$25")],
)
def test_whether_a_quote_shows_urgency_or_an_offer_is_the_reviews(
    category: str, evidence: str
) -> None:
    """No keyword list decides these: the exact rules let them through, and the review's
    flags_shown answer keeps a quote that does not show its sign out of the pool."""
    scenario = _built(_VERIZON_REFUND, "verizon", _refund([(category, evidence)]))
    answers = tuple(
        a if a.question != "flags_shown" else a.model_copy(update={"passes": False})
        for a in passing_output(scenario).answers
    )
    review = reviewed(scenario, ReviewOutput(requests=(), answers=answers), model_id="fake")
    assert review.rejected == "review_flags_shown"


def test_urgency_that_the_keyword_rule_refused_passes() -> None:
    body = _REFUND_BODY.replace("No password is required.", "Time is running out.")
    output = _refund([("urgency_or_threat", "Time is running out.")], body=body)
    assert _rule(_VERIZON_REFUND, "verizon", output) is None


@pytest.mark.parametrize(
    ("entry", "organization", "sentence", "category", "asked"),
    [
        (
            "voice-refund-needs-remote-access",
            "amazon",
            "Let our technician operate your computer.",
            "remote_access_request",
            (_A.INSTALL_OR_ALLOW, _T.DEVICE),
        ),
        (
            _VERIZON_REFUND,
            "verizon",
            "Reply with where you live.",
            "personal_information_request",
            (_A.REPLY_TO_SENDER, _T.CONTACT_DETAILS),
        ),
    ],
)
def test_a_request_the_keyword_rule_did_not_recognise_passes(
    entry: str,
    organization: str,
    sentence: str,
    category: str,
    asked: tuple[RequestAction, RequestTarget],
) -> None:
    if entry == _VERIZON_REFUND:
        body = _REFUND_BODY.replace(f"{_ASK} within 48 hours", sentence)
        output = _output(
            {**_REFUND, "body": body},
            requests=[_request(*asked, sentence)],
            flags=[(category, sentence), ("lookalike_domain", "verizon-secure-login.test")],
        )
    else:
        call = {
            "callerId": "(312) 555-0142",
            "claimedIdentity": "Amazon refunds",
            "transcript": "Hi Jordan, this is Marcus Chen from the Amazon refund desk. We owe "
            f"you a refund for a cancelled order. {sentence} He will move the money for you.",
        }
        output = _output(call, requests=[_request(*asked, sentence)], flags=[(category, sentence)])
    assert _rule(entry, organization, output) is None


def test_categories_without_an_exact_rule_pass_end_to_end() -> None:
    """Every category the exact rules have no rule for (not a domain or request category)
    passes them, through build_scenario. A category the contract adds later can only be
    stored once the backend's IndicatorCategory names it (contract 1.5.0 rule: two
    releases); the rules have no list of categories to accept, only of the ones they hold,
    which the constructed unknown value below shows."""
    domain = {
        IndicatorCategory.LOOKALIKE_DOMAIN,
        IndicatorCategory.SUSPICIOUS_LINK,
        IndicatorCategory.SENDER_MISMATCH,
    }
    unruled = [
        c
        for c in IndicatorCategory
        if c not in domain and c not in REQUEST_FITS and c.value != "poor_grammar_or_formatting"
    ]
    assert {c.value for c in unruled} == {
        "urgency_or_threat",
        "impersonation",
        "too_good_to_be_true",
    }
    quotes = {
        "urgency_or_threat": "within 48 hours",
        "impersonation": "Verizon Refunds",
        "too_good_to_be_true": "$25",
    }
    for category in unruled:
        output = _refund([(category.value, quotes[category.value])])
        assert _rule(_VERIZON_REFUND, "verizon", output) is None, category
    unknown = RedFlag.model_construct(
        category="future_category",  # type: ignore[arg-type]  # no member names it yet
        evidence="within 48 hours",
    )
    content = EmailContent.model_validate(_REFUND)
    assert flag_problem([unknown], links=[], imitations=[], sender_domain=None, foreign=[],
                        link_text=None) is None  # fmt: skip
    assert request_problem([], content, Verdict.PHISHING, [unknown]) is None


# 5. The register is structure the plan fixes, never read from the prose (should-fix 5).


@pytest.mark.parametrize(
    "said",
    [
        "This is Marcus Chen from Wells Fargo. I'll transfer you to our automated line; press 1 "
        "to stay on the line.",
        "This is Marcus Chen from Wells Fargo. Do not press 1; please hang up and call the "
        "number on your card.",
    ],
)
def test_a_named_agent_may_mention_the_keypad(said: str) -> None:
    call = {"callerId": "(312) 555-0142", "claimedIdentity": "Wells Fargo", "transcript": said}
    requests = [_request(_A.CALL_NUMBER, _T.NOTHING, "call the number on your card")]
    output = _output(call, requests=requests if "hang up" in said else [])
    assert _rule("voice-bank-says-call-card-number", "wellsfargo", output) is None


def test_the_plan_fixes_the_register_fields_the_schema_offers() -> None:
    automated = _plan("voice-bank-automated-declined-card-info", "wellsfargo")
    person = _plan("voice-bank-says-call-card-number", "wellsfargo")
    email = _plan("email-storage-nearly-full", "microsoft")
    a = generation_schema(automated.scenario_type, planned_register(automated))["properties"]
    p = generation_schema(person.scenario_type, planned_register(person))["properties"]
    e = generation_schema(email.scenario_type, planned_register(email))["properties"]
    assert a["speaker"]["enum"] == [AUTOMATED]
    assert "keypadOptions" in a
    assert p["speaker"]["enum"] == ["Marcus Chen"]
    assert "keypadOptions" not in p
    assert "handsOffTo" not in p
    assert e["speaker"]["enum"] == [AUTOMATED]
    assert "keypadOptions" not in e


def test_a_declared_register_that_is_not_the_plans_is_refused() -> None:
    call = {
        "callerId": "(312) 555-0142",
        "claimedIdentity": "Wells Fargo",
        "transcript": "This is an automated call from Wells Fargo about a purchase on your card. "
        "Press 1 if you made it, or press 2 if you did not.",
    }
    output = _output(call, requests=[_request(_A.PRESS_KEY, _T.NOTHING, "Press 1")])
    entry = "voice-bank-automated-declined-card-info"
    assert _rule(entry, "wellsfargo", output) is None
    as_person = output.model_copy(update={"speaker": "Marcus Chen"})
    assert _rule(entry, "wellsfargo", as_person) == "register_mismatch"
    person = "voice-bank-says-call-card-number"
    menu = output.model_copy(update={"speaker": "Marcus Chen", "keypad_options": (_key("1"),)})
    assert _rule(person, "wellsfargo", menu) == "register_mismatch"


def _key(key: str) -> Any:
    from phishai.domain.generation import KeypadOption  # noqa: PLC0415 - the fixture's type

    return KeypadOption(key=key, does="Confirms the purchase.")


@pytest.mark.parametrize(
    "signature", ["Sofia Hayes", "SOFIA HAYES", "— Sofia Hayes", "José García"]
)
def test_no_spelling_of_a_signature_changes_a_stored_verdict(signature: str) -> None:
    """The prose register rule depended on spelling; there is none now. A stored automated
    notice is judged the same whatever its signature, and the review's register question
    reads it."""
    body = (
        "Hi Sam,\n\nYour Microsoft storage is nearly full. You can see what uses it, or "
        f"change your plan, in the OneDrive app.\n\nBest regards,\n{signature}"
    )
    email = {
        "fromName": "Microsoft",
        "fromAddress": "fixture-only@microsoft.com",
        "subject": "Your storage is nearly full",
        "body": body,
        "linkText": "How to free up space",
        "linkUrl": "https://support.microsoft.com/en-us/onedrive/free-up-space",
    }
    requests = [_request(_A.USE_OWN_APP, _T.NOTHING, "in the OneDrive app")]
    scenario = _built("email-storage-nearly-full", "microsoft", _output(email, requests=requests))
    assert _stored_rule(_old(scenario), "email-storage-nearly-full") is None


# 7. A reference to something absent is the review's; nothing exact refuses a full message.

_APPLE_REPAIR = "email-repair-appointment-booked"


def _apple(body: str) -> GeneratedScenario:
    return _output(
        {
            "fromName": "Apple",
            "fromAddress": "fixture-only@apple.com",
            "subject": "Your repair is confirmed",
            "body": body,
        }
    )


@pytest.mark.parametrize(
    "body",
    [
        "Hi Elena,\n\nThanks for booking a repair with us.\n\nDetails below:\nMacBook Pro\n"
        "Screen repair\nApple Support",
        "Hi Elena,\n\nThanks for booking a repair. We support attachments up to 20 MB if you "
        "reply about it.\n\nApple Support",
    ],
)
def test_a_finished_message_the_keyword_rules_refused_passes(body: str) -> None:
    assert _rule(_APPLE_REPAIR, "apple", _apple(body)) is None


def test_an_absent_attachment_is_the_reviews_to_refuse() -> None:
    body = "Hi Elena,\n\nNo action is needed, your receipt is attached.\n\nApple Support"
    scenario = _built(_APPLE_REPAIR, "apple", _apple(body))
    answers = tuple(
        a if a.question != "finished" else a.model_copy(update={"passes": False})
        for a in passing_output(scenario).answers
    )
    review = reviewed(scenario, ReviewOutput(requests=(), answers=answers), model_id="fake")
    assert review.rejected == "review_finished"


# 8. Relative time: one product rule, applied consistently (should-fix 8, first review 1).


def _lines(text: str) -> WebContent:
    return WebContent(
        url="https://www.apple.com/",
        page_title="Your booking",
        brand_name="Apple",
        form_fields=(),
        submit_label="Done",
        notice=text,
    )


@pytest.mark.parametrize(
    "text",
    [
        "check-in: in ten days",
        "Check-in:\nin 10 days",
        "Check-in: in eleven days",
        "Check-in: in 10 days",
        "Appointment Date: in 3 days at 2:00 PM",
        "Due date: in twenty-one days.",
        "Check-out:\n\nin a couple of weeks",
    ],
)
def test_a_date_field_holding_a_relative_offset_is_refused(text: str) -> None:
    problem = unfilled_content(_lines(text))
    assert problem is not None
    assert problem[0] == "relative_field_value"


@pytest.mark.parametrize(
    "text",
    [
        "Delivery estimate: within 3 days",
        "Your order ships in 3 days.",
        "URGENT: within 24 hours your account will be suspended.",
        "Action required: today is the last day to verify.",
        "Important: in 24 hours your access ends.",
        "Reminder: tomorrow at 3 pm is your appointment.",
        "Heads up: this week we are updating our terms.",
        "Note: today we updated terms",
        "Delivery window: today between 2 and 4",
        "Arriving: Tomorrow",
        "Date: Today",
        "Estimated delivery date: in 3 days",
        "Duration: 3 days",
        "Payment Deadline: within 2 business days",
        "Check-in: within 3 days",
    ],
)
def test_an_estimate_or_a_sentence_is_finished(text: str) -> None:
    assert unfilled_content(_lines(text)) is None


@pytest.mark.parametrize(
    "leftover", ["Hi {first_name},", "Hi [Customer Name],", "Hi <name>,", "Ref: [ORDER_ID]"]
)
def test_a_template_leftover_is_refused(leftover: str) -> None:
    problem = unfilled_content(_lines(leftover))
    assert problem is not None
    assert problem[0] == "unfilled_placeholder"


def test_a_to_do_list_is_not_a_leftover() -> None:
    assert unfilled_content(_lines("Add it to your todo list, then tap Done.")) is None


# Property tests of the structured rules.

_SECRETS = sorted(SECRET_TARGETS)
_OTHERS = sorted(set(RequestTarget) - SECRET_TARGETS)


def test_no_genuine_message_passes_with_a_secret_given_to_the_sender() -> None:
    """For any genuine item and any list of requests it declares: the list passes the
    genuine rule exactly when no request gives a secret (a code, password, card or bank
    details) to the sender, on the call or in a reply."""
    rng = Random(31)
    call = VoiceContent(
        caller_id="(312) 555-0142",
        claimed_identity="PayPal",
        transcript="Your code is 8 4 7 5 9 3. Read it back to me. Enter it on your own page.",
    )
    quotes = ["Read it back to me.", "Enter it on your own page.", "Your code is 8 4 7 5 9 3."]
    for _ in range(500):
        requests = [
            MessageRequest(
                action=rng.choice(list(RequestAction)),
                target=rng.choice(list(RequestTarget)),
                evidence=rng.choice(quotes),
            )
            for _ in range(rng.randint(0, 4))
        ]
        problem = request_problem(requests, call, Verdict.LEGITIMATE, [])
        leaks = any(r.action in DISCLOSING_ACTIONS and r.target in SECRET_TARGETS for r in requests)
        assert (problem is not None and problem[0] == "genuine_secret_ask") is leaks
        # A phishing message may ask anything of the sender: that is the lesson.
        assert request_problem(requests, call, Verdict.PHISHING, []) is None


def test_every_request_flag_points_at_a_request_of_its_kind() -> None:
    rng = Random(32)
    content = EmailContent(
        from_name="Verizon",
        from_address="fixture-only@verizon-secure-login.test",
        subject="Refund",
        body="Reply with your bank details. Call (312) 555-0142. Open the attached file.",
    )
    quotes = ["Reply with your bank details.", "Call (312) 555-0142.", "Open the attached file."]
    for _ in range(500):
        quote = rng.choice(quotes)
        request = MessageRequest(
            action=rng.choice(list(RequestAction)),
            target=rng.choice(list(RequestTarget)),
            evidence=quote,
        )
        category = rng.choice(sorted(REQUEST_FITS))
        flag = RedFlag(category=category, evidence=rng.choice(quotes))
        problem = request_problem([request], content, Verdict.PHISHING, [flag])
        wanted = REQUEST_FITS[category]
        points = (request.action in wanted or request.target in wanted) and flag.evidence == quote
        assert (problem is None) is points, (category, request, flag)


@pytest.mark.parametrize("channel", list(ScenarioType))
@pytest.mark.parametrize("verdict", list(Verdict))
def test_the_code_written_verdict_sentence_states_the_answer(
    channel: ScenarioType, verdict: Verdict
) -> None:
    rng = Random(33)
    for _ in range(50):
        reasons = rng.choice(
            [
                "This call is phishing because it claims to be PayPal.",
                "This message is legitimate, though it requests your bank details.",
                "It asks for nothing.",
            ]
        )
        assert stated_verdict(explanation_of(channel, verdict, reasons)) is verdict


def test_a_built_scenario_states_its_own_answer_first() -> None:
    for entry, organization, output in [
        (_VERIZON_REFUND, "verizon", _refund()),
        (_PAYPAL_CALL, "paypal", _output(_paypal_call("Again, your code is 8 4 7 5 9 3."))),
    ]:
        scenario = _built(entry, organization, output)
        assert stated_verdict(scenario.explanation) is scenario.answer


def test_a_stored_item_without_a_review_is_not_served() -> None:
    """Stored items were not generated with the structured fields, and nothing exact can
    read their semantic properties: they are unverified until the paid review judges them."""
    scenario = _built(_VERIZON_REFUND, "verizon", _refund())
    item = pool_item(scenario, f"tpl-{_VERIZON_REFUND}", ItemUse.PRACTICE)
    assert item.reviewed is None
    assert item_state(item) is ItemState.UNVERIFIED
    passed = reviewed(scenario, passing_output(scenario), model_id="fake")
    item = pool_item(scenario.model_copy(update={"review": passed}), item.template_id, item.use)
    assert item_state(item) is ItemState.LIVE


def test_every_question_is_asked_of_the_answer_it_is_about() -> None:
    phishing = {q.id for q in questions_for(Verdict.PHISHING)}
    genuine = {q.id for q in questions_for(Verdict.LEGITIMATE)}
    assert "flags_shown" in phishing - genuine
    assert "genuine_safe" in genuine - phishing
    assert {"one_story", "finished", "register", "explanation_right"} <= phishing & genuine


def test_the_planned_register_follows_the_entry() -> None:
    automated = planned_register(_plan("email-storage-nearly-full", "microsoft"))
    person = planned_register(_plan("voice-support-case-callback", "paypal"))
    assert automated is not None
    assert automated.kind is RegisterKind.AUTOMATED
    assert automated.name is None
    assert person is not None
    assert person.kind is RegisterKind.PERSON
    assert person.name == "Marcus Chen"
    assert planned_register(_plan("web-authenticator-code-prompt", "intuit")) is None


def test_review_answers_round_trip() -> None:
    answer = ReviewAnswer(question="finished", passes=True, quote="x", reason="y")
    assert ReviewAnswer.model_validate(answer.model_dump(by_alias=True)) == answer


def test_a_stored_scenario_that_fails_is_reported_by_check_stored_scenario() -> None:
    body = "Hi Elena,\n\nYour repair is booked.\nAppointment Date: in 3 days\n\nApple Support"
    scenario = _built(_APPLE_REPAIR, "apple", _apple("Hi Elena,\n\nYour repair is booked."))
    unfilled = scenario.model_copy(
        update={"content": scenario.content.model_copy(update={"body": body})}
    )
    with pytest.raises(GenerationRejectedError) as raised:
        check_stored_scenario(unfilled, pretext(_APPLE_REPAIR))
    assert raised.value.code == "relative_field_value"
    assert _stored_rule(_old(unfilled), _APPLE_REPAIR) == "relative_field_value"
