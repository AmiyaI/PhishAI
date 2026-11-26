"""Finished messages, by exact rules only (phishai.domain.content_quality and the sender fit
in phishai.domain.generation), in both directions, through the real paths: the unit rules,
generation (build_scenario, as the Bedrock adapter runs it on model output) and the stored
scenario (check_stored_scenario and standing.revalidated, what the owner's free
revalidation runs over every pool item).

Every string of the two outside reviews of PR #31 that belongs to these classes is here, in
the direction the review gave it (must refuse, or must pass), and so are the counter-examples
of the first independent review (labelled sentences that are not date fields), and the
cases of PR #34's two reviews: good items the first rules withdrew (two quotes sharing a
category, documented genuine senders, countdown labels, finished brackets and braces) must
pass, and the gaps they found (wrapped values, short visible fields, displayed and
registrable sender domains, "the learner", calls the learner placed) are closed. Where a
case is a judgement (which mailbox fits which message), its expected answer is written
out, never computed by the rule under test. Strings of
those reviews about meaning (a secret asked back, an explanation that contradicts the
verdict, whether a quote shows urgency, the register read from a signature, a reference to
something absent) are not decided by an exact rule, so none of them is here.
"""

from collections.abc import Sequence
from dataclasses import replace
from random import Random
from typing import Any

import pytest

from phishai.domain.content_quality import (
    explanation_problem,
    flag_problem,
    outbound_opening,
    unfilled_content,
)
from phishai.domain.generation import (
    RELATIVE_DATES_RULE,
    GenerationRejectedError,
    _check_sender_fits,
    build_generation_prompt,
    build_scenario,
    check_flag_evidence,
    check_safe_content,
    check_stored_scenario,
    make_plan,
)
from phishai.domain.lookalikes import combo_pool
from phishai.domain.models import (
    Content,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import (
    LEGITIMATE_LOCAL_PARTS,
    PRETEXTS,
    automated_sender,
    learner_placed,
    mailbox_fits,
)
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.standing import revalidated, template_companies
from tests.plans import IDENTITIES, PHISHING_EMAIL, generated, plan, pretext, with_flags

_I = IndicatorCategory


def stored(
    entry: str,
    organization: str,
    content: dict[str, Any],
    *,
    flags: Sequence[tuple[str, str]] = (),
    explanation: str = "It asks for nothing and every address in it is the company's own.",
) -> Scenario:
    """A scenario as the pool stores it, built without today's checks."""
    p = pretext(entry)
    return Scenario.model_validate(
        {
            "id": "pool-1",
            "type": p.scenario_type,
            "difficulty": p.difficulty[0],
            "content": content,
            "answer": p.verdict,
            "redFlags": [{"category": c, "evidence": e} for c, e in flags],
            "explanation": explanation,
            "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[organization]),
        }
    )


def _rule(entry: str, organization: str, content: dict[str, Any], **kwargs: Any) -> str | None:
    """The rule the stored scenario breaks, as check_stored_scenario reports it and the
    owner's revalidation records it (the two must agree)."""
    scenario = stored(entry, organization, content, **kwargs)
    try:
        check_stored_scenario(scenario, pretext(entry))
    except GenerationRejectedError as error:
        found: str | None = error.code
    else:
        found = None
    item = pool_item(scenario, f"tpl-{entry}", ItemUse.PRACTICE).model_copy(
        update={"checked": None}
    )
    assert revalidated(item, scenario).rejected == found
    return found


# 1. A point-in-time field holding only a relative offset; deadlines, estimates and
# sentences pass.


def _notice(text: str) -> WebContent:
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
        # The outside reviews' strings.
        "check-in: in ten days",
        "Check-in:\nin 10 days",
        "Check-in: in eleven days",
        # The live finding and its variants.
        "Check-in: in 10 days",
        "Appointment Date: in 3 days at 2:00 PM",
        "Check-out:\n\nin a couple of weeks",
        "Departure date: in twenty-one days.",
        "Pickup: 2 hours from now",
        # Whitespace: a blank line holding spaces, a value wrapped across lines, a
        # non-breaking space (the second review's gaps).
        "Check-in:\n \nin 10 days",
        "Check-in:\nin\n10 days",
        "Check-in: in\n10 days",
        "Check-in:\u00a0in 10 days",
        # Number words, compounds included.
        "Check-in: in one hundred days",
        "Reservation date: in a hundred and five days",
        "Start date: in two hundred and twenty-five days",
    ],
)
def test_a_point_in_time_field_holding_a_relative_offset_is_refused(text: str) -> None:
    problem = unfilled_content(_notice(text))
    assert problem is not None
    assert problem[0] == "relative_field_value"


@pytest.mark.parametrize(
    "text",
    [
        # The outside reviews' strings that must pass.
        "Delivery estimate: within 3 days",
        "Your order ships in 3 days.",
        # A deadline or countdown is finished content, and in phishing a pressure cue (both
        # reviews of this PR).
        "Expires: in 24 hours",
        "Code expires: in 10 minutes",
        "Payment due: in 5 days",
        "Link expires: in 24 hours",
        "Offer ends: in 3 days",
        "Deadline: 24 hours",
        "Due date: in twenty-one days.",
        "Expiration date: in 10 minutes",
        "Time remaining: 24 hours",
        "Valid for: 10 minutes",
        # The first independent review's: a labelled sentence is not a date field.
        "URGENT: within 24 hours your account will be suspended.",
        "Action required: today is the last day to verify.",
        "Important: in 24 hours your access ends.",
        "Reminder: tomorrow at 3 pm is your appointment.",
        "Heads up: this week we are updating our terms.",
        "Note: today we updated terms",
        "Note: in 2 days we will update our terms.",
        "Delivery window: today between 2 and 4",
        # A named day is a finished value; a window or an estimate in a date field too.
        "Arriving: Tomorrow",
        "Date: Today",
        "Estimated delivery date: in 3 days",
        "Payment Deadline: within 2 business days",
        "Check-in: within 3 days",
        # A duration is not a point in time, and a value with more after it is a sentence.
        "Duration: 3 days",
        "Check-in: in 10 days, from 3 pm, at the front desk of the hotel",
        "Check-in: Friday\nin 3 days we will send the door code.",
        "Check-in:\n\nIn 10 days your host will send the door code.",
    ],
)
def test_a_deadline_an_estimate_a_window_or_a_sentence_is_finished(text: str) -> None:
    assert unfilled_content(_notice(text)) is None


_BOOKING = "email-booking-confirmation"


def booking(body: str) -> dict[str, Any]:
    return {
        "fromName": "Airbnb",
        "fromAddress": "no-reply@airbnb.com",
        "subject": "Your booking is confirmed",
        "body": body,
        "linkText": "Cancellation policy",
        "linkUrl": "https://www.airbnb.com/help/article/149",
    }


def test_a_stored_booking_with_check_in_in_10_days_is_withdrawn_and_a_sentence_passes() -> None:
    unfilled = "Hi Ines,\n\nReference: B4K-7829\nCheck-in: in 10 days\nCheck-out: in 17 days\n"
    assert _rule(_BOOKING, "airbnb", booking(unfilled)) == "relative_field_value"
    filled = (
        "Hi Ines,\n\nYour stay starts in 10 days and ends a week later. Reference: B4K-7829.\n"
        "Read the cancellation policy before you travel.\n\nAirbnb"
    )
    assert _rule(_BOOKING, "airbnb", booking(filled)) is None


def test_the_dates_rule_asks_for_relative_dates_in_a_sentence() -> None:
    assert "in a sentence" in RELATIVE_DATES_RULE
    assert "never as the value of a date field such as Check-in:" in RELATIVE_DATES_RULE


def test_a_countdown_in_a_stored_phishing_email_is_kept() -> None:
    """The second review's case: a finished refund phishing email with "Expires: in 24
    hours" was withdrawn as a date field never filled in."""
    countdown = {**_REFUND, "body": f"{_REFUND['body']}\n\nExpires: in 24 hours"}
    rule = _rule(_REFUND_ENTRY, "verizon", countdown, flags=_REFUND_FLAGS, explanation=_PHISHING)
    assert rule is None


# 2. Unfilled template slots where content stands; finished brackets and braces pass.


@pytest.mark.parametrize(
    "leftover",
    [
        "Hi {first_name},",
        "Hi {{ name }},",
        "Hi ${name},",
        "Hi [Customer Name],",
        "Hi [Insert name],",
        "Hi <name>,",
        "Dear Mr. {last_name},",
        "Ref: [ORDER_ID]",
        "Total: %AMOUNT%",
        "Order number:\n[ORDER_NUMBER]",
        "Lorem ipsum dolor sit amet.",
        "TODO: add the tracking link",
        "Thanks for your order.\n\nBest regards,\n[Your Name]",
        "Thanks for your order.\n\nThanks, {agent_name}",
        "Hello Ana, this is [Agent Name] from Apple Support.",
        "Your repair is booked.\n{signature}",
    ],
)
def test_an_unfilled_slot_where_content_stands_is_refused(leftover: str) -> None:
    problem = unfilled_content(_notice(leftover))
    assert problem is not None
    assert problem[0] == "unfilled_placeholder"


@pytest.mark.parametrize(
    "text",
    [
        "Add it to your todo list, then tap Done.",
        "Card ending XXXX-4471.",
        "Location: TBD, we will confirm it by email.",
        "Press [Enter] to continue.",
        "Totals are shown below <3 items>.",
        # The second review's finished support replies: brackets and braces that are
        # content, not slots.
        "Open [Date and time] in Settings to change the display format.",
        "The template variable is {name}; replace it with the label you want.",
        "In your mail merge, type {{first_name}} where each customer's name goes.",
        "Choose [Name] in the column menu to sort your contacts.",
    ],
)
def test_finished_text_with_brackets_or_braces_is_not_a_slot(text: str) -> None:
    assert unfilled_content(_notice(text)) is None


def _form(*labels: str, submit: str = "Continue") -> WebContent:
    return WebContent(
        url="https://www.apple.com/",
        page_title="Sign in",
        brand_name="Apple",
        form_fields=labels,
        submit_label=submit,
    )


def test_a_slot_in_a_short_visible_field_is_refused() -> None:
    """The second review's escapes: the sender name, a form label, and the other short
    fields a learner sees (subject, caller name, button) are checked too."""
    refused: list[Content] = [
        _form("Email", "Password", "{field_name}", "Card number"),
        EmailContent(
            from_name="Apple {team}", from_address="no-reply@apple.com", subject="s", body="b"
        ),
        EmailContent(
            from_name="Apple",
            from_address="no-reply@apple.com",
            subject="Your order [ORDER_ID] has shipped",
            body="b",
        ),
        VoiceContent(
            caller_id="(312) 555-0142", claimed_identity="[Company Name]", transcript="Hello."
        ),
        _form("Email", submit="{button_label}"),
    ]
    for content in refused:
        problem = unfilled_content(content)
        assert problem is not None, content
        assert problem[0] == "unfilled_placeholder"
    kept: list[Content] = [
        _form("Email", "Password"),
        EmailContent(
            from_name="Apple", from_address="no-reply@apple.com", subject="[External] Hi", body="b"
        ),
        _form("Email", submit="[Enter]"),
    ]
    assert all(unfilled_content(content) is None for content in kept)


def test_a_slot_a_red_flag_quotes_is_shown_on_purpose() -> None:
    """The second review's case: a phishing email whose unfilled greeting is quoted as
    evidence shows it deliberately; the same greeting with no flag quoting it is refused."""
    content = EmailContent(
        from_name="PayPal",
        from_address="fixture-only@paypal-secure-login.test",
        subject="Confirm your account",
        body="Dear {first name},\n\nConfirm your account today.",
    )
    quoted = [RedFlag(category=_I.IMPERSONATION, evidence="Dear {first name}")]
    assert unfilled_content(content, quoted) is None
    problem = unfilled_content(content)
    assert problem is not None
    assert problem[0] == "unfilled_placeholder"


def test_a_leftover_in_a_stored_scenario_withdraws_it() -> None:
    body = "Hi [Customer Name],\n\nYour stay starts in 10 days. Reference: B4K-7829.\n\nAirbnb"
    assert _rule(_BOOKING, "airbnb", booking(body)) == "unfilled_placeholder"


# 3. The same words flagged twice under one category; two quotes of a category pass.

_VERIZON = ORGANIZATIONS_BY_ID["verizon"]
_REFUND_ENTRY = "email-refund-reply-bank-details"
_REFUND = {
    "fromName": "Verizon Refunds",
    "fromAddress": f"resolution-team@{combo_pool(_VERIZON)[0]}",
    "subject": "A refund is waiting for you",
    "body": "Hi Ravi,\n\nWe found a duplicate charge on your account from within the past "
    "month. Reply with your bank account and routing numbers within 48 hours so we can pay "
    "your refund.\n\nVerizon Refunds",
}
_REFUND_FLAGS = [
    ("personal_information_request", "Reply with your bank account and routing numbers"),
    ("impersonation", "Verizon Refunds"),
]
_PHISHING = "This asks for your bank details by email, which Verizon never does."


def test_the_same_words_flagged_twice_are_refused_and_two_quotes_of_a_category_pass() -> None:
    """Independent review blocker: all 19 items "each category once" withdrew were good
    (two different, instructive quotes sharing a category). Only the same or overlapping
    words flagged twice under one category is a duplicate."""
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=_REFUND_FLAGS, explanation=_PHISHING) is (
        None
    )
    overlapping = [*_REFUND_FLAGS, ("personal_information_request", "routing numbers")]
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=overlapping, explanation=_PHISHING) == (
        "duplicate_flag"
    )
    for twice in (("impersonation", "Verizon Refunds"), ("impersonation", "verizon refunds.")):
        flags = [*_REFUND_FLAGS, twice]
        assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=flags, explanation=_PHISHING) == (
            "duplicate_flag"
        )
    other = [*_REFUND_FLAGS, ("urgency_or_threat", "within 48 hours")]
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=other, explanation=_PHISHING) is None


@pytest.mark.parametrize(
    "flags",
    [
        # From the 19 good items the first version withdrew.
        [(_I.CREDENTIAL_REQUEST, "Password"), (_I.CREDENTIAL_REQUEST, "Recovery Phrase")],
        [
            (_I.PERSONAL_INFORMATION_REQUEST, "Photo ID"),
            (_I.PERSONAL_INFORMATION_REQUEST, "Selfie"),
        ],
        [
            (_I.MONEY_TRANSFER_REQUEST, "withdraw $8,000 in cash"),
            (_I.MONEY_TRANSFER_REQUEST, "a crypto machine"),
        ],
    ],
)
def test_two_different_quotes_may_share_a_category(
    flags: list[tuple[IndicatorCategory, str]],
) -> None:
    assert flag_problem(_flags(*flags), **_HOSTS) is None


def test_generation_sends_the_same_words_flagged_twice_back() -> None:
    output = with_flags(
        PHISHING_EMAIL,
        [
            *PHISHING_EMAIL["redFlags"],
            {"category": "urgency_or_threat", "evidence": "limited today"},
        ],
    )
    with pytest.raises(GenerationRejectedError) as raised:
        build_scenario(output, plan(), "gen-1")
    assert raised.value.code == "duplicate_flag"
    assert build_scenario(generated(PHISHING_EMAIL), plan(), "gen-1").id == "gen-1"


# 4. A domain flag quotes the host it is about.


def test_a_lookalike_flag_that_quotes_no_host_is_refused() -> None:
    def flags(evidence: str) -> list[dict[str, str]]:
        return [
            {"category": "urgency_or_threat", "evidence": "Your account will be limited today"},
            {"category": "lookalike_domain", "evidence": evidence},
            {"category": "credential_request", "evidence": "Confirm now"},
        ]

    for quoted in ("paypal-secure-login.test", "https://paypal-secure-login.test/confirm"):
        assert build_scenario(with_flags(PHISHING_EMAIL, flags(quoted)), plan(), "g").id == "g"
    with pytest.raises(GenerationRejectedError) as raised:
        build_scenario(with_flags(PHISHING_EMAIL, flags("Confirm now")), plan(), "g")
    assert raised.value.code == "flag_unsupported"


def _flags(*pairs: tuple[IndicatorCategory, str]) -> list[RedFlag]:
    return [RedFlag(category=c, evidence=e) for c, e in pairs]


_HOSTS: dict[str, Any] = {
    "links": ["paypal-secure-login.test"],
    "imitations": ["paypal-secure-login.test"],
    "sender": ["paypal-secure-login.test"],
    "foreign": ["paypal-secure-login.test"],
    "link_text": "Confirm now",
}


@pytest.mark.parametrize(
    ("flag", "rule"),
    [
        ((_I.SENDER_MISMATCH, "fixture-only@paypal-secure-login.test"), None),
        ((_I.SENDER_MISMATCH, "PayPal Security"), "flag_unsupported"),  # a name, not a host
        ((_I.SUSPICIOUS_LINK, "https://paypal-secure-login.test/confirm"), None),
        ((_I.SUSPICIOUS_LINK, "Confirm now"), None),  # the link's own text
        ((_I.SUSPICIOUS_LINK, "unless you confirm your login"), "flag_unsupported"),
        ((_I.LOOKALIKE_DOMAIN, "PAYPAL-SECURE-LOGIN.TEST"), None),
        ((_I.URGENCY_OR_THREAT, "today"), None),  # not a domain category: not held to a host
    ],
)
def test_each_domain_category_quotes_its_host(
    flag: tuple[IndicatorCategory, str], rule: str | None
) -> None:
    problem = flag_problem(_flags(flag), **_HOSTS)
    assert (problem[0] if problem else None) == rule


@pytest.mark.parametrize(
    ("sender", "evidence"),
    [
        # The second review's cases: the displayed Unicode form (the first letter is
        # Cyrillic) and the registrable part of a subdomain sender.
        ("fixture-only@\u0440aypal-secure-login.test", "\u0440aypal-secure-login.test"),
        ("fixture-only@mail.paypal-secure-login.test", "paypal-secure-login.test"),
        ("fixture-only@mail.paypal-secure-login.test", "mail.paypal-secure-login.test"),
        ("fixture-only@paypal-secure-login.test", "fixture-only@paypal-secure-login.test"),
    ],
)
def test_a_sender_flag_may_quote_the_displayed_or_registrable_domain(
    sender: str, evidence: str
) -> None:
    content = EmailContent(
        from_name="PayPal", from_address=sender, subject="Confirm", body="Hi Ana, confirm today."
    )
    hosts = check_safe_content(content)
    paypal = ORGANIZATIONS_BY_ID["paypal"]
    check_flag_evidence(_flags((_I.SENDER_MISMATCH, evidence)), paypal, hosts, content)
    with pytest.raises(GenerationRejectedError) as raised:
        check_flag_evidence(_flags((_I.SENDER_MISMATCH, "PayPal")), paypal, hosts, content)
    assert raised.value.code == "flag_unsupported"


# 5. A genuine email's specialised mailbox fits its type of message; a general one fits any.

_REPAIR_ENTRY = "email-repair-appointment-booked"
_REPAIR_BODY = (
    "Hello Elena,\n\nThank you for booking a repair with Apple. Your appointment for your "
    "MacBook Pro is in 3 days at 2:00 PM at the Apple Store on Fifth Avenue. Reference: "
    "AP7-M2K9-X5Q.\n\nBring your device with you. You can change the booking at "
    "support.apple.com.\n\nApple Support"
)


def _repair(sender: str, name: str = "Apple") -> dict[str, Any]:
    return {
        "fromName": name,
        "fromAddress": sender,
        "subject": "Your repair appointment is confirmed",
        "body": _REPAIR_BODY,
    }


@pytest.mark.parametrize(
    ("sender", "name", "rule"),
    [
        ("statements@apple.com", "Apple", "sender_role_mismatch"),  # the live finding
        ("billing@apple.com", "Apple", "sender_role_mismatch"),
        ("no-reply@apple.com", "Apple Billing", "sender_role_mismatch"),
        ("no-reply@apple.com", "Apple Rewards", "sender_role_mismatch"),
        ("no-reply@apple.com", "Apple", None),
        ("support@apple.com", "Apple Support", None),
        ("security-noreply@apple.com", "Apple Security", None),
        ("no-reply@apple.com", "Apple Store", None),
    ],
)
def test_a_genuine_email_comes_from_a_mailbox_that_fits_it(
    sender: str, name: str, rule: str | None
) -> None:
    assert _rule(_REPAIR_ENTRY, "apple", _repair(sender, name)) == rule


_STEAM_CODE = {
    "fromName": "Steam Support",
    "fromAddress": "support@steampowered.com",
    "subject": "Your Steam Guard code",
    "body": "Here is the Steam Guard code you just requested: 7H4K9.\nEnter it only in the "
    "Steam sign-in window you opened.\nNever share this code.",
}


@pytest.mark.parametrize(
    ("sender", "name"),
    [
        ("support@steampowered.com", "Steam Support"),
        ("noreply@steampowered.com", "Steam Support"),
        ("noreply@steampowered.com", "Steam"),
    ],
)
def test_a_documented_genuine_sender_passes(sender: str, name: str) -> None:
    """The second review's case: Steam's own Guard page lists support@steampowered.com and
    noreply@steampowered.com for its code emails, and "Steam Support" signs them."""
    content = {**_STEAM_CODE, "fromAddress": sender, "fromName": name}
    assert _rule("email-code-you-requested", "steam", content) is None


# Each case is a judgement made by reading the entry, not by the rule: a specialised
# mailbox on the message type it sends, on one it never sends, and general names on any.
_FITS = [
    ("email-statement-ready", "statements", True),
    ("email-bill-ready-autopay", "billing", True),
    ("email-purchase-receipt", "billing", True),
    ("email-shipping-confirmation", "shipping-notifications", True),
    ("email-delivered-notice-photo", "FedEx Delivery Manager", True),
    ("email-job-application-received", "careers", True),
    ("email-job-application-received", "Talent Acquisition", True),
    ("email-reward-points-earned", "Chase Rewards", True),
    ("email-delivered-notice-photo", "statements", False),  # the 9 clear withdrawals' kind
    ("email-new-signin-alert", "statements", False),
    ("email-password-reset-code-requested", "billing", False),
    ("email-signing-request-expected", "statements", False),
    ("email-x-refund-processed", "statements", False),
    ("email-purchase-receipt", "careers", False),
    ("email-code-you-requested", "Rewards Team", False),
    ("email-maintenance-notice", "jobs", False),
    # The three borderline withdrawals of the first version: general names.
    ("email-job-application-received", "support", True),
    ("email-purchase-receipt", "support", True),
    ("email-reward-points-earned", "support", True),
    ("email-code-you-requested", "support", True),
    ("email-code-you-requested", "Steam Support", True),
    ("email-new-signin-alert", "Snapchat Support", True),
    ("email-item-sold-notice", "security-noreply", True),
    ("email-tax-deadline-reminder", "no-reply", True),
    ("email-x-payment-received-notice", "account-services", True),
]


@pytest.mark.parametrize(("entry", "name", "fits"), _FITS)
def test_which_mailboxes_fit_which_messages(entry: str, name: str, fits: bool) -> None:
    assert mailbox_fits(name, pretext(entry)) is fits


def test_a_company_name_holding_a_role_word_is_left_out_whole() -> None:
    """A company whose name carries a specialised word is still the company: its names are
    left out of the display name, longest first, before the roles are read. Exercised with
    a company given the alias "Apple Rewards" (no real company has such a name today): left
    out whole, the name fits a repair; read as "Apple" alone, " Rewards" would not."""
    apple = ORGANIZATIONS_BY_ID["apple"]
    rewarded = replace(apple, aliases=(*apple.aliases, "Apple Rewards"))
    repair = replace(
        plan(ScenarioType.EMAIL, Verdict.LEGITIMATE, "apple", 2, (), pretext_id=_REPAIR_ENTRY),
        organization=rewarded,
        identities=replace(IDENTITIES, sender_local_part="no-reply"),
        today=None,
    )
    # The sender fit alone (generation._check_sender_fits): the rest of build_scenario
    # rightly refuses an organization that is not organizations.py's own.
    content = EmailContent.model_validate(_repair("no-reply@apple.com", "Apple Rewards"))
    _check_sender_fits(content, repair)
    with pytest.raises(GenerationRejectedError) as raised:
        _check_sender_fits(content, replace(repair, organization=apple))
    assert raised.value.code == "sender_role_mismatch"


def test_every_plan_draws_a_mailbox_that_fits_its_entry() -> None:
    rng = Random(31)
    for _ in range(600):
        drawn = make_plan(
            rng.choice([ScenarioType.EMAIL, ScenarioType.VOICE]),
            rng.randint(1, 5),
            rng.choice(list(Verdict)),
            (),
            rng,
            today=None,
        )
        assert mailbox_fits(drawn.identities.sender_local_part, drawn.pretext)


def test_every_genuine_email_entry_has_a_mailbox_to_draw() -> None:
    for p in PRETEXTS:
        if p.scenario_type is ScenarioType.EMAIL and p.verdict is Verdict.LEGITIMATE:
            assert any(mailbox_fits(m, p) for m in LEGITIMATE_LOCAL_PARTS), p.id


# 6. The register the prompt asks for comes from the entry's sender, not from every
# message having a named agent.

# The live email and call entries whose sender is a system (automated_sender, read from
# sender_role). Pinned, so a change to the words or the library is reviewed here.
_AUTOMATED_ENTRIES = frozenset(
    {
        "email-address-verification-code",
        "email-bank-card-paused-review-app",
        "email-bank-fraud-alert-real",
        "email-bill-payment-received",
        "email-bill-ready-autopay",
        "email-blocked-signin-attempt",
        "email-booking-confirmation",
        "email-card-expiring-notice",
        "email-checkout-payment-receipt",
        "email-code-you-requested",
        "email-crypto-withdrawal-sent",
        "email-delivered-notice-photo",
        "email-delivery-exception-notice",
        "email-esign-update-installer",
        "email-item-sold-notice",
        "email-new-signin-alert",
        "email-passkey-added-notice",
        "email-password-changed-confirmation",
        "email-password-reset-code-requested",
        "email-password-reset-requested",
        "email-pay-statement-ready",
        "email-post-removed-appeal-in-app",
        "email-postal-redelivery-fee",
        "email-price-change-notice",
        "email-purchase-receipt",
        "email-receipt-dispute-callback",
        "email-renewal-notice-in-advance",
        "email-security-plan-renewal-receipt",
        "email-shared-agreement-aitm",
        "email-shipping-confirmation",
        "email-shipping-label-receipt",
        "email-statement-ready",
        "email-storage-nearly-full",
        "email-support-ticket-form-signin",
        "email-tax-deadline-reminder",
        "email-tax-filing-accepted",
        "email-tax-refund-protected-file",
        "email-travel-expense-review",
        "email-voicemail-play-signin",
        "email-x-buyer-message-waiting",
        "email-x-item-purchase-receipt",
        "email-x-payment-received-notice",
        "email-x-recovery-request-confirmed",
        "email-x-refund-processed",
        "email-x-trial-ending-reminder",
        "email-x-trip-reminder",
        "voice-account-notice-robocall-callback",
        "voice-bank-automated-declined-card-info",
        "voice-bank-automated-fraud-keypress",
        "voice-bank-fraud-check-in-app",
        "voice-code-call-learner-chose",
        "voice-order-robocall-fraud-agent",
        "voice-recruiter-task-deposit",
        "voice-renewal-robocall-press-one",
        "voice-streaming-renewal-robocall",
    }
)


def _live_spoken_or_written() -> list[Any]:
    kinds = (ScenarioType.EMAIL, ScenarioType.VOICE)
    return [p for p in PRETEXTS if p.scenario_type in kinds and not (p.retired or p.alias_of)]


def test_which_entries_are_automated_is_pinned() -> None:
    found = frozenset(p.id for p in _live_spoken_or_written() if automated_sender(p))
    assert found == _AUTOMATED_ENTRIES


def test_the_prompt_asks_for_the_entrys_register() -> None:
    automated_email = plan(
        ScenarioType.EMAIL, Verdict.LEGITIMATE, "airbnb", 2, (), pretext_id=_BOOKING
    )
    prompt = build_generation_prompt(automated_email)
    assert "It is automated: sign it with the company's or a team's name" in prompt
    assert "Sign as" not in prompt
    person = plan(ScenarioType.EMAIL, Verdict.LEGITIMATE, "apple", 2, (), pretext_id=_REPAIR_ENTRY)
    assert f"Sign as {person.identities.agent_name}" in build_generation_prompt(person)
    robocall = pretext("voice-renewal-robocall-press-one")
    assert robocall.scenario_type is ScenarioType.VOICE
    voiced = build_generation_prompt(
        plan(ScenarioType.VOICE, robocall.verdict, "amazon", 3, (), pretext_id=robocall.id)
    )
    assert "an automated recording for" in voiced
    assert "that names no person, unless it connects them to one" in voiced
    assert "The caller is" not in voiced


def test_a_person_forwarding_a_notice_is_not_automated() -> None:
    """Nit: "a buyer ..., forwarding a payment notice" read as automated, so a buyer's
    email was told to sign as the company. The sender is the role's head; a notice that
    arrives via a service is the service's."""
    assert not automated_sender(pretext("email-marketplace-overpaid-send-back"))
    assert automated_sender(pretext("email-shared-agreement-aitm"))


# 6b. A call the learner placed is answered.

_PLACED_ENTRIES = frozenset(
    {
        "voice-invoice-callback-agent-card",
        "voice-learner-calls-after-number-change-alert",
        "voice-learner-calls-app-number-damaged-order",
        "voice-learner-calls-bank-wrong-payee",
        "voice-learner-calls-bill-number-charge-question",
        "voice-learner-calls-card-number-dispute",
        "voice-learner-calls-card-number-lost-card",
        "voice-learner-calls-card-number-question",
        "voice-learner-calls-card-number-redeem-points",
        "voice-learner-calls-carrier-book-store-visit",
        "voice-learner-calls-carrier-number-delayed-parcel",
        "voice-learner-calls-carrier-port-out-pin",
        "voice-learner-calls-crypto-withdrawal-pending",
        "voice-learner-calls-noticed-account-change",
        "voice-learner-calls-official-number-locked-out",
        "voice-learner-calls-statement-number-charge",
        "voice-learner-calls-support-plan-renewal",
        "voice-support-callback-screen-share",
        "voice-techsupport-popup-callback",
    }
)


def test_which_calls_the_learner_placed_is_pinned() -> None:
    assert frozenset(p.id for p in PRETEXTS if learner_placed(p)) == _PLACED_ENTRIES


@pytest.mark.parametrize(
    "opening",
    [
        # Live genuine items of calls the learner placed (independent review).
        "Hi Ben, this is Olivia Diaz with Wells Fargo Card Services. I'm calling to confirm "
        "that we've received your report about your lost card.",
        "Hi Elena, this is Ben Brooks calling from UPS Customer Service. I have good news.",
        "Hi Ben, this is Jonah Diaz calling from AT&T Billing. I'm returning your call about "
        "the charge increase on your account.",
        "Hi Ben, this is Elena Okafor with Discover's customer service team, calling about "
        "your account.",
        "Hi Ben, this is Jonah Garcia from Cash App support. We're reaching out about your "
        "withdrawal request.",
    ],
)
def test_an_outbound_opening_is_refused(opening: str) -> None:
    problem = outbound_opening(opening)
    assert problem is not None
    assert problem[0] == "outbound_opening"


@pytest.mark.parametrize(
    "opening",
    [
        "Hi Chloe, this is Aisha Silva with Verizon support. Thanks for calling in today. I'm "
        "happy to help you book a store appointment.",
        "Thank you for calling Chase. This is Daniel. How can I help you today?",
        "Hi Marcus, this is Kenji Young from Bank of America's disputes team. Thanks for "
        "calling about the charge. I can see it here.",
        "Thanks for calling UPS, this is Ben. I see you're calling about a delayed parcel.",
        # Past the opening, a warning that quotes a scammer is the agent's own lesson.
        "Thank you for calling Chase. This is Daniel. I can see the card. I have cancelled "
        "it. If anyone says I'm calling from Chase and asks for your PIN, hang up.",
    ],
)
def test_an_answer_is_kept(opening: str) -> None:
    assert outbound_opening(opening) is None


def _lost_card(transcript: str) -> dict[str, Any]:
    return {"callerId": "(312) 555-0142", "claimedIdentity": "Chase", "transcript": transcript}


def test_a_stored_call_the_learner_placed_that_opens_as_outbound_is_withdrawn() -> None:
    entry = "voice-learner-calls-card-number-lost-card"
    outbound = (
        "Hi Ben, this is Olivia Diaz with Chase Card Services. I'm calling to confirm we "
        "received your report about your lost card. The card is cancelled and a new one is "
        "on its way. We will never ask for your PIN or a code."
    )
    answered = outbound.replace(
        "I'm calling to confirm we received", "Thanks for calling. I have taken"
    )
    assert _rule(entry, "chase", _lost_card(outbound)) == "outbound_opening"
    assert _rule(entry, "chase", _lost_card(answered)) is None
    # A call the company placed may say so.
    case = "voice-support-case-callback"
    assert not learner_placed(pretext(case))


def test_the_prompt_has_the_learners_call_answered() -> None:
    placed = plan(
        ScenarioType.VOICE,
        Verdict.LEGITIMATE,
        "chase",
        2,
        (),
        pretext_id="voice-learner-calls-card-number-lost-card",
    )
    prompt = build_generation_prompt(placed)
    assert f"{placed.identities.learner_name} placed this call and" in prompt
    assert "never with I'm calling or calling from" in prompt
    assert "The caller is" not in prompt


# 6c. The explanation speaks to the reader about what the message shows.


@pytest.mark.parametrize(
    ("explanation", "rule"),
    [
        # Live items (independent review).
        (
            "This is a genuine call from Chase. The learner initiated the contact using the "
            "number on the card.",
            "internal_reference",
        ),
        ("This is a genuine alert. Grace opened it from her bookmark.", "internal_reference"),
        ("You placed this call yourself, using the number on your card.", None),
        ("Marcus signs it as Chase's agent, and it asks for nothing.", None),  # in the message
    ],
)
def test_an_explanation_speaks_to_the_reader(explanation: str, rule: str | None) -> None:
    content = VoiceContent(
        caller_id="(312) 555-0142",
        claimed_identity="Chase",
        transcript="Hi, this is Marcus with Chase. Your card report is in the app.",
    )
    problem = explanation_problem(explanation, content)
    assert (problem[0] if problem else None) == rule


def test_the_learner_in_the_message_itself_is_not_a_stray_word() -> None:
    content = EmailContent(
        from_name="Duolingo",
        from_address="no-reply@duolingo.com",
        subject="Your class",
        body="Every learner in your class finished the lesson.",
    )
    assert explanation_problem("The learner list it names is yours.", content) is None
    unrelated = content.model_copy(update={"body": "Your class finished the lesson."})
    problem = explanation_problem("The learner list it names is yours.", unrelated)
    assert problem is not None


# 7. The library fixes.


def test_library_fixes() -> None:
    """The membership story named profiles and viewing history (a video membership's), so
    Twitch's notice told a story Twitch cannot be about; an in-game giveaway was planned
    for social networks; the device account notice offered a second story (storage full),
    which the model told alongside the first; a duplicate-charge refund listed
    too_good_to_be_true. The ids stay: sender, premise and ask are unchanged."""
    hold = pretext("email-membership-hold-signin")
    assert "profile" not in hold.story
    assert "history" not in hold.story
    giveaway = pretext("email-x-giveaway-login-code")
    assert giveaway.scenario_type is not None
    companies = template_companies(giveaway.verdict, giveaway.scenario_type)[
        "tpl-email-x-giveaway-login-code"
    ]
    assert companies == {"playstation", "roblox", "steam"}
    assert " or " not in pretext("email-device-id-locked").story
    assert _I.TOO_GOOD_TO_BE_TRUE not in pretext(_REFUND_ENTRY).red_flags


def test_a_stored_email_holds_to_the_rules_once() -> None:
    """The unit rules and the stored path agree on one case of each class."""
    content = EmailContent.model_validate(booking("Check-in: in 10 days"))
    problem = unfilled_content(content)
    assert problem is not None
    assert problem[0] == _rule(_BOOKING, "airbnb", booking("Check-in: in 10 days"))
