"""The plan side of the content-quality rules: what a plan draws and tells the model, so a
newly generated scenario is right the first time (the validators in
phishai.domain.content_quality and generation refuse what is not, with one corrective
retry): a mailbox that fits the message, the sender's register, and the prompt's rules."""

from random import Random

import pytest

from phishai.domain.content_quality import (
    dangling_reference,
    explanation_problem,
    genuine_secret_ask,
    red_flag_problem,
    unfilled_content,
)
from phishai.domain.generation import (
    GENERATION_SYSTEM_PROMPT,
    RELATIVE_DATES_RULE,
    GenerationPlan,
    build_generation_prompt,
    plan_for,
)
from phishai.domain.models import (
    EmailContent,
    IndicatorCategory,
    RedFlag,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import (
    ATTACKER_LOCAL_PARTS,
    LEGITIMATE_LOCAL_PARTS,
    PRETEXTS,
    MailboxRole,
    Pretext,
    automated_sender,
    draw_identities,
    hands_off_to_person,
    mailbox_fits,
    mailbox_roles,
)
from phishai.domain.progression.standing import template_companies, template_id
from tests.plans import pretext

_EMAILS = [p for p in PRETEXTS if p.live and p.scenario_type is ScenarioType.EMAIL]


@pytest.mark.parametrize("p", _EMAILS, ids=lambda p: p.id)
def test_every_mailbox_a_plan_draws_fits_its_message(p: Pretext) -> None:
    names = LEGITIMATE_LOCAL_PARTS if p.verdict is Verdict.LEGITIMATE else ATTACKER_LOCAL_PARTS
    assert any(mailbox_fits(n, p) for n in names)
    rng = Random(f"mailbox:{p.id}")
    for _ in range(40):
        assert mailbox_fits(draw_identities(p.verdict, rng, p).sender_local_part, p)


def test_mailbox_roles_read_the_mailbox_and_the_display_name() -> None:
    assert mailbox_roles("statements") == {MailboxRole.STATEMENTS}
    assert mailbox_roles("security-noreply") == {MailboxRole.SECURITY}
    assert mailbox_roles("help.center") == {MailboxRole.SUPPORT}
    assert mailbox_roles(" Careers") == {MailboxRole.CAREERS}
    assert mailbox_roles("no-reply") == mailbox_roles("notifications") == frozenset()
    repair = pretext("email-repair-appointment-booked")
    assert not mailbox_fits("statements", repair)
    assert mailbox_fits("support", repair)
    assert mailbox_fits("statements", pretext("email-statement-ready"))
    assert not mailbox_fits("support", pretext("email-job-application-received"))
    assert mailbox_fits("careers", pretext("email-job-application-received"))


def test_the_register_is_read_from_the_entry() -> None:
    assert automated_sender(pretext("email-storage-nearly-full"))
    assert automated_sender(pretext("voice-bank-automated-declined-card-info"))
    assert automated_sender(pretext("voice-code-call-learner-chose"))
    assert not automated_sender(pretext("email-support-ticket-reply"))
    assert not automated_sender(pretext("voice-bank-says-call-card-number"))
    assert not automated_sender(pretext("email-product-update-notice"))  # a product team
    # A recording that hands the learner to a person may have one on the line.
    assert hands_off_to_person(pretext("voice-order-robocall-fraud-agent"))
    assert not hands_off_to_person(pretext("voice-bank-automated-declined-card-info"))


def _plan(entry: str, organization: str, seed: str = "p") -> GenerationPlan:
    p = pretext(entry)
    assert p.scenario_type is not None
    return plan_for(
        ORGANIZATIONS_BY_ID[organization],
        p,
        scenario_type=p.scenario_type,
        difficulty=p.difficulty[0],
        verdict=p.verdict,
        targets=(),
        rng=Random(seed),
        today=None,
    )


def test_the_prompt_asks_for_the_register_the_entry_has() -> None:
    automated = _plan("email-storage-nearly-full", "microsoft")
    prompt = build_generation_prompt(automated)
    assert "never a person's" in prompt
    assert automated.identities.agent_name not in prompt
    person = _plan("email-support-ticket-reply", "dropbox")
    assert f"Sign as {person.identities.agent_name}" in build_generation_prompt(person)
    call = build_generation_prompt(_plan("voice-bank-automated-declined-card-info", "chase"))
    assert "no person speaks" in call
    agent = _plan("voice-bank-says-call-card-number", "chase")
    assert "offers no keypad menu" in build_generation_prompt(agent)
    handed = _plan("voice-order-robocall-fraud-agent", "amazon")
    assert handed.identities.agent_name in build_generation_prompt(handed)


def test_the_system_prompt_states_each_rule_the_validators_hold() -> None:
    for rule in (
        "Tell one story",
        "never asks the learner to read out, repeat back",
        "no placeholders",
        "List each red flag category once",
        "never the learner's",
    ):
        assert rule in " ".join(GENERATION_SYSTEM_PROMPT.split())
    assert "never as the value of a labelled line" in RELATIVE_DATES_RULE


def test_the_library_keeps_companies_to_stories_they_can_be_about() -> None:
    """The company x entry table was audited for stories a company does not fit: the
    in-game giveaway now goes only to game companies."""
    giveaway = pretext("email-x-giveaway-login-code")
    assert giveaway.scenario_type is not None
    companies = template_companies(giveaway.verdict, giveaway.scenario_type)
    assert all(
        ORGANIZATIONS_BY_ID[o].sector.value == "gaming" for o in companies[template_id(giveaway)]
    )


# The plan-free checks on their own, with the cases the pool review found false alarms in.


def _email(body: str, *, link: bool = True) -> EmailContent:
    return EmailContent(
        from_name="Example",
        from_address="no-reply@example.com",
        subject="Notice",
        body=body,
        link_text="Help article" if link else None,
        link_url="https://example.com/help" if link else None,
    )


@pytest.mark.parametrize(
    "body",
    [
        "For more on how to free up space, see the help article below.\n\nThe team",
        "Questions? Visit the terms and details page linked below.\n\nThanks,\nThe team",
        "We have confirmed your details below.\n\nDevice: MacBook Pro\nStore: Fifth Avenue",
    ],
)
def test_below_pointing_at_the_link_or_at_what_follows_is_fine(body: str) -> None:
    assert dangling_reference(_email(body), Verdict.LEGITIMATE) is None


def test_a_link_below_in_an_email_without_one_dangles() -> None:
    body = "Please use the link below to see your order.\n\nThe team"
    assert dangling_reference(_email(body, link=False), Verdict.PHISHING) is not None
    assert dangling_reference(_email(body), Verdict.PHISHING) is None


def test_a_page_may_point_to_its_form_below() -> None:
    page = WebContent(
        url="https://example.com/verify",
        page_title="Verify",
        brand_name="Example",
        form_fields=("Code",),
        submit_label="Verify",
        notice="Enter the code from your app in the field below.",
    )
    assert dangling_reference(page, Verdict.LEGITIMATE) is None


@pytest.mark.parametrize(
    "text",
    [
        "1. Enter your email and password as usual.",  # sign-in steps on the company's site
        "Never share this code with anyone, not even us.",
        "We will never ask you to read this code back.",
    ],
)
def test_the_genuine_secret_rule_leaves_warnings_and_sign_in_steps_alone(text: str) -> None:
    assert genuine_secret_ask(_email(text), Verdict.LEGITIMATE) is None


def test_a_phishing_message_asking_for_the_code_is_the_lesson_not_a_flaw() -> None:
    call = VoiceContent(
        caller_id="(312) 555-0142", claimed_identity="Bank", transcript="Read me the code."
    )
    assert genuine_secret_ask(call, Verdict.PHISHING) is None
    assert genuine_secret_ask(call, Verdict.LEGITIMATE) is not None


def test_unfilled_content_finds_leftovers_and_relative_field_values() -> None:
    assert unfilled_content(_email("Renewal Date: in 3 days\nAmount: $9.99")) is not None
    assert unfilled_content(_email("Your plan renews today at $9.99.")) is None
    assert unfilled_content(_email("Hi {{first_name}}, welcome.")) is not None
    assert unfilled_content(_email("Card ending in 4417. Ref: A7Q-4471.")) is None


def test_the_explanation_verdict_rule_reads_a_stated_verdict_not_advice() -> None:
    advice = "Call the number on your card to check whether the call was legitimate."
    assert explanation_problem(advice, Verdict.PHISHING) is None
    assert explanation_problem("This call is legitimate.", Verdict.PHISHING) is not None
    assert explanation_problem("Your domain sent this notice.", Verdict.LEGITIMATE) is not None


def test_a_category_the_rules_do_not_know_is_not_judged() -> None:
    """IndicatorCategory is an open enum: a category without a rule always passes, so a
    category the contract adds later is never refused for want of one."""
    flag = RedFlag(category=IndicatorCategory.POOR_GRAMMAR_OR_FORMATTING, evidence="anything")
    found = red_flag_problem(
        [flag],
        ["Example"],
        links=[],
        imitations=[],
        sender_domain=None,
        foreign=[],
        link_text=None,
    )
    assert found is None


@pytest.mark.parametrize(
    "transcript",
    [
        "Your code is 4 8 2 9 1 3. To hear it again, we can read the code out once more.",
        "Enter your code on the sign-in screen now. Never share it with anyone.",
    ],
)
def test_a_genuine_call_may_offer_to_repeat_the_code_and_say_where_to_type_it(
    transcript: str,
) -> None:
    call = VoiceContent(caller_id="(312) 555-0142", claimed_identity="Bank", transcript=transcript)
    assert genuine_secret_ask(call, Verdict.LEGITIMATE) is None


def test_a_card_attached_to_an_account_is_not_an_attachment() -> None:
    card = _email("The card attached to your account will be charged on renewal.")
    assert dangling_reference(card, Verdict.LEGITIMATE) is None
    receipt = _email("Your receipt is attached to this email.")
    assert dangling_reference(receipt, Verdict.LEGITIMATE) is not None


def test_the_learners_own_registered_address_is_not_a_domain_claim() -> None:
    sent = "The code went to the email address you registered, from Google's own domain."
    assert explanation_problem(sent, Verdict.LEGITIMATE) is None


# The independent review's cases: realistic text the rules must leave alone, and asks they
# must still find.


@pytest.mark.parametrize(
    "line",
    [
        "URGENT: within 24 hours your account will be suspended.",
        "Action required: today is the last day to verify.",
        "Important: in 24 hours your access ends.",
        "Reminder: tomorrow at 3 pm is your appointment.",
        "Delivery window: today between 2 and 4",
        "Arriving: Tomorrow",
        "Date: Today",
    ],
)
def test_a_labelled_sentence_or_a_day_name_is_not_an_unfilled_field(line: str) -> None:
    assert unfilled_content(_email(f"Hi Sam,\n\n{line}\n\nThe team")) is None


@pytest.mark.parametrize(
    "line", ["Check-in: in 10 days", "Appointment Date: in 3 days at 2:00 PM", "Due: within 5 days"]
)
def test_a_day_count_as_a_labelled_value_is_an_unfilled_field(line: str) -> None:
    assert unfilled_content(_email(f"Hi Sam,\n\n{line}\n\nThe team")) is not None


@pytest.mark.parametrize(
    "body",
    [
        "Your card is attached to your account.",
        "Your items are below:\nMug x1\nBest,\nSam",
        "The price fell below the limit you set, so no action is needed.",
    ],
)
def test_ordinary_attached_and_below_are_not_dangling(body: str) -> None:
    assert dangling_reference(_email(body, link=False), Verdict.LEGITIMATE) is None


@pytest.mark.parametrize(
    ("explanation", "verdict"),
    [
        ("Your own website is not involved; the company's domain is.", Verdict.LEGITIMATE),
        ("This is a scam if you did not request it, but here you did.", Verdict.LEGITIMATE),
    ],
)
def test_a_negated_or_hedged_claim_is_not_one(explanation: str, verdict: Verdict) -> None:
    assert explanation_problem(explanation, verdict) is None


@pytest.mark.parametrize(
    ("transcript", "asks"),
    [
        ("Please read me the six numbers we texted you.", True),
        ("Say the number on your screen back to me.", True),
        ("Read the code out loud to yourself, then type it in.", False),
    ],
)
def test_a_secret_asked_back_by_its_numbers_is_found(transcript: str, asks: bool) -> None:
    call = VoiceContent(caller_id="(312) 555-0142", claimed_identity="Bank", transcript=transcript)
    assert (genuine_secret_ask(call, Verdict.LEGITIMATE) is not None) is asks


def test_a_persons_call_that_mentions_a_receipt_is_not_automated() -> None:
    for entry in (
        "voice-security-software-cancel-callback",
        "voice-streaming-cancel-confirm-callback",
    ):
        assert not automated_sender(pretext(entry))


def test_a_support_reply_that_says_do_not_reply_may_still_be_signed_by_its_agent() -> None:
    from tests.unit.test_content_quality import _rule  # noqa: PLC0415 (the shared helper)

    content = {
        "fromName": "Dropbox Support",
        "fromAddress": "no-reply@dropbox.com",
        "subject": "Re: files not syncing",
        "body": "Hi Sam,\n\nRestarting the desktop app fixes this. Please do not reply to this "
        "email; answer in your ticket instead.\n\nBest regards,\nSofia Hayes\nDropbox Support",
    }
    assert _rule("email-support-ticket-reply", "dropbox", content) is None
