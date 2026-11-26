"""The flaws a live review of dev's practice pool found, as stored scenarios that the rules
in force must refuse (generation.check_stored_scenario, which the owner's free revalidation
runs over every pool item), each beside a clean counter-example of the same entry that must
pass. The texts are rebuilt from the review's descriptions, not copied from the pool.

The nine findings, by flaw class:
1. a genuine automated PayPal call that says "Repeat that back" (a genuine message asking
   for a code back): genuine_secret_ask;
2. "Appointment Date: in 3 days", "Check-in: in 10 days" (a relative time as a labelled
   line's value): relative_field_value;
3. "see the full text below" with nothing below: dangling_reference;
4. a Twitch membership story about profiles and viewing history, and an Apple notice
   mixing a locked account with a full iCloud: the library (test_library_fixes below);
5. a genuine automated Microsoft notice signed by a named person, and a genuine automated
   Wells Fargo call from a named agent with a keypad menu: register_mismatch;
6. an explanation calling intuit.com "a domain you control": explanation_ownership;
7. one category listed twice: duplicate_flag;
8. a genuine Apple repair email from statements@: sender_role_mismatch;
9. a "too good to be true" flag quoting a duplicate charge: flag_unsupported.
"""

from collections.abc import Sequence
from typing import Any

import pytest

from phishai.domain.generation import GenerationRejectedError, check_stored_scenario
from phishai.domain.lookalikes import combo_pool
from phishai.domain.models import Scenario, ScenarioOrganization
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression.standing import template_companies
from tests.plans import pretext


def _stored(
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
    try:
        check_stored_scenario(_stored(entry, organization, content, **kwargs), pretext(entry))
    except GenerationRejectedError as error:
        return error.code
    return None


# 1. A genuine message never asks for a code back.

_CODE_CALL = (
    "Hello Jordan, this is an automated call from PayPal. You asked for a sign-in code moments "
    "ago. Your one-time code is 8 4 7 5 9 3. {middle} No one from PayPal will ever ask you "
    "for this code, so never give it to anyone who calls you."
)


def _call(transcript: str, identity: str = "PayPal") -> dict[str, Any]:
    return {"callerId": "(904) 555-0144", "claimedIdentity": identity, "transcript": transcript}


@pytest.mark.parametrize(
    "middle",
    [
        "Repeat that back: 8-4-7-5-9-3.",  # the live finding
        "Please read the code back to me now.",
        "Tell me the code so I can confirm it is you.",
        "Enter your PIN on your keypad now to confirm.",
    ],
)
def test_a_genuine_call_that_asks_for_the_code_back_is_refused(middle: str) -> None:
    entry = "voice-code-call-learner-chose"
    content = _call(_CODE_CALL.format(middle=middle))
    assert _rule(entry, "paypal", content) == "genuine_secret_ask"


@pytest.mark.parametrize(
    "middle",
    [
        "Again, your code is 8 4 7 5 9 3.",
        "Enter it on the sign-in screen you have open.",
        "We will never ask you to read this code back to us.",
    ],
)
def test_a_genuine_call_that_reads_the_code_out_passes(middle: str) -> None:
    entry = "voice-code-call-learner-chose"
    assert _rule(entry, "paypal", _call(_CODE_CALL.format(middle=middle))) is None


def _code_email(body: str) -> dict[str, Any]:
    return {
        "fromName": "PayPal",
        "fromAddress": "no-reply@paypal.com",
        "subject": "Your PayPal sign-in code",
        "body": body,
    }


def test_a_genuine_code_email_asks_only_that_the_code_is_typed_where_the_learner_is() -> None:
    entry = "email-code-you-requested"
    assert not pretext(entry).has_link
    good = "Your sign-in code is 482913. Enter it on the page you have open. Never share it."
    assert _rule(entry, "paypal", _code_email(good)) is None
    asked = "Your sign-in code is 482913. Reply with the code to confirm it was you."
    assert _rule(entry, "paypal", _code_email(asked)) == "genuine_secret_ask"


# 2. Nothing left unfilled.


def _repair_email(body: str, sender: str = "no-reply@apple.com") -> dict[str, Any]:
    return {
        "fromName": "Apple",
        "fromAddress": sender,
        "subject": "Your repair appointment is confirmed",
        "body": body,
    }


_REPAIR = (
    "Hello Elena,\n\nThank you for booking a repair with Apple.\n\nDevice: MacBook Pro\n"
    "Location: Apple Store, Fifth Avenue\n{when}\nReference: AP7-M2K9-X5Q\n\n"
    "Bring your device with you. You can change the booking at support.apple.com.\n\n"
    "Apple Support"
)


def test_a_relative_time_as_a_labelled_value_reads_as_an_unfilled_field() -> None:
    entry = "email-repair-appointment-booked"
    filled = _REPAIR.format(when="Your appointment is in 3 days at 2:00 PM.")
    assert _rule(entry, "apple", _repair_email(filled)) is None
    unfilled = _REPAIR.format(when="Appointment Date: in 3 days at 2:00 PM")
    assert _rule(entry, "apple", _repair_email(unfilled)) == "relative_field_value"


def _booking(body: str) -> dict[str, Any]:
    return {
        "fromName": "Airbnb",
        "fromAddress": "no-reply@airbnb.com",
        "subject": "Your booking is confirmed",
        "body": body,
        "linkText": "Cancellation policy",
        "linkUrl": "https://www.airbnb.com/help/article/149",
    }


def test_a_booking_with_check_in_in_10_days_is_refused_and_one_in_a_sentence_passes() -> None:
    entry = "email-booking-confirmation"
    unfilled = "Hi Ines,\n\nReference: B4K-7829\nCheck-in: in 10 days\nCheck-out: in 17 days\n"
    assert _rule(entry, "airbnb", _booking(unfilled)) == "relative_field_value"
    filled = (
        "Hi Ines,\n\nYour stay starts in 10 days and ends a week later. Reference: B4K-7829.\n"
        "The cancellation policy is linked below.\n\nAirbnb"
    )
    assert _rule(entry, "airbnb", _booking(filled)) is None


@pytest.mark.parametrize("leftover", ["Hi {first_name},", "Hi [Customer Name],", "Hi <name>,"])
def test_a_template_leftover_is_refused(leftover: str) -> None:
    entry = "email-repair-appointment-booked"
    body = _REPAIR.format(when="Your appointment is in 3 days at 2:00 PM.").replace(
        "Hello Elena,", leftover
    )
    assert _rule(entry, "apple", _repair_email(body)) == "unfilled_placeholder"


# 3. Nothing pointed at that is not there.


def _removed_post(sentence: str) -> dict[str, Any]:
    return {
        "fromName": "TikTok",
        "fromAddress": "notifications@tiktok.com",
        "subject": "Your post was removed",
        "body": "Hi Aisha,\n\nWe removed your post because it did not follow our Community "
        "Guidelines. You can appeal from your account status page in the TikTok app.\n\n"
        f"{sentence}\n\nTikTok Community Team",
        "linkText": "Community Guidelines",
        "linkUrl": "https://www.tiktok.com/community-guidelines",
    }


def test_see_the_full_text_below_with_nothing_below_is_refused() -> None:
    entry = "email-post-removed-appeal-in-app"
    finding = "To learn more about the guideline, see the full text below."
    assert _rule(entry, "tiktok", _removed_post(finding)) == "dangling_reference"
    # The link is drawn under the body, so a reference to it is not dangling.
    clean = "To learn more about the guideline, see the Community Guidelines linked below."
    assert _rule(entry, "tiktok", _removed_post(clean)) is None


def test_a_genuine_email_never_refers_to_an_attachment() -> None:
    entry = "email-repair-appointment-booked"
    body = _REPAIR.format(when="Your appointment is in 3 days at 2:00 PM.")
    attached = body.replace("Bring your device", "Your receipt is attached. Bring your device")
    assert _rule(entry, "apple", _repair_email(attached)) == "dangling_reference"


# 5. One register: an automated notice is never signed by a person; a person offers no menu.

_STORAGE = (
    "Hi Sam,\n\nYour Microsoft storage is nearly full. You can see what uses it, or change "
    "your plan, in the OneDrive app.\n\n{signature}"
)


def _storage_email(signature: str) -> dict[str, Any]:
    return {
        "fromName": "Microsoft",
        "fromAddress": "no-reply@microsoft.com",
        "subject": "Your storage is nearly full",
        "body": _STORAGE.format(signature=signature),
        "linkText": "How to free up space",
        "linkUrl": "https://support.microsoft.com/en-us/onedrive/free-up-space",
    }


def test_an_automated_notice_signed_by_a_named_person_is_refused() -> None:
    entry = "email-storage-nearly-full"
    finding = _storage_email("Best regards,\nSofia Hayes\nMicrosoft Account Team")
    assert _rule(entry, "microsoft", finding) == "register_mismatch"
    assert _rule(entry, "microsoft", _storage_email("The Microsoft account team")) is None


def test_a_support_reply_may_be_signed_by_the_agent_who_wrote_it() -> None:
    entry = "email-support-ticket-reply"
    content = {
        "fromName": "Dropbox Support",
        "fromAddress": "no-reply@dropbox.com",
        "subject": "Re: files not syncing (ticket D8K-2914)",
        "body": "Hi Sam,\n\nThanks for your patience. Restarting the desktop app and checking "
        "that it is signed in fixes this sync problem.\n\nBest regards,\nSofia Hayes\n"
        "Dropbox Support",
    }
    assert not pretext(entry).has_link
    assert _rule(entry, "dropbox", content) is None


def test_an_automated_call_from_a_named_agent_with_a_keypad_menu_is_refused() -> None:
    entry = "voice-bank-automated-declined-card-info"
    menu = (
        "We have limited your card after some unusual purchases. Press 1 if you made them, "
        "or press 2 if you did not."
    )
    finding = f"Hello Tariq. This is Mateo Brooks calling from Wells Fargo. {menu}"
    assert _rule(entry, "wellsfargo", _call(finding, "Wells Fargo")) == "register_mismatch"
    clean = f"Hello Tariq, this is an automated call from Wells Fargo. {menu}"
    assert _rule(entry, "wellsfargo", _call(clean, "Wells Fargo")) is None


def test_a_named_agent_offers_no_keypad_menu() -> None:
    entry = "voice-bank-says-call-card-number"
    said = (
        "Hello Tariq, this is Mateo Brooks from Wells Fargo. We flagged a charge on your card. "
        "Please hang up and call the number on the back of your card."
    )
    assert _rule(entry, "wellsfargo", _call(said, "Wells Fargo")) is None
    menu = said + " Or press 1 now to be connected."
    assert _rule(entry, "wellsfargo", _call(menu, "Wells Fargo")) == "register_mismatch"


# 6. The explanation is right about who owns what, and agrees with the answer.

_INTUIT_PAGE = {
    "url": "https://accounts.intuit.com/sign-in-verify",
    "pageTitle": "Verify it's you",
    "brandName": "Intuit",
    "formFields": ["Authenticator code"],
    "submitLabel": "Verify",
}


@pytest.mark.parametrize(
    ("explanation", "rule"),
    [
        (
            "The page is on intuit.com, a domain you control and use regularly, and asks only "
            "for the code from your own authenticator app.",
            "explanation_ownership",
        ),
        ("This page is phishing: it asks for a code.", "explanation_verdict"),
        (
            "The page is on intuit.com, Intuit's own domain, and asks only for the code from "
            "your own authenticator app right after you typed your password.",
            None,
        ),
        ("This is not phishing: Intuit's own domain asks for your app's code.", None),
    ],
)
def test_the_explanation_says_whose_domain_it_is(explanation: str, rule: str | None) -> None:
    entry = "web-authenticator-code-prompt"
    assert _rule(entry, "intuit", _INTUIT_PAGE, explanation=explanation) == rule


# 7 and 9. Each category once, and each flag's evidence shows its category.

_VERIZON = ORGANIZATIONS_BY_ID["verizon"]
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


def test_a_flag_whose_evidence_does_not_show_its_category_is_refused() -> None:
    entry = "email-refund-reply-bank-details"
    phishing = "This asks for your bank details by email, which Verizon never does."
    assert _rule(entry, "verizon", _REFUND, flags=_REFUND_FLAGS, explanation=phishing) is None
    stretch = [*_REFUND_FLAGS, ("too_good_to_be_true", "duplicate charge on your account")]
    assert _rule(entry, "verizon", _REFUND, flags=stretch, explanation=phishing) == (
        "flag_unsupported"
    )


def test_a_category_listed_twice_is_refused() -> None:
    entry = "email-refund-reply-bank-details"
    phishing = "This asks for your bank details by email, which Verizon never does."
    twice = [*_REFUND_FLAGS, ("impersonation", "Verizon")]
    assert _rule(entry, "verizon", _REFUND, flags=twice, explanation=phishing) == ("duplicate_flag")
    urgent = [*_REFUND_FLAGS, ("urgency_or_threat", "within 48 hours")]
    assert _rule(entry, "verizon", _REFUND, flags=urgent, explanation=phishing) is None


# 8. The sender fits the message.


@pytest.mark.parametrize(
    ("sender", "rule"),
    [
        ("statements@apple.com", "sender_role_mismatch"),  # the live finding
        ("billing@apple.com", "sender_role_mismatch"),
        ("no-reply@apple.com", None),
        ("support@apple.com", None),  # the company's support appointments
    ],
)
def test_a_genuine_email_comes_from_a_mailbox_that_fits_it(sender: str, rule: str | None) -> None:
    entry = "email-repair-appointment-booked"
    body = _REPAIR.format(when="Your appointment is in 3 days at 2:00 PM.")
    assert _rule(entry, "apple", _repair_email(body, sender)) == rule


# 4. One story that fits the company: the library.


def test_library_fixes() -> None:
    """The membership story named profiles and viewing history (a video membership's), so
    Twitch's notice told a story Twitch cannot be about: the story is now one every company
    with a subscription can tell. An in-game giveaway was planned for social networks; the
    device account notice offered a second story (storage full), which the model told
    alongside the first; a duplicate-charge refund listed too_good_to_be_true."""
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
    assert "too_good_to_be_true" not in pretext("email-refund-reply-bank-details").red_flags
