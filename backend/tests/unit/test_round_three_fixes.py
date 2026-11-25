"""Findings of the third review round on the pretext library: each test fails without its
fix (a premise stated beyond what its capability establishes, a statement quoted against a
call it does not describe, a document's password read as a sign-in)."""

import re
from dataclasses import replace
from typing import Any

import pytest

from phishai.domain.call_statements import CALL_STATEMENTS, statement_for
from phishai.domain.generation import (
    GenerationRejectedError,
    build_generation_prompt,
    build_scenario,
)
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.organization_facts import FACTS
from phishai.domain.organizations import (
    ORGANIZATIONS,
    ORGANIZATIONS_BY_ID,
    Capability,
    Purpose,
)
from phishai.domain.pretext_model import Family
from phishai.domain.pretexts import channel_organizations, never_calls_organizations, profile
from tests.plans import PRETEXTS_BY_ID, generated, plan

ID = "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10"

_GENUINE = [p for p in PRETEXTS_BY_ID.values() if p.live and p.verdict is Verdict.LEGITIMATE]


def _text(p) -> str:  # type: ignore[no-untyped-def]
    return f"{p.story} {' '.join(p.genuine_markers)}"


def _fitting(entry_id: str) -> list[str]:
    p = PRETEXTS_BY_ID[entry_id]
    return [o.id for o in ORGANIZATIONS if p.fits(o)]


def test_no_genuine_entry_states_a_billing_period_no_capability_establishes() -> None:
    """Netflix bills monthly only: a genuine story that says yearly or annual is false for
    it, and no capability says a company offers annual plans."""
    billing = re.compile(r"renew|plan|charge|billing|subscription|payment", re.I)
    for p in _GENUINE:
        if billing.search(_text(p)):
            assert not re.search(r"\b(yearly|annual|annually)\b", _text(p), re.I), p.id
    assert "yearly" not in PRETEXTS_BY_ID["voice-learner-calls-support-plan-renewal"].story


def test_a_password_premise_needs_a_company_that_signs_in_with_a_password() -> None:
    """Over every entry, not a list: a premise about the password (its sign-in form, the
    page after it, its recovery, a call about being locked out of it) is never about a
    company that signs in with a code alone, and every claim of the capability cites a page."""
    password = re.compile(
        r"password[- ]re(set|covery)|reset[a-z ]* password|(typed|after) (their|the) password"
        r"|and its password",
        re.I,
    )
    about_the_password = [
        p
        for p in _GENUINE
        if p.sign_in_page or Capability.PASSWORD_SIGNIN in p.requires or password.search(p.story)
    ]
    assert len(about_the_password) >= 9
    resets = {Capability.RESET_LINK_EMAIL, Capability.RESET_CODE_EMAIL, Capability.CHANGE_EMAIL}
    for p in about_the_password:
        assert p.requires & ({Capability.PASSWORD_SIGNIN} | resets), p.id
        assert "cashapp" not in _fitting(p.id), p.id  # signs in with a code
        assert "whatsapp" not in _fitting(p.id), p.id
    for org_id, facts in FACTS.items():
        if Capability.PASSWORD_SIGNIN in facts:
            assert facts[Capability.PASSWORD_SIGNIN].startswith("http"), org_id
        if facts.keys() & resets:  # a reset or change email implies a password
            assert Capability.PASSWORD_SIGNIN in facts, org_id


def test_the_sign_in_form_and_password_sign_in_go_together_in_every_entry() -> None:
    """The model's invariant (pretext_model._problems), checked over the whole library and
    on construction: the sign-in form is an account-security page that needs password
    sign-in. The other way round is the behaviour validation enforces: a genuine page that
    asks for the account password is the form (generation.asks_to_sign_in)."""
    for p in PRETEXTS_BY_ID.values():
        if p.sign_in_page:
            assert Capability.PASSWORD_SIGNIN in p.requires, p.id
            assert p.family is Family.ACCOUNT_SECURITY, p.id
    form = PRETEXTS_BY_ID["web-signin-from-bookmark"]
    with pytest.raises(ValueError, match="needs password sign-in"):
        replace(form, requires=frozenset())


def test_a_page_that_asks_for_the_password_must_be_the_form_whatever_its_family() -> None:
    """Codex's fifth review: the reverse rule keyed on the family label, so an honest
    recovery page filed under account security failed construction. A premise may carry
    any family; what is refused is a genuine page asking for the account password without
    being the sign-in form, on what the page shows."""
    recovery = PRETEXTS_BY_ID["web-account-recovery-requested"]
    relabelled = replace(recovery, family=Family.ACCOUNT_SECURITY)  # constructs
    assert not relabelled.sign_in_page
    bank = PRETEXTS_BY_ID["web-bank-signin-bookmark"]
    signin = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization="chase",
        pretext_id="web-bank-signin-bookmark",
    )
    page = {
        "content": {
            "url": "https://www.chase.com/signin",
            "pageTitle": "Sign in to Chase",
            "brandName": "Chase",
            "formFields": ["User ID", "Password"],
            "submitLabel": "Sign in",
            "notice": "Opened from your bookmark.",
        },
        "redFlags": [],
        "explanation": "You opened chase.com yourself, from your own bookmark.",
    }
    assert build_scenario(generated(page), signin, ID).answer is Verdict.LEGITIMATE
    for entry in (replace(bank, sign_in_page=False), relabelled):
        with pytest.raises(GenerationRejectedError):
            build_scenario(generated(page), replace(signin, pretext=entry), ID)
    with pytest.raises(ValueError, match="never needs the company's password sign-in"):
        replace(
            PRETEXTS_BY_ID["web-signin-copy-unusual-activity"],
            requires=frozenset({Capability.PASSWORD_SIGNIN}),
        )


@pytest.mark.parametrize(
    "org_id", ["chase", "bankofamerica", "wellsfargo", "americanexpress", "discover"]
)
def test_a_genuine_bank_sign_in_page_asks_for_its_password(org_id: str) -> None:
    """Codex's finding: the bank's own sign-in page, with User ID and Password, was refused
    as genuine_sign_in for every bank it fits."""
    assert org_id in _fitting("web-bank-signin-bookmark")
    bank = ORGANIZATIONS_BY_ID[org_id]
    signin = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization=org_id,
        pretext_id="web-bank-signin-bookmark",
    )
    page = {
        "content": {
            "url": f"https://www.{bank.primary_domain}/signin",
            "pageTitle": f"Sign in to {bank.name}",
            "brandName": bank.name,
            "formFields": ["User ID", "Password"],
            "submitLabel": "Sign in",
            "notice": "Opened from your bookmark.",
        },
        "redFlags": [],
        "explanation": f"You opened {bank.primary_domain} yourself, from your own bookmark.",
    }
    scenario = build_scenario(generated(page), signin, ID)
    assert scenario.answer is Verdict.LEGITIMATE


def test_no_sign_in_premise_prescribes_the_account_identifier() -> None:
    """Steam signs in with an account name, Twitch with a username, a bank with a user ID:
    no fact says which a company uses, so neither the premises nor the prompt name one."""
    identifiers = re.compile(r"\b(email and password|user ?name|user id|account name)\b", re.I)
    for p in _GENUINE:
        if p.sign_in_page or Capability.PASSWORD_SIGNIN in p.requires:
            assert not identifiers.search(_text(p)), p.id
    steam = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization="steam",
        pretext_id="web-signin-from-bookmark",
    )
    prompt = build_generation_prompt(steam)
    assert "such as Email or Password" not in prompt
    assert "the account identifier it asks for, under the name it uses" in prompt


def test_account_recovery_asks_for_what_the_companys_own_recovery_uses() -> None:
    """Bank of America's recovery asks for card or account digits and an SSN, UPS's for a
    username and email: the premise neither says "only the email" nor rules them out."""
    recovery = PRETEXTS_BY_ID["web-account-recovery-requested"]
    assert {"bankofamerica", "ups"} <= set(_fitting(recovery.id))
    assert not re.search(r"only the account email|no card", _text(recovery), re.I)
    locked_out = PRETEXTS_BY_ID["voice-learner-calls-official-number-locked-out"]
    assert "email already on the account" not in _text(locked_out)


def test_a_reset_email_is_a_link_or_a_code_as_the_company_sends_it() -> None:
    """Coinbase emails a six-digit code for the reset page it has open, so it gets the code
    email, never the link email; each capability cites its own page."""
    link = "email-password-reset-requested"
    code = "email-password-reset-code-requested"
    assert "coinbase" not in _fitting(link)
    assert "coinbase" in _fitting(code)
    assert not PRETEXTS_BY_ID[code].has_link
    assert PRETEXTS_BY_ID[link].has_link
    for org_id in _fitting(link):
        assert Capability.RESET_LINK_EMAIL in FACTS[org_id], org_id
    for org_id in _fitting(code):
        assert Capability.RESET_CODE_EMAIL in FACTS[org_id], org_id
    assert "web-password-reset-requested" in {
        p.id for p in _GENUINE if Capability.RESET_LINK_EMAIL in p.requires
    }


def test_a_phishing_page_or_email_never_needs_a_genuine_company_fact_for_a_password() -> None:
    """Gating a premise on password sign-in costs only genuine entries their companies."""
    for p in PRETEXTS_BY_ID.values():
        if p.verdict is Verdict.PHISHING:
            assert Capability.PASSWORD_SIGNIN not in p.requires, p.id


# A document's password

_ESIGN_PAGE: dict[str, Any] = {
    "content": {
        "url": "https://app.box.com/sign/document",
        "pageTitle": "Signature request",
        "brandName": "Box",
        "formFields": ["Document password"],
        "submitLabel": "Open document",
        "notice": "Enter the password the sender gave you to open the document.",
    },
    "redFlags": [],
    "explanation": "The page is on box.com and you were expecting this request.",
}


def _rejected_code(output, scenario_plan) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(GenerationRejectedError) as raised:
        build_scenario(output, scenario_plan, ID)
    return raised.value.code


@pytest.mark.parametrize("company", ["box", "dropbox"])
def test_a_senders_document_password_is_not_an_account_sign_in(company: str) -> None:
    esign = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization=company,
        pretext_id="web-esign-request-access-code",
    )
    assert esign.pretext.document_secret
    url = esign.organization.primary_domain
    page = {**_ESIGN_PAGE, "content": {**_ESIGN_PAGE["content"], "url": f"https://www.{url}/sign"}}
    page["content"]["brandName"] = esign.organization.name
    for label in ("Document password", "Access code", "Password"):
        output = generated(page, formFields=[label])
        assert build_scenario(output, esign, ID).answer is Verdict.LEGITIMATE, label
    # The purpose decides, not the label: a field that names the account is still a sign-in.
    for label in ("Account password", f"{esign.organization.name} password"):
        assert _rejected_code(generated(page, formFields=[label]), esign) == "genuine_sign_in"


def test_only_the_document_page_may_ask_for_a_document_password() -> None:
    membership = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization="netflix",
        pretext_id="web-membership-page-signed-in",
    )
    assert not membership.pretext.document_secret
    page = {
        **_ESIGN_PAGE,
        "content": {**_ESIGN_PAGE["content"], "url": "https://www.netflix.com/x"},
    }
    output = generated(page, formFields=["Document password"], brandName="Netflix")
    assert _rejected_code(output, membership) == "genuine_sign_in"
    assert PRETEXTS_BY_ID["web-esign-request-access-code"].document_secret
    text = _text(PRETEXTS_BY_ID["web-esign-request-access-code"])
    assert "asks for no password" not in text


# Statements and calls


def test_an_unsolicited_calls_statement_does_not_cover_a_call_about_the_learners_request() -> None:
    ticket = PRETEXTS_BY_ID["voice-support-ticket-close-code"]
    assert ticket.follows_request
    assert statement_for("microsoft", ticket) is None
    assert statement_for("apple", ticket) is None
    unsolicited = PRETEXTS_BY_ID["voice-read-back-code"]
    assert not unsolicited.follows_request
    assert statement_for("microsoft", unsolicited) is not None
    # A statement about every call is not scoped by the request.
    assert not CALL_STATEMENTS["amazon"].unsolicited_only
    assert CALL_STATEMENTS["microsoft"].unsolicited_only
    assert CALL_STATEMENTS["apple"].unsolicited_only


def test_a_company_that_says_it_never_calls_plays_no_genuine_call_it_starts() -> None:
    coinbase = ORGANIZATIONS_BY_ID["coinbase"]
    assert coinbase in never_calls_organizations(ScenarioType.VOICE)
    assert coinbase not in channel_organizations(ScenarioType.VOICE)
    assert profile(coinbase)[2]
    assert not profile(ORGANIZATIONS_BY_ID["chase"])[2]


def test_a_statement_quote_stands_alone() -> None:
    """Quoted alone in an explanation, no word may point at a sentence left out."""
    for org_id, statement in CALL_STATEMENTS.items():
        assert not re.search(r"\b(this|these|that)\b", statement.quote, re.I), org_id
    assert "verification code sent to your phone" in CALL_STATEMENTS["venmo"].quote


# Facts


def test_robinhoods_general_information_line_is_not_account_support() -> None:
    robinhood = ORGANIZATIONS_BY_ID["robinhood"]
    assert Capability.PHONE_SUPPORT not in robinhood.capabilities
    assert Capability.SUPPORT_CALLBACK in robinhood.capabilities
    for entry_id in (
        "voice-learner-calls-official-number-locked-out",
        "voice-learner-calls-noticed-account-change",
        "voice-learner-calls-crypto-withdrawal-pending",
    ):
        assert "robinhood" not in _fitting(entry_id), entry_id


def test_apple_and_ticketmaster_hold_only_what_their_cited_pages_say() -> None:
    apple = FACTS["apple"]
    assert Capability.EMAIL_VERIFICATION_CODES not in apple
    assert apple[Capability.PHONE_SUPPORT].endswith("/106932")
    assert Capability.TWO_STEP not in FACTS["ticketmaster"]
    assert "ticketmaster" not in _fitting("web-second-step-after-bookmark-signin")
    assert "apple" not in _fitting("email-address-verification-code")


def test_a_careers_site_on_another_host_plans_no_genuine_job_email() -> None:
    careers = PRETEXTS_BY_ID["email-job-application-received"]
    assert careers.purpose is Purpose.CAREERS
    elsewhere = {o.id for o in ORGANIZATIONS if o.service(Purpose.CAREERS) is not None}
    assert {"youtube", "twitch", "whatsapp"} <= elsewhere  # each must exist and qualify
    for org_id in sorted(elsewhere):
        assert not careers.fits(ORGANIZATIONS_BY_ID[org_id]), org_id
    youtube = ORGANIZATIONS_BY_ID["youtube"]
    assert youtube.service(Purpose.CAREERS).host == "www.google.com"  # type: ignore[union-attr]
    assert ORGANIZATIONS_BY_ID["paypal"].service(Purpose.CAREERS) is None
    assert careers.fits(ORGANIZATIONS_BY_ID["paypal"])
    # Companies alike in sector and capabilities but not in careers host have other windows.
    assert profile(ORGANIZATIONS_BY_ID["discover"]) != profile(ORGANIZATIONS_BY_ID["chase"])


def test_a_phishing_call_about_a_plan_renewal_needs_a_company_with_plans() -> None:
    for entry_id in ("voice-refund-needs-remote-access", "voice-renewal-robocall-press-one"):
        p = PRETEXTS_BY_ID[entry_id]
        assert Capability.SUBSCRIPTION in p.requires, entry_id
        assert all(
            Capability.SUBSCRIPTION in ORGANIZATIONS_BY_ID[o].capabilities
            for o in _fitting(entry_id)
        )
    assert "etsy" not in _fitting("voice-renewal-robocall-press-one")
