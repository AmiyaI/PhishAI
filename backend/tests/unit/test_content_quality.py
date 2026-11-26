"""Finished messages, by exact rules only (phishai.domain.content_quality and the sender fit
in phishai.domain.generation), in both directions, through the real paths: the unit rules,
generation (build_scenario, as the Bedrock adapter runs it on model output) and the stored
scenario (check_stored_scenario and standing.revalidated, what the owner's free
revalidation runs over every pool item).

Every string of the two outside reviews of PR #31 that belongs to these classes is here, in
the direction the review gave it (must refuse, or must pass), and so are the counter-examples
of the first independent review (labelled sentences that are not date fields). Strings of
those reviews about meaning (a secret asked back, an explanation that contradicts the
verdict, whether a quote shows urgency, the register read from a signature, a reference to
something absent) are not decided by an exact rule, so none of them is here.
"""

from collections.abc import Sequence
from random import Random
from typing import Any

import pytest

from phishai.domain.content_quality import flag_problem, unfilled_content
from phishai.domain.generation import (
    RELATIVE_DATES_RULE,
    GenerationRejectedError,
    build_generation_prompt,
    build_scenario,
    check_stored_scenario,
    make_plan,
)
from phishai.domain.lookalikes import combo_pool
from phishai.domain.models import (
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Verdict,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import (
    LEGITIMATE_LOCAL_PARTS,
    PRETEXTS,
    MailboxRole,
    automated_sender,
    fitting_roles,
    mailbox_fits,
    mailbox_roles,
)
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.standing import revalidated, template_companies
from tests.plans import PHISHING_EMAIL, generated, plan, pretext, with_flags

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


# 1. A date field holding only a relative offset; estimates and sentences pass.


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
        "Due date: in twenty-one days.",
        "Check-out:\n\nin a couple of weeks",
        "Expires: 24 hours from now",
    ],
)
def test_a_date_field_holding_a_relative_offset_is_refused(text: str) -> None:
    problem = unfilled_content(_notice(text))
    assert problem is not None
    assert problem[0] == "relative_field_value"


@pytest.mark.parametrize(
    "text",
    [
        # The outside reviews' strings that must pass.
        "Delivery estimate: within 3 days",
        "Your order ships in 3 days.",
        # The first independent review's: a labelled sentence is not a date field.
        "URGENT: within 24 hours your account will be suspended.",
        "Action required: today is the last day to verify.",
        "Important: in 24 hours your access ends.",
        "Reminder: tomorrow at 3 pm is your appointment.",
        "Heads up: this week we are updating our terms.",
        "Note: today we updated terms",
        "Delivery window: today between 2 and 4",
        # A named day is a finished value; a window or an estimate in a date field too.
        "Arriving: Tomorrow",
        "Date: Today",
        "Estimated delivery date: in 3 days",
        "Payment Deadline: within 2 business days",
        "Check-in: within 3 days",
        # A duration is not a point in time.
        "Duration: 3 days",
        "Check-in: in 10 days, from 3 pm, at the front desk of the hotel",
    ],
)
def test_an_estimate_a_window_or_a_sentence_is_finished(text: str) -> None:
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
    assert "never as the value of a labelled line" in RELATIVE_DATES_RULE


# 2. Template leftovers.


@pytest.mark.parametrize(
    "leftover",
    [
        "Hi {first_name},",
        "Hi {{ name }},",
        "Hi ${name},",
        "Hi [Customer Name],",
        "Hi [Insert name],",
        "Hi <name>,",
        "Ref: [ORDER_ID]",
        "Total: %AMOUNT%",
        "Lorem ipsum dolor sit amet.",
        "TODO: add the tracking link",
    ],
)
def test_a_template_leftover_is_refused(leftover: str) -> None:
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
    ],
)
def test_a_finished_text_is_not_a_leftover(text: str) -> None:
    assert unfilled_content(_notice(text)) is None


def test_a_leftover_in_a_stored_scenario_withdraws_it() -> None:
    body = "Hi [Customer Name],\n\nYour stay starts in 10 days. Reference: B4K-7829.\n\nAirbnb"
    assert _rule(_BOOKING, "airbnb", booking(body)) == "unfilled_placeholder"


# 3. Each red flag category once.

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


def test_a_category_listed_twice_is_refused_and_each_once_passes() -> None:
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=_REFUND_FLAGS, explanation=_PHISHING) is (
        None
    )
    twice = [*_REFUND_FLAGS, ("impersonation", "Verizon")]
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=twice, explanation=_PHISHING) == (
        "duplicate_flag"
    )
    other = [*_REFUND_FLAGS, ("urgency_or_threat", "within 48 hours")]
    assert _rule(_REFUND_ENTRY, "verizon", _REFUND, flags=other, explanation=_PHISHING) is None


def test_generation_sends_a_duplicate_category_back() -> None:
    output = with_flags(
        PHISHING_EMAIL,
        [
            *PHISHING_EMAIL["redFlags"],
            {"category": "urgency_or_threat", "evidence": "Call (312) 555-0142"},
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
    "sender_domain": "paypal-secure-login.test",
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


# 5. A genuine email's mailbox and display name fit what it is about.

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
        ("no-reply@apple.com", "Apple", None),
        ("support@apple.com", "Apple Support", None),  # the company's support appointments
        ("no-reply@apple.com", "Apple Store", None),
    ],
)
def test_a_genuine_email_comes_from_a_mailbox_that_fits_it(
    sender: str, name: str, rule: str | None
) -> None:
    assert _rule(_REPAIR_ENTRY, "apple", _repair(sender, name)) == rule


def test_the_company_name_is_not_read_for_a_role() -> None:
    """A company whose name carries a role word is still the company: its name is left out
    of the display name before the roles are read."""
    assert mailbox_roles("Support") == mailbox_roles("support-desk")
    assert not mailbox_roles("Apple")
    assert not mailbox_roles("no-reply")


def test_the_word_it_in_a_story_is_not_an_it_team() -> None:
    """Self-review finding: the support role fitted any story containing "it" ("the code
    the learner asked for, ... enter it"), so support@ passed for sign-in codes. Only "IT"
    in capitals names an IT team."""
    code = pretext("email-code-you-requested")
    assert " it " in f" {code.story} "
    assert MailboxRole.SUPPORT not in fitting_roles(code)
    assert not mailbox_fits("support", code)
    helpdesk = next(p for p in PRETEXTS if "IT" in p.sender_role.split())
    assert MailboxRole.SUPPORT in fitting_roles(helpdesk)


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
        "email-marketplace-overpaid-send-back",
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
