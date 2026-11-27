"""The pretext library: researched patterns of real phishing and of the genuine messages
it imitates, for email, phone calls and sign in pages (and text messages, kept as data
for a later channel; no plan uses them yet).

Every entry names the public source of its pattern (`basis`). The patterns were distilled
from the project's research notes on email phishing, voice and text scams, and phishing
pages and URLs; the notes themselves stay outside the repository. Entries are premises for
training scenarios only: what a message is about and what it asks, never how to carry out
a fraud. The model writes the message from the premise and the plan
(phishai.domain.generation).

Where the research supports it a family has both phishing and genuine entries, including
genuine messages that look alarming (real security alerts, receipts, delivery notices,
fraud alert calls), because about a third of the scenarios a learner sees are genuine.
"""

from collections.abc import Iterable

from phishai.domain.models import IndicatorCategory, Verdict
from phishai.domain.organizations import ORGANIZATIONS, Capability, Sector
from phishai.domain.pretext_model import Ask, Channel, Family, Pretext

_A = Ask
_K = Capability
_C = Channel
_F = Family
_I = IndicatorCategory
_S = Sector


def _phish(  # noqa: PLR0917 (one call per entry, read as a row)
    id: str,  # noqa: A002 (the field's name)
    channel: Channel,
    family: Family,
    ask: Ask,
    sender_role: str,
    story: str,
    sectors: set[Sector],
    difficulty: tuple[int, int],
    red_flags: set[IndicatorCategory],
    *,
    link: bool,
    basis: str,
    sources: tuple[str, ...],
    needs: Iterable[Capability] = (),
    forbids: Iterable[Capability] = (),
    alias_of: str | None = None,
    retired: str | None = None,
    learner_calls: bool = False,
    sign_in_page: bool = False,
    document_secret: bool = False,
    follows_request: bool = False,
) -> Pretext:
    return Pretext(
        id,
        channel,
        Verdict.PHISHING,
        family,
        ask,
        sender_role,
        story,
        frozenset(sectors),
        difficulty,
        frozenset(red_flags),
        has_link=link,
        genuine_markers=(),
        basis=basis,
        sources=sources,
        requires=frozenset(needs),
        forbids=frozenset(forbids),
        alias_of=alias_of,
        retired=retired,
        learner_calls=learner_calls,
        sign_in_page=sign_in_page,
        document_secret=document_secret,
        follows_request=follows_request,
    )


def _legit(  # noqa: PLR0917 (one call per entry, read as a row)
    id: str,  # noqa: A002 (the field's name)
    channel: Channel,
    family: Family,
    ask: Ask,
    sender_role: str,
    story: str,
    sectors: set[Sector],
    difficulty: tuple[int, int],
    genuine_markers: tuple[str, ...],
    *,
    link: bool,
    basis: str,
    sources: tuple[str, ...],
    needs: Iterable[Capability] = (),
    forbids: Iterable[Capability] = (),
    alias_of: str | None = None,
    retired: str | None = None,
    learner_calls: bool = False,
    placed_by_learner: bool = False,
    sign_in_page: bool = False,
    document_secret: bool = False,
    follows_request: bool = False,
) -> Pretext:
    return Pretext(
        id,
        channel,
        Verdict.LEGITIMATE,
        family,
        ask,
        sender_role,
        story,
        frozenset(sectors),
        difficulty,
        frozenset(),
        has_link=link,
        genuine_markers=genuine_markers,
        basis=basis,
        sources=sources,
        requires=frozenset(needs),
        forbids=frozenset(forbids),
        alias_of=alias_of,
        retired=retired,
        learner_calls=learner_calls,
        placed_by_learner=placed_by_learner,
        sign_in_page=sign_in_page,
        document_secret=document_secret,
        follows_request=follows_request,
    )


PRETEXTS: tuple[Pretext, ...] = (
    # EMAIL, phishing
    _phish(
        "email-x-recovery-reply-code",
        _C.EMAIL,
        _F.ACCOUNT_RECOVERY,
        _A.SHARE_CODE,
        "the company's account recovery team",
        (
            "a notice that someone started recovery on the learner's account, asking them to "
            "reply with the code just texted to prove it is them and cancel it"
        ),
        set(_S),
        (3, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Apple Support (never asks for 2FA codes); Wells Fargo "
            "guidance (never share one-time codes)"
        ),
        sources=("E11", "E17"),
    ),
    _phish(
        "email-device-id-locked",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "a device maker's account team",
        # One story: the account is locked (Apple's page, E11: scammers "claim that someone
        # broke into your iPhone or iCloud account"). "Or storage is full" offered a second
        # problem, which the model told alongside the first; the sender, the premise and the
        # ask are unchanged, so the id stays, and the premise fingerprint withdraws the
        # items written from the earlier wording.
        (
            "a notice that the learner's device-maker account is locked and must be unlocked "
            "by signing in through a link"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Apple Support, recognising phishing; Check Point Q3 2026 (Apple 8% of brand phishing)"
        ),
        sources=("E11", "E3"),
        needs=(_K.DEVICE_MAKER,),
    ),
    _phish(
        "email-id-portal-hold",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's account services team",
        (
            "a message saying the learner's ID or portal account has a hold or cancellation "
            "warning that must be cleared by logging in through a link"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        {_I.CREDENTIAL_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Cornell IT Phish Bowl; UC Berkeley Phish Tank",
        sources=("E13", "E12"),
    ),
    _phish(
        "email-mailbox-verify-final",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's internal IT help desk",
        (
            "a final notice from the company's account team that the mailbox will be suspended "
            "unless the learner verifies the account through a link"
        ),
        {_S.ONLINE_ACCOUNT, _S.TELECOM},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="KnowBe4 Q4 2025 Phishing Trends; Cornell IT Phish Bowl",
        sources=("E13", "E4"),
        needs=(_K.MAILBOX,),
    ),
    _phish(
        "email-payment-unauthorized-account",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's security team",
        (
            "a message that an account was opened with the learner's email address and must"
            " be reviewed or cancelled by signing in"
        ),
        set(_S),
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="UC Berkeley Phish Tank; Check Point Q2 2026 brand phishing",
        sources=("E7", "E12"),
    ),
    _phish(
        "email-pw-expiry-notice",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's IT or account team",
        (
            "a notice that the learner's account password expires today and must be "
            "re-confirmed through an emailed button"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Microsoft Email Threat Landscape Q2 2026; Check Point Q3 2026 brand phishing",
        sources=("E3", "E14"),
    ),
    _phish(
        "email-bank-alert-call-back",
        _C.EMAIL,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_BACK,
        "the bank's fraud team",
        (
            "an alert that unusual activity was seen on the learner's account, giving a phone "
            "number to call right away to speak to the fraud team"
        ),
        {_S.BANK},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC imposter scams data 2025; Wells Fargo bank-imposter guidance",
        sources=("E26", "E17"),
    ),
    _phish(
        "email-bank-alert-signin-link",
        _C.EMAIL,
        _F.BANK_FRAUD_ALERT,
        _A.SIGN_IN,
        "the bank's security team",
        (
            "an alert about a blocked card payment asking the learner to sign in "
            "through a link to confirm it was theirs"
        ),
        {_S.BANK},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="APWG Phishing Activity Trends Q2 2026 (financial institutions 11.4%)",
        sources=("E24",),
    ),
    _phish(
        "email-wallet-incident-report",
        _C.EMAIL,
        _F.CRYPTO_OR_INVESTMENT,
        _A.SIGN_IN,
        "a crypto wallet's security team",
        (
            "an attached security report claiming unusual wallet logins, urging the learner to "
            "click a link to enable two-step protection"
        ),
        {_S.PAYMENT},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.UNEXPECTED_ATTACHMENT, _I.URGENCY_OR_THREAT},
        link=True,
        basis="SANS Internet Storm Center diary, 17 Feb 2026",
        sources=("E34",),
        needs=(_K.CRYPTO,),
    ),
    _phish(
        "email-support-ticket-form-signin",
        _C.EMAIL,
        _F.CUSTOMER_SUPPORT,
        _A.SIGN_IN,
        "a customer support notice sent via a form service",
        (
            "a message that a support ticket was updated, with a link to a page that asks "
            "the learner to sign in to read the reply"
        ),
        {_S.ONLINE_ACCOUNT, _S.RETAIL},
        (4, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Sublime 2026 Email Threat Research Report (32.8% from uncommon "
            "platforms); UC Berkeley UCPath alert"
        ),
        sources=("E33", "E39"),
    ),
    _phish(
        "email-x-support-remote-fix",
        _C.EMAIL,
        _F.CUSTOMER_SUPPORT,
        _A.REMOTE_ACCESS,
        "the company's customer support team",
        (
            "a support reply to a complaint saying an agent can fix the issue if the learner "
            "approves a remote session on their device"
        ),
        {_S.RETAIL, _S.TELECOM},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Amazon, how to avoid scams (never remote access); Wells Fargo guidance",
        sources=("E42", "E17"),
    ),
    _phish(
        "email-esign-update-installer",
        _C.EMAIL,
        _F.DOCUMENT_SHARE,
        _A.REMOTE_ACCESS,
        "an e-signature service notice",
        (
            "a document-signing message that says an update must be installed before the "
            "document can be viewed, linking to a download"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST},
        link=True,
        basis="Check Point Q3 2026 brand impersonation report; Docusign, how to spot fraud",
        sources=("E3", "E18"),
        needs=(_K.E_SIGNATURE,),
    ),
    _phish(
        "email-shared-agreement-aitm",
        _C.EMAIL,
        _F.DOCUMENT_SHARE,
        _A.SIGN_IN,
        "an apparent colleague via a file-sharing notice",
        (
            "a message saying a colleague shared an agreement that needs the learner's work sign-"
            "in before it opens, ending on a page that mimics the real sign-in"
        ),
        {_S.ONLINE_ACCOUNT},
        (4, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Barracuda 2026 Email Threats Report; Microsoft Q2 2026; Push Security",
        sources=("E38", "E14", "E32"),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "email-x-giveaway-login-code",
        _C.EMAIL,
        _F.GAMING_ITEM,
        _A.SHARE_CODE,
        "the company's rewards team",
        (
            "a giveaway message saying the learner won a rare in-game item and must reply with "
            "the login code just sent to their phone to claim it"
        ),
        # An in-game item is a game company's to give (the basis, E37, counts sites that
        # mimic gaming platforms among the most imitated): a social network giving one
        # away is a story no learner would believe of that company, so the entry fits
        # gaming companies only. Sectors are judged from the current facts, so the id stays
        # and items about a social network are withdrawn by their company.
        {_S.GAMING},
        (2, 3),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Kaspersky Securelist Spam and Phishing Report 2025 "
            "(giveaways used to capture login codes)"
        ),
        sources=("E37",),
    ),
    _phish(
        "email-calendar-autodebit-warning",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.CALL_BACK,
        "an unsolicited calendar invitation",
        (
            "a calendar invitation whose description warns of an automatic charge in a few "
            "hours and gives a number to call to stop it"
        ),
        {_S.ONLINE_ACCOUNT, _S.PAYMENT},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Barracuda callback phishing cases (Aug 2026); Sublime (calendar invites in "
            "over 20% of Q4 2025 callback phishing)"
        ),
        sources=("E45", "E33"),
    ),
    _phish(
        "email-fake-reply-chain-invoice",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.PAY,
        "an apparent supplier citing an executive's approval",
        (
            "an invoice from the company inside a forged reply chain that seems to show a "
            "colleague of the learner already approved it, asking the learner to pay by bank "
            "transfer"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE, _S.TELECOM},
        (5, 5),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.UNEXPECTED_ATTACHMENT},
        link=False,
        basis=(
            "Sublime 2026 Email Threat Research Report (thread hijack and fake threads "
            "28.1% of BEC); Fortra via APWG Q2 2026"
        ),
        sources=("E24", "E33"),
    ),
    _phish(
        "email-overdue-invoice-attachment",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.OPEN_ATTACHMENT,
        "the company's accounts team",
        (
            "a past-due invoice from the company for a service the learner has no record of, "
            "attached as a file to open for payment details"
        ),
        {_S.DELIVERY, _S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE, _S.TELECOM},
        (3, 3),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.UNEXPECTED_ATTACHMENT},
        link=False,
        basis="Barracuda 2026 Email Threats Report (payment/invoice 19% of kit themes)",
        sources=("E38",),
    ),
    _phish(
        "email-receipt-dispute-callback",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.CALL_BACK,
        "an automated payment receipt",
        (
            "a payment receipt for a few hundred dollars the learner never authorised, with a "
            "phone number to call to dispute it and no link"
        ),
        {_S.BANK, _S.PAYMENT, _S.RETAIL},
        (2, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Barracuda callback phishing cases (Aug 2026); Malwarebytes phantom-invoice research",
        sources=("E45", "E46"),
    ),
    _phish(
        "email-vendor-bank-details-change",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.MOVE_MONEY,
        "an apparent regular supplier",
        (
            "a note from the company's billing team saying its bank details changed and asking "
            "the learner to pay the outstanding invoice to the new account"
        ),
        {_S.ONLINE_ACCOUNT, _S.PAYROLL, _S.SECURITY_SOFTWARE, _S.TELECOM},
        (5, 5),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.UNEXPECTED_ATTACHMENT},
        link=False,
        basis=(
            "Abnormal 2026 Attack Landscape Report (vendor email "
            "compromise 61% of BEC); FBI IC3 2025"
        ),
        sources=("E29", "E2"),
    ),
    _phish(
        "email-job-offer-details",
        _C.EMAIL,
        _F.JOB_OFFER,
        _A.SHARE_PERSONAL_INFO,
        "the company's recruiting team",
        (
            "an unsolicited, flattering remote job offer from the company's recruiting team that "
            "asks the learner to send personal details such as an ID number to proceed"
        ),
        set(_S),
        (2, 3),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.TOO_GOOD_TO_BE_TRUE},
        link=False,
        basis="FBI IC3 2025 (employment 24,688 complaints, $363M); Cornell IT Phish Bowl",
        sources=("E13", "E2"),
    ),
    _phish(
        "email-x-pending-payment-release",
        _C.EMAIL,
        _F.MONEY_APP_TRANSFER,
        _A.MOVE_MONEY,
        "the company's payments team",
        (
            "a notice that a payment to the learner is on hold until they send a small "
            "verification transfer, and that they should keep it private until it clears"
        ),
        {_S.PAYMENT},
        (3, 4),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Wells Fargo bank-imposter guidance (never move money to protect "
            "it); FTC imposter scams data 2025"
        ),
        sources=("E26", "E17"),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _phish(
        "email-retail-payment-issue",
        _C.EMAIL,
        _F.ORDER_PROBLEM,
        _A.SIGN_IN,
        "the company's orders team",
        (
            "a message that an order is on hold because of a payment problem, with a "
            "button to sign in and fix the payment details"
        ),
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Amazon, how to avoid scams (28% of 2025 impersonation reports aimed at account access)"
        ),
        sources=("E42",),
        needs=(_K.ORDERS,),
    ),
    _phish(
        "email-postal-redelivery-fee",
        _C.EMAIL,
        _F.PARCEL_DELIVERY,
        _A.PAY,
        "a postal delivery notice",
        (
            "a notice that a delivery attempt failed and a small redelivery fee must be paid "
            "through a link or the parcel is returned"
        ),
        {_S.DELIVERY},
        (2, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="USPIS fake USPS emails; APWG Q2 2026 (logistics 9.6% of attacks)",
        sources=("E24", "E51"),
    ),
    _phish(
        "email-ai-service-billing-failed",
        _C.EMAIL,
        _F.PAYMENT_METHOD,
        _A.PAY,
        "an AI service's billing team",
        (
            "a message that payment failed and access to an AI service will be paused unless the "
            "learner updates card details through a button"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="KnowBe4 Vol 8 (AI-brand impersonation up 228%); Check Point Q2/Q3 2026",
        sources=("E7", "E3", "E28"),
        needs=(_K.AI_PLAN,),
    ),
    _phish(
        "email-payroll-deposit-review-signin",
        _C.EMAIL,
        _F.PAYROLL_OR_HR,
        _A.SIGN_IN,
        "the payroll provider's employee portal",
        (
            "a message about new salary details or a change to the learner's direct deposit "
            "that asks them to sign in to the payroll portal to review it before the next pay "
            "run, after which the attacker redirects the pay"
        ),
        {_S.PAYROLL},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "UC Berkeley UCPath payroll redirection waves; UC Berkeley fraudulent new salary "
            "details phish"
        ),
        sources=("E39", "E40"),
    ),
    _phish(
        "email-legal-threat-complaint",
        _C.EMAIL,
        _F.POLICY_VIOLATION,
        _A.OPEN_ATTACHMENT,
        "a purported insurer or legal office",
        (
            "a formal notice from the company's legal team threatening action over an alleged "
            "complaint, with the complaint attached for the learner to open"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL},
        (3, 3),
        {_I.IMPERSONATION, _I.UNEXPECTED_ATTACHMENT, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Kaspersky Securelist Spam and Phishing Report 2025",
        sources=("E37",),
    ),
    _phish(
        "email-social-policy-violation",
        _C.EMAIL,
        _F.POLICY_VIOLATION,
        _A.SIGN_IN,
        "a social platform's trust and safety team",
        (
            "a notice that the learner's social account broke a policy and will be restricted "
            "unless they sign in through a link to appeal"
        ),
        {_S.SOCIAL},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="KnowBe4 Q3/Q4 2025 Phishing Trends (social platforms among top landing-page brands)",
        sources=("E5", "E4"),
    ),
    _phish(
        "email-ai-event-invite-reward",
        _C.EMAIL,
        _F.PRIZE_OR_REWARD,
        _A.SIGN_IN,
        "an event organiser",
        (
            "an invitation to an exclusive AI briefing that offers months of a premium plan when "
            "the learner continues with their work account"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE},
        link=True,
        basis="Push Security analysis of AI-themed fake event campaign",
        sources=("E32",),
        needs=(_K.AI_PLAN, _K.WORK_ACCOUNTS),
    ),
    _phish(
        "email-x-overpayment-refund-back",
        _C.EMAIL,
        _F.REFUND_OR_OVERPAYMENT,
        _A.PAY,
        "the company's billing team",
        (
            "a message that the company refunded too much by mistake and asks the learner to "
            "return the difference in gift cards without telling their bank"
        ),
        {_S.PAYMENT, _S.RETAIL},
        (2, 3),
        {
            _I.IMPERSONATION,
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.SECRECY_REQUEST,
            _I.URGENCY_OR_THREAT,
        },
        link=False,
        basis=(
            "Fortra via APWG Q2 2026 (gift cards 54-55% of BEC cash-out); "
            "Wells Fargo guidance (refund lures)"
        ),
        sources=("E24", "E17"),
    ),
    _phish(
        "email-voicemail-play-signin",
        _C.EMAIL,
        _F.STATEMENT_OR_NOTICE,
        _A.SIGN_IN,
        "an automated voicemail notification",
        (
            "a missed-call or voicemail notice with a play button that asks the "
            "learner to sign in to hear the message"
        ),
        {_S.ONLINE_ACCOUNT, _S.TELECOM},
        (3, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Barracuda 2026 Email Threats Report (voicemail 15% of kit themes); KnowBe4 Vol 8",
        sources=("E38", "E28"),
        needs=(_K.PHONE_SERVICE,),
    ),
    _phish(
        "email-support-renewal-image",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.CALL_BACK,
        "a tech-support plan billing desk",
        (
            "an image-only invoice for an auto-renewed tech-support plan the learner never "
            "bought, with a number to call to cancel and get a refund"
        ),
        {_S.RETAIL, _S.SECURITY_SOFTWARE},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="IRONSCALES Geek Squad callback analysis; Barracuda callback phishing cases",
        sources=("E45", "E54"),
    ),
    _phish(
        "email-x-renewal-call-to-cancel",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.CALL_BACK,
        "the company's billing desk",
        (
            "an invoice for an auto-renewed annual streaming plan the learner never bought, with "
            "a phone number to call to cancel for a refund"
        ),
        {_S.STREAMING},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Malwarebytes phantom-invoice research (Jun 2026); Barracuda callback phishing cases",
        sources=("E45", "E46"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "email-tax-refund-protected-file",
        _C.EMAIL,
        _F.TAX_FILING,
        _A.OPEN_ATTACHMENT,
        "a tax-filing service reminder",
        (
            "a tax-filing reminder saying a refund file is attached and needs a temporary "
            "password supplied in the message to open"
        ),
        {_S.TAX},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.UNEXPECTED_ATTACHMENT, _I.URGENCY_OR_THREAT},
        link=False,
        basis="IRS Security Summit warning on impersonation emails",
        sources=("E50",),
    ),
    _phish(
        "email-mailbomb-fake-it-help",
        _C.EMAIL,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "the company's IT support",
        (
            "a message from the company's support team, after a flood of unwanted sign-up emails,"
            " offering to stop them if the learner approves a remote session"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
        (4, 5),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Sublime, 5 email security trends from 2025 (email bombs); Microsoft"
            " Q2 2026 (help-desk impersonation)"
        ),
        sources=("E14", "E43"),
    ),
    _phish(
        "email-verify-human-fix-command",
        _C.EMAIL,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "a document-sharing page",
        (
            "a document link that says the learner must verify they are human by following on-"
            "screen steps to run a command on their computer"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Microsoft Digital Defense Report 2025 (ClickFix 47% of initial "
            "access); Proofpoint Human Factor Vol 2"
        ),
        sources=("E9", "E27"),
    ),
    _phish(
        "email-travel-expense-review",
        _C.EMAIL,
        _F.TRAVEL_BOOKING,
        _A.SIGN_IN,
        "a travel and expense system notice",
        (
            "a routine-looking travel booking or expense report for review that the learner "
            "never requested, behind a work sign-in link"
        ),
        {_S.ONLINE_ACCOUNT, _S.TRAVEL_AND_DELIVERY_APPS},
        (3, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Cisco Talos phishing and MFA exploitation research (travel and logistics lures)",
        sources=("E35",),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "email-x-booking-cancel-payment",
        _C.EMAIL,
        _F.TRAVEL_BOOKING,
        _A.PAY,
        "the company's reservations team",
        (
            "a notice that the learner's booking will be cancelled in hours unless they re-"
            "enter their card details through a button"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (2, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Cisco Talos phishing research (travel and logistics lures); APWG Q2 2026",
        sources=("E24", "E35"),
        needs=(_K.BOOKINGS,),
    ),
    # Added to balance the kinds of story (families) between the answers.
    _phish(
        "email-x-recovery-sign-in-to-cancel",
        _C.EMAIL,
        _F.ACCOUNT_RECOVERY,
        _A.SIGN_IN,
        "the company's account recovery team",
        (
            "a notice that someone asked to recover the learner's account, with a link to "
            "sign in and cancel the request within the hour if it was not them"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL, _S.STREAMING, _S.GAMING},
        (2, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Check Point Q3 2026 brand phishing (account notices imitating the most used "
            "brands); Apple Support (phishing that copies its account notices)"
        ),
        sources=("E3", "E11"),
    ),
    _phish(
        "email-marketplace-overpaid-send-back",
        _C.EMAIL,
        _F.MARKETPLACE_TRADE,
        _A.MOVE_MONEY,
        "a buyer for the learner's listed item, forwarding a payment notice",
        (
            "a message to the learner, who listed an item for sale, with a payment notice "
            "saying the buyer paid more than the price and asking the learner to send the "
            "difference back before shipping"
        ),
        {_S.RETAIL, _S.PAYMENT},
        (3, 4),
        {_I.MONEY_TRANSFER_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC consumer alert, Selling stuff online (fake payment notifications and "
            "overpayment refund requests)"
        ),
        sources=("E55",),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _phish(
        "email-marketplace-payment-held-signin",
        _C.EMAIL,
        _F.MARKETPLACE_TRADE,
        _A.SIGN_IN,
        "the marketplace's payments team",
        (
            "a payment notice to a seller, sent by a buyer who insisted on paying through "
            "the app, saying the payment for their listing is waiting and they should sign "
            "in through a link and ship the item to receive it"
        ),
        {_S.RETAIL, _S.PAYMENT},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "FTC consumer alert, Selling stuff online (buyers who insist on a payment app "
            "send fake payment notifications so the seller ships first); FTC phishing "
            "guidance (links that ask for a sign-in)"
        ),
        sources=("E55", "V6"),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _phish(
        "email-code-reply-to-approve",
        _C.EMAIL,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the company's sign-in security team",
        (
            "a notice that a sign-in on a new device is waiting for approval, asking the "
            "learner to reply with the six-digit code just texted to them so it can be "
            "approved or blocked"
        ),
        set(_S),
        (3, 5),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Wells Fargo bank-imposter guidance (never share one-time codes, which only "
            "approve what someone else started); Apple Support, Recognize and avoid phishing"
        ),
        sources=("E17", "E11"),
    ),
    _phish(
        "email-code-confirm-on-page",
        _C.EMAIL,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the company's account security team",
        (
            "a message saying the learner must confirm it is them by entering the code just "
            "sent to their phone on a linked page, or the account will be limited today"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL, _S.PAYMENT, _S.BANK, _S.RETAIL},
        (3, 5),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Microsoft, Inside Tycoon2FA (pages that pass on the one-time code as it is "
            "typed); Cisco Talos on phishing and MFA exploitation"
        ),
        sources=("P9", "E35"),
    ),
    _phish(
        "email-parcel-address-details-reply",
        _C.EMAIL,
        _F.PARCEL_DELIVERY,
        _A.SHARE_PERSONAL_INFO,
        "the carrier's delivery team",
        (
            "a delivery notice that a parcel is held because the address is incomplete, "
            "asking the learner to reply with their full name, home address, phone number "
            "and date of birth to release it"
        ),
        {_S.DELIVERY},
        (2, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "US Postal Inspection Service, fake USPS emails (no email about delivery "
            "attempts, and none asking for money or personal information)"
        ),
        sources=("E51",),
    ),
    _phish(
        "email-refund-reply-bank-details",
        _C.EMAIL,
        _F.REFUND_OR_OVERPAYMENT,
        _A.SHARE_PERSONAL_INFO,
        "the company's refunds team",
        (
            "a notice that the company owes the learner a refund for a duplicate charge and asks "
            "them to reply with their bank account and routing numbers so it can be paid"
        ),
        {_S.RETAIL, _S.STREAMING, _S.TELECOM, _S.ONLINE_ACCOUNT},
        (2, 3),
        # A refund owed for a duplicate charge is ordinary, not too good to be true: the
        # sign is the ask (E42: impostors want "bank information", and Amazon asks for no
        # payment or bank transfer by email or phone), so the entry plans no
        # too_good_to_be_true flag for the model to stretch.
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION},
        link=False,
        basis=(
            "FTC phishing guidance (messages that ask for account or financial details); Amazon, "
            "how to avoid scams (impostors seek bank information; Amazon never asks for payment "
            "or a bank transfer by email or phone)"
        ),
        sources=("V6", "E42"),
    ),
    _phish(
        "email-account-closure-reply-id",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.SHARE_PERSONAL_INFO,
        "the company's verification team",
        (
            "a notice that the learner's account will be closed in 48 hours unless they reply "
            "with a photo of their ID and their date of birth to confirm who they are"
        ),
        {_S.PAYMENT, _S.BANK, _S.SOCIAL},
        (2, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC phishing guidance (threats to close an account unless personal details are "
            "sent); Kaspersky spam and phishing report 2025 (requests for ID photos and selfies)"
        ),
        sources=("V6", "E37"),
    ),
    _phish(
        "email-prize-reply-gift-card-fee",
        _C.EMAIL,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "the company's promotions team",
        (
            "a notice that the learner won a prize they never entered for, asking them to reply "
            "and pay a processing fee with gift cards before it is sent"
        ),
        {_S.RETAIL, _S.STREAMING, _S.GAMING, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE},
        link=False,
        basis=(
            "FTC on fake prize, sweepstakes and lottery scams (real prizes are free, and gift "
            "card payment is a sign of a scam)"
        ),
        sources=("V47",),
    ),
    _phish(
        "email-salary-adjustment-document",
        _C.EMAIL,
        _F.PAYROLL_OR_HR,
        _A.SIGN_IN,
        "the employer's payroll or HR team",
        (
            "a message about a salary adjustment, with a link to a document that asks the "
            "learner to sign in with their work account to see their new pay details"
        ),
        {_S.PAYROLL, _S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="UC Berkeley Information Security, the fraudulent new salary details phish",
        sources=("E40",),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "email-secure-message-signin",
        _C.EMAIL,
        _F.STATEMENT_OR_NOTICE,
        _A.SIGN_IN,
        "the company's secure messaging service",
        (
            "a notice that a secure message about the learner's account is waiting, with a "
            "link to sign in and read it"
        ),
        {_S.BANK, _S.PAYMENT, _S.PAYROLL, _S.ONLINE_ACCOUNT},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Barracuda 2026 email threats report; Microsoft email threat landscape Q2 2026 "
            "(document, voicemail and secure message lures that end at a sign in page)"
        ),
        sources=("E38", "E14"),
    ),
    _phish(
        "email-membership-hold-signin",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.SIGN_IN,
        "the company's membership team",
        # A story every streaming company with a subscription can tell (the basis, P2:
        # lookalike "payments" domains of a streaming brand used in phishing emails).
        # "Profiles and viewing history" are a video membership's, and the entry reached
        # Twitch and Spotify, which have neither. The sender, the premise (the membership
        # is on hold) and the ask are unchanged, so the id stays, and the premise
        # fingerprint withdraws the items written from the earlier wording.
        (
            "a notice that the learner's membership is on hold and will be cancelled unless "
            "they sign in through a link to restore it"
        ),
        {_S.STREAMING},
        (1, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Palo Alto Unit 42 on cybersquatting (streaming payment and suspended account "
            "lures on lookalike domains)"
        ),
        sources=("P2",),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "email-tax-return-rejected-signin",
        _C.EMAIL,
        _F.TAX_FILING,
        _A.SIGN_IN,
        "the tax software's filing team",
        (
            "a notice that the learner's tax return was rejected and must be corrected by "
            "signing in through a link before the deadline to avoid a penalty"
        ),
        {_S.TAX},
        (3, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "IRS Security Summit warning on an IRS impersonation email scam (e-filed return "
            "reminders and refund notices as lures to steal sign-ins); here the same lure "
            "names the learner's tax software instead of the IRS"
        ),
        sources=("E50",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _phish(
        "email-reward-points-expire-shipping",
        _C.EMAIL,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "the company's rewards team",
        (
            "a notice that the learner's reward points expire today and can be swapped for "
            "a gift if they pay a small shipping charge by card through a link"
        ),
        {_S.BANK},
        (1, 3),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.TOO_GOOD_TO_BE_TRUE, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Kaspersky spam and phishing report 2025 (surveys and gifts that need a "
            "delivery fee); FTC on prize scams (real prizes are free)"
        ),
        sources=("E37", "V47"),
        needs=(_K.REWARDS_POINTS,),
    ),
    # EMAIL, legitimate
    # Added so that no company's name says much about the answer: an invitation the learner
    # expected, for the work-account companies that had mostly phishing emails.
    _legit(
        "email-workspace-invitation-from-admin",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "an automated invitation from the company",
        (
            "a message that an administrator of the learner's own organization invited them "
            "to its workspace, which the learner had asked their administrator for, with one "
            "link to accept that opens a page on the company's own domain and asks for "
            "nothing in the message itself"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        (
            "the learner asked their administrator for access beforehand",
            "names the organization the learner works with",
            "its one link opens a page on the company's own domain",
            "asks for no password, code or payment in the message",
        ),
        link=True,
        basis=(
            "GitHub Docs (an invited person receives an email with an invitation link, and the "
            "invitation expires if it is not accepted); Okta Help (a new user can be sent an "
            "activation email by the administrator)"
        ),
        sources=("E63", "E64"),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _legit(
        "email-password-reset-requested",
        _C.EMAIL,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "an automated account recovery message",
        (
            "a password reset message that arrives right after the learner asked for "
            "one, and says to ignore it otherwise"
        ),
        {
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (2, 3),
        (
            "matches something the learner just did",
            "tells the learner to ignore it if they did not ask",
            "asks for no password in the message",
            "its one link opens the reset page on the company's own domain",
        ),
        link=True,
        basis="Google Gmail phishing guidance; Apple Support",
        sources=("E11", "E41"),
        needs=(_K.RESET_LINK_EMAIL,),
    ),
    # The same request where the company emails a code for the reset page instead of a link
    # (Coinbase's six-digit code, Microsoft's verification code): RESET_CODE_EMAIL.
    _legit(
        "email-password-reset-code-requested",
        _C.EMAIL,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "an automated account recovery message",
        (
            "a password reset code that arrives right after the learner asked to reset their "
            "password, to type on the reset page they still have open, saying never to share "
            "it and to ignore the email if they did not ask"
        ),
        {
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (2, 3),
        (
            "matches a reset the learner just started",
            "the code goes on the reset page the learner already has open",
            "warns never to share the code",
            "tells the learner to ignore it if they did not ask",
        ),
        link=False,
        basis="Wells Fargo bank-imposter guidance (never share one-time codes); Apple Support",
        sources=("E11", "E17"),
        needs=(_K.RESET_CODE_EMAIL,),
    ),
    _legit(
        "email-x-recovery-request-confirmed",
        _C.EMAIL,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "an automated account recovery message",
        (
            "a confirmation that the learner's own recovery request was received, saying to "
            "review security settings in the app if it was not them"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL},
        (3, 5),
        (
            "matches a request the learner just made",
            "asks for no code in reply",
            "points to the app the learner already uses",
        ),
        link=False,
        basis="Google Gmail phishing guidance; Apple Support",
        sources=("E11", "E41"),
        needs=(_K.ACCOUNT_RECOVERY,),
    ),
    _legit(
        "email-new-signin-alert",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "an automated account security notice",
        (
            "a notice that the learner's account was just signed in to from a new device, "
            "suggesting they review activity in the app if it was not them"
        ),
        {
            _S.BANK,
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (3, 4),
        (
            "matches a sign-in the learner just made",
            "asks for nothing",
            "points to the app or site the learner already uses",
        ),
        link=False,
        basis=(
            "Google Gmail phishing guidance; Apple Support (check account's own notification page)"
        ),
        sources=("E11", "E41"),
        needs=(_K.NEW_SIGNIN_EMAIL,),
    ),
    _legit(
        "email-bank-fraud-alert-real",
        _C.EMAIL,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_OFFICIAL_NUMBER,
        "the bank's fraud monitoring system",
        (
            "an alert that a card payment was declined as unusual, asking the learner to check "
            "recent transactions in the bank's app or call the number on the back of their card"
        ),
        {_S.BANK},
        (4, 5),
        (
            "sends the learner to the app or the number on the card",
            "asks for no code, password or transfer",
            "matches the learner's own account activity",
        ),
        link=False,
        basis="Wells Fargo bank-imposter guidance; FTC imposter scams data 2025",
        sources=("E26", "E17"),
    ),
    _legit(
        "email-support-ticket-reply",
        _C.EMAIL,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "a company's customer support team",
        (
            "a reply from support to a ticket the learner opened yesterday, answering"
            " the question and asking for nothing"
        ),
        {_S.ONLINE_ACCOUNT, _S.RETAIL, _S.TELECOM},
        (2, 3),
        (
            "answers a ticket the learner opened",
            "asks for no password, code or payment",
            "needs no sign-in to read the answer",
        ),
        link=False,
        basis="Amazon, how to avoid scams; Google Gmail phishing guidance",
        sources=("E42", "E41"),
        needs=(_K.SUPPORT_TICKETS,),
    ),
    _legit(
        "email-colleague-shared-file",
        _C.EMAIL,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "a file-sharing service on behalf of a colleague",
        (
            "a notification that a known colleague shared a file the learner"
            " was told to expect in a meeting"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        (
            "from a colleague the learner expects to hear from",
            "matches something discussed earlier",
            "the learner can open the file by signing in on the service themselves",
            "its one link opens the file on the company's own domain",
        ),
        link=True,
        basis="Docusign, how to spot fraud; ThreatDown Docusign phishing (safe path)",
        sources=("E18", "E19"),
        needs=(_K.FILE_SHARING,),
    ),
    _legit(
        "email-signing-request-known",
        _C.EMAIL,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "an e-signature service on behalf of a known sender",
        (
            "a signing request for a document the learner was told by the sender to expect, with "
            "a code to enter on the service's own website"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        (
            "expected from a known sender",
            "no attachment, signing happens on the service's site",
            "the learner can type the address and use the code instead",
            "its one link opens the document on the company's own domain",
        ),
        link=True,
        basis="Docusign, how to spot fraud (never attachments or pop-ups); ThreatDown",
        sources=("E18", "E19"),
        retired=(
            "it described finding a document by typing the service's address and a code, "
            "which neither e-signature service here documents; replaced by "
            "email-signing-request-expected"
        ),
    ),
    _legit(
        "email-signing-request-expected",
        _C.EMAIL,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "an e-signature service on behalf of a known sender",
        (
            "a signature request from the e-signature service for a document the sender told "
            "the learner to expect, whose one button opens the document to review and sign on "
            "the service's own site"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        (
            "expected from a known sender, for the document they named",
            "no attachment: the document opens on the service's own site",
            "asks for no password in the email",
            "its one link opens the document on the company's own domain",
        ),
        link=True,
        basis=(
            "Dropbox Sign help on signing a document (the request arrives by email and its "
            "button opens the document); Docusign, how to spot fraud"
        ),
        sources=("E59", "E18"),
        needs=(_K.E_SIGNATURE, _K.E_SIGNATURE_ACCESS_CODE),
    ),
    _legit(
        "email-x-item-purchase-receipt",
        _C.EMAIL,
        _F.GAMING_ITEM,
        _A.NOTHING,
        "an automated purchase receipt",
        (
            "a receipt for an in-game item the learner bought minutes ago, saying it is already"
            " in their inventory and asking for nothing"
        ),
        {_S.GAMING},
        (1, 2),
        ("matches something the learner just did", "asks for nothing", "no code or login request"),
        link=False,
        basis="Apple Support; Amazon, how to avoid scams",
        sources=("E42", "E11"),
    ),
    _legit(
        "email-purchase-receipt",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.NOTHING,
        "an automated store receipt",
        "a receipt for a purchase the learner just made, listing the items and asking for nothing",
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        (
            "matches something the learner just did",
            "asks for nothing",
            "no phone number to call to dispute it",
        ),
        link=False,
        basis="Amazon, how to avoid scams; Barracuda callback phishing cases (contrast)",
        sources=("E42", "E45"),
        needs=(_K.ORDERS,),
    ),
    _legit(
        "email-shipping-label-receipt",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.NOTHING,
        "the carrier's shipping receipts",
        (
            "a receipt for a shipping label the learner bought online minutes ago, with the "
            "amount paid and one link to the parcel's tracking page"
        ),
        {_S.DELIVERY},
        (1, 2),
        (
            "matches a label the learner just bought",
            "asks for no payment, card or personal details",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Gmail phishing guidance (a genuine message's links stay on the company's own domain)"
        ),
        sources=("E41",),
        needs=(_K.SHIPS_PARCELS,),
    ),
    _legit(
        "email-checkout-payment-receipt",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.NOTHING,
        "the payment service's receipts",
        (
            "a receipt for a payment the learner just made to an online shop with the payment app "
            "at checkout, naming the shop and the amount"
        ),
        {_S.PAYMENT},
        (1, 2),
        (
            "matches a payment the learner just made",
            "asks for nothing and gives no number to call",
        ),
        link=False,
        basis=(
            "Amazon, how to avoid scams (real receipts match an order and ask for nothing); "
            "Barracuda callback phishing cases (contrast: receipts the learner never made, with a "
            "number to call)"
        ),
        sources=("E42", "E45"),
        needs=(_K.MERCHANT_PAYMENTS,),
    ),
    _legit(
        "email-item-sold-notice",
        _C.EMAIL,
        _F.MARKETPLACE_TRADE,
        _A.USE_OFFICIAL_APP,
        "a marketplace's seller notifications",
        (
            "a notice that an item the learner listed was sold, telling them to ship it and "
            "check payment status in their seller account, with one link to the seller help page "
            "about shipping"
        ),
        {_S.RETAIL},
        (2, 3),
        (
            "matches an item the learner listed",
            "tells the learner to check their own account",
            "asks for no payment or code by email",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Amazon, how to avoid scams (checks happen in the app or site)",
        sources=("E42",),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _legit(
        "email-x-buyer-message-waiting",
        _C.EMAIL,
        _F.MARKETPLACE_TRADE,
        _A.USE_OFFICIAL_APP,
        "a marketplace's automated notices",
        (
            "a notice that a buyer sent a question about the learner's listing, "
            "telling them to reply inside the app"
        ),
        {_S.RETAIL},
        (2, 3),
        (
            "matches a listing the learner posted",
            "keeps the conversation inside the app",
            "asks for no payment or code",
        ),
        link=False,
        basis="Amazon, how to avoid scams (checks happen in the app or site)",
        sources=("E42",),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _legit(
        "email-x-payment-received-notice",
        _C.EMAIL,
        _F.MONEY_APP_TRANSFER,
        _A.USE_OFFICIAL_APP,
        "an automated payment notice",
        (
            "a notice that a friend's payment arrived, telling the "
            "learner to see the balance in the app"
        ),
        {_S.PAYMENT},
        (2, 3),
        (
            "points to the app the learner already uses",
            "asks the learner to send nothing",
            "no urgency",
        ),
        link=False,
        basis="Google Gmail phishing guidance; Wells Fargo guidance",
        sources=("E41", "E17"),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _legit(
        "email-address-verification-code",
        _C.EMAIL,
        _F.ONE_TIME_CODE,
        _A.NOTHING,
        "an automated account verification message",
        (
            "a code to confirm the email address the learner just gave while creating an "
            "account or adding the address, to type on the page they have open, with a line "
            "saying never to share it"
        ),
        set(_S),
        (1, 2),
        (
            "follows an account the learner just created or an address they just added",
            "warns never to share the code",
            "asks for nothing else",
        ),
        link=False,
        basis=(
            "Wells Fargo bank-imposter guidance (never share one-time codes); Apple Support, "
            "Recognize and avoid phishing"
        ),
        sources=("E11", "E17"),
        needs=(_K.EMAIL_VERIFICATION_CODES,),
    ),
    _legit(
        "email-code-you-requested",
        _C.EMAIL,
        _F.ONE_TIME_CODE,
        _A.NOTHING,
        "an automated sign-in code message",
        (
            "a one-time sign-in code that arrives seconds after the learner tried to sign in, "
            "with a line saying never to share it with anyone"
        ),
        {
            _S.BANK,
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (2, 4),
        (
            "matches a sign-in the learner just started",
            "warns never to share the code",
            "asks for nothing",
        ),
        link=False,
        basis="Wells Fargo bank-imposter guidance (never share one-time codes); Apple Support",
        sources=("E11", "E17"),
        needs=(_K.EMAIL_SIGNIN_CODES,),
    ),
    _legit(
        "email-order-delay-notice",
        _C.EMAIL,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "a retailer's orders team",
        (
            "a note that an order will arrive later than first promised, with "
            "an apology and no action required, with one link to the order's tracking page"
        ),
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        (
            "matches an order the learner placed",
            "asks for nothing",
            "no fee, code or sign-in request",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Amazon, how to avoid scams",
        sources=("E42",),
        needs=(_K.ORDERS,),
    ),
    _legit(
        "email-delivery-exception-notice",
        _C.EMAIL,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "an automated shipping notice",
        (
            "a notice that a package the learner is expecting was delayed and will arrive a "
            "day late, with nothing to pay or confirm, with one link to the tracking page for the "
            "package"
        ),
        {_S.DELIVERY, _S.RETAIL},
        (2, 3),
        (
            "matches a package the learner is expecting",
            "asks for nothing",
            "no fee, no personal details",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="USPIS fake USPS emails (contrast); Kaspersky Securelist 2025",
        sources=("E37", "E51"),
    ),
    _legit(
        "email-delivered-notice-photo",
        _C.EMAIL,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "an automated delivery notice",
        (
            "a notice that a parcel the learner was expecting was delivered, with one link to its "
            "tracking page, which shows the delivery photo"
        ),
        {_S.DELIVERY, _S.RETAIL},
        (1, 2),
        (
            "matches a parcel the learner is expecting",
            "asks for no fee or personal details",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Gmail phishing guidance (a genuine message's links stay on the company's own domain)"
        ),
        sources=("E41",),
        needs=(_K.DELIVERY_PHOTO,),
    ),
    _legit(
        "email-shipping-confirmation",
        _C.EMAIL,
        _F.PARCEL_DELIVERY,
        _A.USE_OFFICIAL_APP,
        "an automated shipping notice",
        (
            "a shipping confirmation for an order the learner placed, saying tracking is "
            "available in the store's app or website"
        ),
        {_S.DELIVERY, _S.RETAIL},
        (1, 2),
        (
            "matches an order the learner placed",
            "asks for no fee or details",
            "points to the app the learner already uses rather than a link",
        ),
        link=False,
        basis="Amazon, how to avoid scams; USPIS fake USPS emails (contrast)",
        sources=("E42", "E51"),
        needs=(_K.ORDERS,),
    ),
    _legit(
        "email-card-expiring-notice",
        _C.EMAIL,
        _F.PAYMENT_METHOD,
        _A.USE_OFFICIAL_APP,
        "an automated billing notice",
        (
            "a reminder that the card on file expires next month, telling the learner "
            "to update it in their account settings"
        ),
        {_S.ONLINE_ACCOUNT, _S.RETAIL, _S.STREAMING},
        (2, 3),
        (
            "points to the account the learner already uses",
            "asks for no card number in the message",
            "matches a subscription the learner holds",
        ),
        link=False,
        basis="Google Gmail phishing guidance; Amazon, how to avoid scams",
        sources=("E42", "E41"),
        needs=(_K.SAVED_CARD,),
    ),
    _legit(
        "email-open-enrollment-notice",
        _C.EMAIL,
        _F.PAYROLL_OR_HR,
        _A.USE_OFFICIAL_APP,
        "the company's HR department",
        (
            "an announcement from the payroll provider that benefits enrollment opens next "
            "week in the portal the learner already uses, with one link to the benefits guide"
        ),
        {_S.PAYROLL},
        (2, 3),
        (
            "points to the intranet the learner already uses",
            "asks for no sign-in or details by email",
            "matches the yearly HR calendar",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "KnowBe4 Q4 2025 (HR themes are heavily imitated, so this is the genuine counterpart)"
        ),
        sources=("E4",),
    ),
    _legit(
        "email-x-refund-processed",
        _C.EMAIL,
        _F.REFUND_OR_OVERPAYMENT,
        _A.NOTHING,
        "an automated returns notice",
        (
            "a note that a return the learner started was received and the refund will reach "
            "their original payment method in a few days"
        ),
        {_S.RETAIL},
        (1, 2),
        (
            "matches a return the learner started",
            "asks for nothing",
            "refund goes back to the original method",
        ),
        link=False,
        basis="Amazon, how to avoid scams",
        sources=("E42",),
    ),
    _legit(
        "email-maintenance-notice",
        _C.EMAIL,
        _F.STATEMENT_OR_NOTICE,
        _A.NOTHING,
        "the company's IT team",
        (
            "a notice that the service will be briefly unavailable for maintenance on the "
            "weekend, with no action needed and one link to the status page on the company's "
            "site"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 3),
        (
            "asks for nothing",
            "no sign-in or password request",
            "points to the service's published status page",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Berkeley IT guidance (credentials only on the official page)",
        sources=("E12",),
        needs=(_K.STATUS_PAGE, _K.WORK_ACCOUNTS),
    ),
    _legit(
        "email-product-update-notice",
        _C.EMAIL,
        _F.STATEMENT_OR_NOTICE,
        _A.NOTHING,
        "the company's product news",
        (
            "a short note about a new feature in the app the learner uses, with one link to a "
            "help article about it and nothing to do"
        ),
        set(_S),
        (1, 2),
        (
            "asks for nothing",
            "has no sign in button",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Gmail phishing guidance (a genuine message's links stay on the company's own domain)"
        ),
        sources=("E41",),
    ),
    _legit(
        "email-statement-ready",
        _C.EMAIL,
        _F.STATEMENT_OR_NOTICE,
        _A.USE_OFFICIAL_APP,
        "an automated statement notice",
        (
            "a notice that the monthly statement is ready, telling the learner to sign in "
            "through the app or the address they normally use"
        ),
        {_S.BANK, _S.PAYMENT, _S.TELECOM},
        (1, 2),
        (
            "matches the learner's normal monthly cycle",
            "includes no link to sign in",
            "asks for nothing",
        ),
        link=False,
        basis="Wells Fargo bank-imposter guidance",
        sources=("E17",),
        needs=(_K.STATEMENTS,),
    ),
    _legit(
        "email-price-change-notice",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.NOTHING,
        "an automated subscription notice",
        (
            "a notice that a subscription price changes next billing cycle, with the date and "
            "how to manage the plan in account settings, with one link to a help article about "
            "the plans and prices"
        ),
        {_S.ONLINE_ACCOUNT, _S.STREAMING, _S.TRAVEL_AND_DELIVERY_APPS},
        (2, 3),
        (
            "asks for nothing",
            "no urgency or threat",
            "points to the account settings the learner already uses",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Google Gmail phishing guidance; Amazon, how to avoid scams",
        sources=("E42", "E41"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _legit(
        "email-security-plan-renewal-receipt",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.NOTHING,
        "an automated renewal receipt",
        (
            "a receipt for the renewal of a security-software plan the learner already holds, "
            "with no phone number to call and nothing to do"
        ),
        {_S.SECURITY_SOFTWARE},
        (2, 3),
        (
            "matches a plan the learner already holds",
            "asks for nothing",
            "no urgency or number to call to cancel",
        ),
        link=False,
        basis=(
            "IRONSCALES Geek Squad callback analysis (contrast); Barracuda callback phishing cases"
        ),
        sources=("E45", "E54"),
    ),
    _legit(
        "email-x-trial-ending-reminder",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "an automated subscription notice",
        (
            "a reminder that a free trial the learner started ends soon, with how to manage it"
            " in account settings"
        ),
        {_S.STREAMING},
        (2, 3),
        (
            "matches a trial the learner started",
            "points to account settings they already use",
            "no number to call",
        ),
        link=False,
        basis="Barracuda callback phishing cases (contrast)",
        sources=("E45",),
        needs=(_K.FREE_TRIAL,),
    ),
    _legit(
        "email-tax-filing-accepted",
        _C.EMAIL,
        _F.TAX_FILING,
        _A.USE_OFFICIAL_APP,
        "a tax software provider's automated notice",
        (
            "a notice from the learner's tax software that their return was submitted, telling "
            "them to see the status inside the software"
        ),
        {_S.TAX},
        (2, 3),
        (
            "matches a filing the learner just made",
            "points to the software the learner already uses",
            "asks for no password or file opening",
        ),
        link=False,
        basis="IRS Security Summit warning (agency never starts contact by email)",
        sources=("E50",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _legit(
        "email-booking-confirmation",
        _C.EMAIL,
        _F.TRAVEL_BOOKING,
        _A.NOTHING,
        "an automated booking confirmation",
        (
            "a booking confirmation with the date and a reference for a booking the "
            "learner just made, asking for nothing, with one link to the company's cancellation "
            "policy"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        (
            "matches something the learner just did",
            "asks for nothing",
            "no payment or login request",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Google Gmail phishing guidance (verify on the account page)",
        sources=("E41",),
        needs=(_K.BOOKINGS,),
    ),
    _legit(
        "email-x-trip-reminder",
        _C.EMAIL,
        _F.TRAVEL_BOOKING,
        _A.NOTHING,
        "an automated travel reminder",
        "a reminder with the details of a booking the learner made, a day before it starts, "
        "asking for nothing",
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        ("matches a booking the learner made", "asks for nothing", "no payment request"),
        link=False,
        basis="Google Gmail phishing guidance",
        sources=("E41",),
        needs=(_K.BOOKINGS,),
    ),
    # Added to balance the kinds of story (families) between the answers.
    _legit(
        "email-password-changed-confirmation",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "an automated account security notice",
        (
            "a confirmation that the learner's password was changed a minute ago, saying to "
            "secure the account from the app or the site they already use if it was not them, "
            "with one link to a help article about securing the account"
        ),
        set(_S),
        (3, 4),
        (
            "follows a change the learner just made",
            "asks for no password, code or reply",
            "points to the account's own security page, opened on the learner's own",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Google Gmail phishing guidance (check a security email on the account's own "
            "page); Apple Support (contact through official channels)"
        ),
        sources=("E41", "E11"),
        needs=(_K.CHANGE_EMAIL,),
    ),
    _legit(
        "email-passkey-added-notice",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "an automated account security notice",
        (
            "a notice that a passkey was added to the learner's account from their phone, "
            "which they set up moments ago, with one link to a help article about passkeys"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL, _S.PAYMENT, _S.RETAIL, _S.GAMING},
        (2, 3),
        (
            "matches something the learner just did",
            "asks for nothing and has no sign in button",
            "says to review sign-in methods in the account settings if it was not them",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "FIDO Alliance on passkeys; Google Gmail phishing guidance (check security "
            "notices on the account's own page)"
        ),
        sources=("P45", "E41"),
        needs=(_K.PASSKEYS,),
    ),
    _legit(
        "email-blocked-signin-attempt",
        _C.EMAIL,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "an automated account security notice",
        (
            "a notice that the company blocked a sign-in attempt on the learner's account "
            "from an unfamiliar place, suggesting they review recent activity in the app, with "
            "one link to a help article about account security"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL, _S.STREAMING, _S.GAMING},
        (4, 5),
        (
            "says the attempt was already blocked and nothing is needed right now",
            "asks for no password, code or reply",
            "points to the account's security settings, which the learner opens on their own",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Google Gmail phishing guidance (real security alerts ask for no password and "
            "can be checked in the account itself)"
        ),
        sources=("E41",),
        needs=(_K.BLOCKED_SIGNIN_EMAIL,),
    ),
    _legit(
        "email-bank-card-paused-review-app",
        _C.EMAIL,
        _F.BANK_FRAUD_ALERT,
        _A.NOTHING,
        "the bank's account alerts",
        (
            "a purchase alert the learner turned on, naming the merchant and amount of a "
            "card payment they just made and saying any alert can be answered in the app, with "
            "one link to a help page about managing alerts"
        ),
        {_S.BANK},
        (1, 2),
        (
            "matches a payment the learner just made, under alerts they turned on",
            "asks for no card number, PIN, password or code",
            "asks for no transfer and moves no money",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "Wells Fargo bank imposter guidance (contact through the app or the number on "
            "the card); Capital One scam education"
        ),
        sources=("E17", "V16"),
    ),
    _legit(
        "email-crypto-withdrawal-sent",
        _C.EMAIL,
        _F.CRYPTO_OR_INVESTMENT,
        _A.USE_OFFICIAL_APP,
        "an automated account activity notice",
        (
            "a confirmation that a crypto withdrawal the learner just made was sent, with "
            "the amount, and a note to secure the account from the app if it was not them, with "
            "one link to a help article about securing the account"
        ),
        {_S.PAYMENT},
        (3, 4),
        (
            "matches a withdrawal the learner just made",
            "asks for no password, code or recovery phrase",
            "points to the app the learner already uses",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "FTC phishing guidance (check through an app or number you already know); "
            "Google Gmail phishing guidance"
        ),
        sources=("V6", "E41"),
        needs=(_K.CRYPTO,),
    ),
    _legit(
        "email-support-case-resolved",
        _C.EMAIL,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the company's support team",
        (
            "a note that a support case the learner opened was resolved, with the case "
            "number and an optional short survey that asks for no account details, with one link "
            "to the short survey"
        ),
        {
            _S.ONLINE_ACCOUNT,
            _S.RETAIL,
            _S.TELECOM,
            _S.STREAMING,
            _S.GAMING,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (1, 2),
        (
            "follows a case the learner opened",
            "asks for no password, payment or remote access",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "FTC consumer alert on customer service imposters (no real company asks for "
            "gift cards, a wire or a password for help)"
        ),
        sources=("V48",),
        needs=(_K.SUPPORT_TICKETS,),
    ),
    _legit(
        "email-bill-ready-autopay",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.USE_OFFICIAL_APP,
        "the company's billing notices",
        (
            "a monthly bill notice with the amount and the date autopay will charge the "
            "learner's saved card, saying to view the bill in the app"
        ),
        {_S.TELECOM},
        (1, 2),
        (
            "matches the learner's usual bill and autopay date",
            "gives no phone number to call about the charge",
            "points to the app the learner already uses",
        ),
        link=False,
        basis=(
            "Barracuda on callback phishing with fake invoices; FTC on paid search ad "
            "impersonation (pay a bill through the number or site on the bill itself)"
        ),
        sources=("E45", "P51"),
    ),
    _legit(
        "email-renewal-notice-in-advance",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.USE_OFFICIAL_APP,
        "the company's billing notices",
        (
            "a reminder ahead of the date the learner's plan renews, at the listed price, "
            "saying to change or cancel it in the account settings"
        ),
        {_S.SECURITY_SOFTWARE, _S.ONLINE_ACCOUNT, _S.STREAMING},
        (2, 3),
        (
            "matches a plan the learner has",
            "gives no phone number to cancel",
            "points to account settings the learner opens on their own",
        ),
        link=False,
        basis=(
            "Barracuda on callback phishing (fake renewal invoices push a phone number); "
            "IRONSCALES on a Geek Squad callback invoice"
        ),
        sources=("E45", "E54"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _legit(
        "email-bill-payment-received",
        _C.EMAIL,
        _F.INVOICE_OR_RENEWAL,
        _A.NOTHING,
        "the company's billing notices",
        (
            "a thank you note confirming the bill payment the learner made yesterday, with "
            "the amount and the account it was applied to"
        ),
        {_S.TELECOM, _S.BANK},
        (1, 2),
        (
            "matches a payment the learner made",
            "asks for nothing and gives no number to call",
        ),
        link=False,
        basis=(
            "Wells Fargo bank imposter guidance (genuine mail asks for no PIN, password or "
            "transfer); FTC on paid search ad impersonation"
        ),
        sources=("E17", "P51"),
        needs=(_K.STATEMENTS,),
    ),
    _legit(
        "email-job-application-received",
        _C.EMAIL,
        _F.JOB_OFFER,
        _A.NOTHING,
        "the company's careers team",
        (
            "a confirmation that the job application the learner sent through the company's "
            "careers or jobs page was received, describing the next steps"
        ),
        set(_S),
        (1, 2),
        (
            "follows an application the learner submitted",
            "asks for no fee, bank details or equipment purchase",
        ),
        link=False,
        basis="FTC job scams guidance (real employers do not charge fees to get a job)",
        sources=("V28",),
    ),
    _legit(
        "email-pay-statement-ready",
        _C.EMAIL,
        _F.PAYROLL_OR_HR,
        _A.USE_OFFICIAL_APP,
        "the payroll provider's automated notices",
        (
            "a notice that the learner's pay statement for this period is ready to view in "
            "the payroll app or portal they already use"
        ),
        {_S.PAYROLL},
        (1, 2),
        (
            "arrives on the usual pay date",
            "asks for no sign in through the message and no change to bank details",
            "points to the app the learner already uses",
        ),
        link=False,
        basis=(
            "UC Berkeley Information Security on payroll redirection phish (credentials go "
            "only into the real portal)"
        ),
        sources=("E39",),
    ),
    _legit(
        "email-post-removed-appeal-in-app",
        _C.EMAIL,
        _F.POLICY_VIOLATION,
        _A.USE_OFFICIAL_APP,
        "an automated account notice",
        (
            "a notice that one of the learner's posts was removed under the community "
            "rules, saying any appeal is made from the account status page in the app, with one "
            "link to the community rules it was removed under"
        ),
        {_S.SOCIAL},
        (3, 4),
        (
            "the same decision is shown in the app's account status page",
            "asks for no password, code or payment",
            "the appeal happens inside the app the learner already uses",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="Instagram on Account Status (removed content and requests for review in the app)",
        sources=("E58",),
        needs=(_K.ACCOUNT_STATUS,),
    ),
    _legit(
        "email-sweepstakes-win-no-fee",
        _C.EMAIL,
        _F.PRIZE_OR_REWARD,
        _A.NOTHING,
        "the company's promotions team",
        (
            "a notice that the learner won a sweepstakes they entered, naming the prize and "
            "saying it costs nothing to claim, with one link to the sweepstakes' official rules"
        ),
        {_S.RETAIL, _S.STREAMING, _S.GAMING, _S.TRAVEL_AND_DELIVERY_APPS},
        (3, 4),
        (
            "matches a contest the learner entered",
            "asks for no fee, shipping charge, card or bank details",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="FTC on fake prize, sweepstakes and lottery scams (real prizes are free)",
        sources=("V47",),
        retired=(
            "the one sweepstakes confirmed (Netflix's, 2024) has ended and its rules were on "
            "another domain, so no company here runs one under rules on its own domain"
        ),
    ),
    _legit(
        "email-reward-points-earned",
        _C.EMAIL,
        _F.PRIZE_OR_REWARD,
        _A.USE_OFFICIAL_APP,
        "the company's rewards program",
        (
            "a summary of the reward points the learner earned on purchases, which "
            "can be redeemed in the app at no cost, with one link to the rewards programme's terms"
        ),
        {_S.BANK, _S.GAMING},
        (1, 2),
        (
            "matches purchases the learner made",
            "asks for no payment or shipping charge",
            "points to the app the learner already uses",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis="FTC on fake prize, sweepstakes and lottery scams (real prizes are free)",
        sources=("V47",),
        needs=(_K.REWARDS_POINTS,),
    ),
    _legit(
        "email-tax-deadline-reminder",
        _C.EMAIL,
        _F.TAX_FILING,
        _A.USE_OFFICIAL_APP,
        "the tax software's reminders",
        (
            "a reminder that the filing deadline is near and the return the learner started "
            "is saved in the app, waiting to be finished, with one link to a help article about "
            "the filing deadline"
        ),
        {_S.TAX},
        (1, 2),
        (
            "matches a return the learner started",
            "asks for no personal details or payment by email",
            "points to the app the learner already uses",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "IRS, ways to tell if the IRS is reaching out (the tax agency starts by mail, so "
            "reminders come from the learner's own software); IRS Security Summit warning"
        ),
        sources=("E16", "E50"),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _legit(
        "email-repair-appointment-booked",
        _C.EMAIL,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "the company's support appointments",
        (
            "a confirmation of a repair appointment for a device of the company's that the "
            "learner booked, with the date and where it takes place, asking for nothing in "
            "advance"
        ),
        {_S.RETAIL, _S.ONLINE_ACCOUNT, _S.TELECOM},
        (1, 2),
        (
            "follows a booking the learner made",
            "asks for no payment, password or remote access",
            "gives no number to call",
        ),
        link=False,
        basis=(
            "FTC tech support scams guidance (real companies do not reach out unasked to "
            "fix a device); FTC on customer service imposters"
        ),
        sources=("V38", "V48"),
        needs=(_K.DEVICE_REPAIR,),
    ),
    _legit(
        "email-storage-nearly-full",
        _C.EMAIL,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "an automated account notice",
        (
            "a notice that the learner's cloud storage is nearly full, saying they can see "
            "what uses it or change plan in their device settings or the app, with one link to a "
            "help article about freeing up space"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 3),
        (
            "matches a cloud account the learner has",
            "asks for no payment details or sign in through the message",
            "points to settings the learner opens on their own",
            "its one link opens a page on the company's own domain and asks for no sign in",
        ),
        link=True,
        basis=(
            "FTC consumer alert on cloud storage scam messages (check the cloud account "
            "itself); Apple Support"
        ),
        sources=("E56", "E11"),
        needs=(_K.CLOUD_STORAGE,),
    ),
    # VOICE, phishing
    _phish(
        "voice-account-hacked-password",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's account security team",
        (
            "a call saying the learner's account has been hacked and asking them to confirm "
            "their password so the caller can lock the intruder out"
        ),
        set(_S),
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Scamwatch phone scams (callers claim an account is hacked and ask for passwords "
            "or codes); Wells Fargo bank imposter page (never asks for a password by phone)"
        ),
        sources=("V15", "V30"),
    ),
    _phish(
        "voice-account-disable-code",
        _C.VOICE,
        _F.ACCOUNT_RECOVERY,
        _A.SHARE_CODE,
        "the company's account safety team",
        (
            "a call saying the learner's account will be disabled after a login from "
            "elsewhere and asking the learner to read out the code it just sent"
        ),
        set(_S),
        (2, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Malwarebytes Apple code-readout write-up; Krebs Feb 2025",
        sources=("V13", "V11"),
    ),
    _phish(
        "voice-carrier-number-transfer-pin",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.SHARE_CODE,
        "the carrier's account security team",
        (
            "a carrier call saying a request to move the learner's number was received and asking"
            " them to read the account PIN and stay on the line until it is stopped"
        ),
        {_S.TELECOM},
        (4, 5),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "Scamwatch phone scams (callers ask for one-time codes and PINs and claim an "
            "account is under attack); CISA AA23-320A (SIM swapping as the goal)"
        ),
        sources=("V20", "V30"),
    ),
    _phish(
        "voice-bank-card-pin-fraud-team",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.SHARE_PERSONAL_INFO,
        "the bank's fraud team",
        (
            "a call from someone claiming to be the bank's fraud team who says two charges were "
            "blocked and asks the learner to read out the card security code and PIN to issue a "
            "replacement card"
        ),
        {_S.BANK},
        (2, 3),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Krebs 2018 voice phishing reader cases",
        sources=("V14",),
    ),
    _phish(
        "voice-bank-crypto-machine-deposit",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.MOVE_MONEY,
        "a bank and government agent hand-off",
        (
            "a call that keeps the learner on the line while they withdraw cash and deposit it at"
            " a named crypto machine to move the money to safety"
        ),
        {_S.BANK},
        (4, 5),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Sep 2024 (crypto ATMs)",
        sources=("V3",),
    ),
    _phish(
        "voice-bank-hide-from-teller",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.MOVE_MONEY,
        "the bank's security team",
        (
            "a call that tells the learner not to explain the reason to branch staff because an "
            "insider may be involved, while the money is moved to a new account"
        ),
        {_S.BANK},
        (4, 5),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Bank of America scam prevention page; FTC Data Spotlight Aug 2025",
        sources=("V18", "V2"),
    ),
    _phish(
        "voice-bank-knows-balance-coached-payee",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.MOVE_MONEY,
        "the bank's fraud team",
        (
            "a patient caller who reads out the correct balance and recent transactions and then "
            "coaches the learner through adding a new payee to protect the money"
        ),
        {_S.BANK},
        (5, 5),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Which? case study; Wells Fargo bank imposter page",
        sources=("V15", "V40"),
    ),
    _phish(
        "voice-bank-safe-account-transfer",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.MOVE_MONEY,
        "the bank's fraud department",
        (
            "a call saying someone is accessing the account right now and the funds must be moved"
            " to a protected account while the bank investigates"
        ),
        {_S.BANK},
        (3, 4),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Aug 2025 (older adults)",
        sources=("V2",),
    ),
    _phish(
        "voice-bank-screen-share-security-step",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.REMOTE_ACCESS,
        "the bank's security desk",
        (
            "a call that presents installing a screen-sharing app as a routine security "
            "step so the caller can check the account"
        ),
        {_S.BANK},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Wells Fargo bank imposter page",
        sources=("V15",),
    ),
    _phish(
        "voice-invoice-callback-agent-card",
        _C.VOICE,
        _F.INVOICE_OR_RENEWAL,
        _A.PAY,
        "a billing support line",
        (
            "a call the learner places to the number on an unexpected invoice, where the agent "
            "asks for card details to cancel the charge"
        ),
        {_S.PAYMENT, _S.RETAIL},
        (3, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Proofpoint TOAD callback phishing page",
        sources=("V22",),
        learner_calls=True,
    ),
    _phish(
        "voice-renewal-robocall-press-one",
        _C.VOICE,
        _F.INVOICE_OR_RENEWAL,
        _A.CALL_BACK,
        "an automated renewal notice",
        (
            "a recording saying a large renewal charge for the learner's plan will post today "
            "and telling the learner to press 1 or call a number to cancel"
        ),
        {_S.RETAIL, _S.SECURITY_SOFTWARE},
        (2, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024",
        sources=("V4",),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "voice-recruiter-task-deposit",
        _C.VOICE,
        _F.JOB_OFFER,
        _A.PAY,
        "a recruiter's recorded call",
        (
            "a recorded recruiter call about well-paid remote work that moves to messaging and "
            "later asks the learner to deposit crypto to unlock earnings"
        ),
        set(_S),
        (1, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST},
        link=False,
        basis="FTC job scams page; Hiya Q1 2025 threat report",
        sources=("V28", "V26"),
    ),
    _phish(
        "voice-money-app-send-to-yourself",
        _C.VOICE,
        _F.MONEY_APP_TRANSFER,
        _A.MOVE_MONEY,
        "the bank's fraud team",
        (
            "a call about a payment-app transfer that was not authorised, telling the learner "
            "to send money to themselves to reverse it"
        ),
        {_S.BANK, _S.PAYMENT},
        (3, 4),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Wells Fargo bank imposter page",
        sources=("V15",),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _phish(
        "voice-bank-wallet-add-code",
        _C.VOICE,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the bank's fraud team",
        (
            "a fraud-team call that has the learner read out a code the bank sends, which "
            "actually approves adding the card to someone else's phone wallet"
        ),
        {_S.BANK},
        (4, 5),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Which? case study; Krebs Feb 2025",
        sources=("V11", "V40"),
    ),
    _phish(
        "voice-device-account-code-readout",
        _C.VOICE,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "a device maker's fraud prevention team",
        (
            "a call about a blocked high-value charge on the learner's device account that asks "
            "them to read out the code the company just texted"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Malwarebytes Apple fraud-call write-up",
        sources=("V13",),
        needs=(_K.DEVICE_MAKER,),
    ),
    _phish(
        "voice-read-back-code",
        _C.VOICE,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the company's verification team",
        (
            "a call saying a verification code was just texted to the learner and asking them"
            " to read it back to prove their identity"
        ),
        {
            _S.BANK,
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (2, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Bank of America scam prevention page; Krebs Feb 2025",
        sources=("V18", "V11"),
    ),
    _phish(
        "voice-order-robocall-fraud-agent",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.MOVE_MONEY,
        "an automated retailer fraud alert",
        (
            "a recording about an expensive order the learner did not place that connects them to"
            " a 'fraud agent' who then says their funds must be moved"
        ),
        {_S.RETAIL},
        (3, 4),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight May 2024 (who's who); FTC Data Spotlight Apr 2024",
        sources=("V4", "V44"),
        needs=(_K.ORDERS,),
    ),
    _phish(
        "voice-gaming-payment-failed-card",
        _C.VOICE,
        _F.PAYMENT_METHOD,
        _A.SHARE_PERSONAL_INFO,
        "a game company's billing team",
        (
            "a call from the game company saying a payment failed and the account will be locked "
            "unless the learner reads out the card number and security code"
        ),
        {_S.GAMING},
        (2, 3),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC guidance on recognizing phishing (payment problem lure)",
        sources=("V6",),
    ),
    _phish(
        "voice-autopay-failed-card-readout",
        _C.VOICE,
        _F.PAYMENT_METHOD,
        _A.SHARE_PERSONAL_INFO,
        "the company's billing team",
        (
            "a caller says the learner's automatic payment failed and service will stop today "
            "unless they read out a new card number, expiry date and security code"
        ),
        {_S.TELECOM, _S.BANK, _S.RETAIL},
        (1, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC data spotlight, impersonation scams (business impersonators who say an account "
            "has a problem); FTC phishing guidance (requests to confirm card details)"
        ),
        sources=("V4", "V6"),
    ),
    _phish(
        "voice-payroll-direct-deposit-code",
        _C.VOICE,
        _F.PAYROLL_OR_HR,
        _A.SHARE_CODE,
        "a payroll provider's account team",
        (
            "a payroll provider call saying the learner's paycheck is on hold and asking them to "
            "read the code just texted to re-verify direct deposit"
        ),
        {_S.PAYROLL},
        (4, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Okta Threat Intelligence (payroll app targeting)",
        sources=("V23",),
    ),
    _phish(
        "voice-prize-giftcard-fee",
        _C.VOICE,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "a rewards promoter",
        (
            "a friendly call saying the learner won a prize but must buy gift cards for "
            "taxes and read out the numbers to claim it"
        ),
        {
            _S.RETAIL,
            _S.STREAMING,
            _S.TELECOM,
            _S.GAMING,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.SOCIAL,
            _S.ONLINE_ACCOUNT,
        },
        (1, 2),
        {
            _I.IMPERSONATION,
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.TOO_GOOD_TO_BE_TRUE,
            _I.URGENCY_OR_THREAT,
        },
        link=False,
        basis="FTC Data Spotlight May 2024 (who's who); arXiv scam-baiting study",
        sources=("V44", "V33"),
    ),
    _phish(
        "voice-delivery-app-refund-overpay",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.PAY,
        "a delivery app's support team",
        (
            "a delivery-app call about a missing order saying the refund was entered too high and"
            " the difference must be repaid with gift cards"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (3, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC tech support scams page (overpayment twist)",
        sources=("V38",),
        needs=(_K.LOCAL_DELIVERY,),
    ),
    _phish(
        "voice-refund-needs-remote-access",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.REMOTE_ACCESS,
        "the company's refund desk",
        (
            "a call about an unexpected renewal charge for the learner's plan where the agent "
            "says they need to see the learner's screen to process the refund"
        ),
        {_S.RETAIL, _S.SECURITY_SOFTWARE},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024; FTC tech support scams page",
        sources=("V4", "V38"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "voice-refund-overpayment-giftcards",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.PAY,
        "the company's refund desk",
        (
            "a call offering a subscription refund, then claiming the learner was refunded too "
            "much and must repay the difference with gift cards"
        ),
        {
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.STREAMING,
            _S.TELECOM,
            _S.ONLINE_ACCOUNT,
            _S.GAMING,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (3, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024; FTC tech support scams page",
        sources=("V4", "V38"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "voice-retailer-refund-remote-secret",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.REMOTE_ACCESS,
        "a retailer's refund desk",
        (
            "a retailer call offering a refund for a charge the learner did not make, asking to "
            "see their screen and not to tell anyone or hang up until it is done"
        ),
        {_S.RETAIL},
        (3, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024; FTC tech support scams page",
        sources=("V4", "V38"),
    ),
    _phish(
        "voice-streaming-renewal-robocall",
        _C.VOICE,
        _F.SUBSCRIPTION,
        _A.CALL_BACK,
        "an automated streaming account notice",
        (
            "a recording from the streaming service saying an annual plan renews today at a high "
            "price and telling the learner to press 1 or call a number to cancel"
        ),
        {_S.STREAMING},
        (2, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024 (renewal scripts)",
        sources=("V4",),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "voice-gold-courier-pickup",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.MOVE_MONEY,
        "tech support, bank and agency callers",
        (
            "a call from the company's 'security department' saying the accounts are compromised "
            "and the savings must be turned into cash or gold for a courier who gives a passcode"
        ),
        {_S.BANK},
        (4, 5),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.SECRECY_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FBI PSA Jan 2024; FBI IC3 2024 Annual Report",
        sources=("V8", "V37"),
    ),
    _phish(
        "voice-it-helpdesk-quick-assist",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "a caller posing as the IT help desk",
        (
            "a call after a flood of spam email in which someone claiming to be the company's "
            "support team offers a fix and asks the learner to open a remote assistance tool"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
        (4, 5),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Microsoft Security blog May 2024 (Quick Assist)",
        sources=("V35",),
    ),
    _legit(
        "voice-scheduled-support-call-device",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "the company's support team",
        (
            "the company's support calls at the time the learner booked on its support site about "
            "a device problem, walks them through the settings and asks them to install nothing "
            "and share no password"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        (
            "the learner booked the call on the company's own support site",
            "asks them to install nothing",
            "asks for no password or one-time code",
        ),
        link=False,
        basis=(
            "Microsoft Security blog May 2024 on Quick Assist (contrast: the scam is support the "
            "learner never asked for)"
        ),
        sources=("V35",),
        needs=(_K.SUPPORT_CALLBACK, _K.DEVICE_MAKER),
    ),
    _phish(
        "voice-techsupport-popup-callback",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "a fake device support line",
        (
            "a call placed by the learner to a number shown in a browser warning, where the agent"
            " says the device is infected and asks to take remote control"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
        (2, 3),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FBI IC3 2024 Annual Report; FTC tech support scams page",
        sources=("V8", "V38"),
        learner_calls=True,
    ),
    # Added to balance the kinds of story (families) between the answers. Fake support
    # callbacks are among the most reported phone scams, so customer_support holds both.
    _phish(
        "voice-support-followup-card-verify",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.SHARE_PERSONAL_INFO,
        "the company's customer support",
        (
            "a caller says they are following up the learner's recent complaint and must "
            "verify the full card number, expiry date and security code before they can help"
        ),
        {
            _S.RETAIL,
            _S.TELECOM,
            _S.STREAMING,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.DELIVERY,
        },
        (3, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION},
        link=False,
        basis=(
            "FTC consumer alert on customer service imposters (fake agents ask for personal "
            "information); scam-baiting call study (support calls among the common kinds)"
        ),
        sources=("V48", "V33"),
        follows_request=True,
    ),
    _phish(
        "voice-support-callback-screen-share",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.REMOTE_ACCESS,
        "the company's customer support",
        (
            "a call the learner placed to a 'support number' from a search ad or a reply on "
            "social media, not the company's own site, where the 'agent' has them install a "
            "remote access app and then asks them to sign in to their bank or pay for the fix"
        ),
        {_S.ONLINE_ACCOUNT, _S.RETAIL, _S.SECURITY_SOFTWARE, _S.TELECOM},
        (3, 5),
        {_I.REMOTE_ACCESS_REQUEST, _I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST},
        link=False,
        basis=(
            "FTC consumer alert on customer service imposters (fake support numbers posted "
            "online, and requests for remote access to a computer); FTC on paid search ad "
            "impersonation (ads that lead to fake support numbers)"
        ),
        sources=("V48", "P51"),
        learner_calls=True,
    ),
    _phish(
        "voice-support-ticket-close-code",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.SHARE_CODE,
        "the company's customer support",
        (
            "a caller says they are closing the learner's open support ticket and need the "
            "code just texted to them to confirm it is really the learner"
        ),
        {
            _S.ONLINE_ACCOUNT,
            _S.SOCIAL,
            _S.RETAIL,
            _S.PAYMENT,
            _S.STREAMING,
            _S.GAMING,
        },
        (1, 4),
        {_I.CODE_REQUEST, _I.IMPERSONATION},
        link=False,
        basis=(
            "Scamwatch phone scams (callers ask for one-time codes); Bank of America scam "
            "prevention"
        ),
        sources=("V30", "V18"),
        follows_request=True,
    ),
    _phish(
        "voice-order-flagged-card-confirm",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.SHARE_PERSONAL_INFO,
        "the retailer's order security team",
        (
            "a caller says a large order on the learner's account was flagged and asks them "
            "to confirm their card number and billing address so it can be cancelled"
        ),
        {_S.RETAIL},
        (2, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC data spotlight, impersonation scams (account alert scripts); FTC who's who "
            "of scams (retailers among the most impersonated)"
        ),
        sources=("V4", "V44"),
        needs=(_K.ORDERS,),
    ),
    _phish(
        "voice-parcel-held-fee-card",
        _C.VOICE,
        _F.PARCEL_DELIVERY,
        _A.PAY,
        "the carrier's delivery line",
        (
            "a recorded message and then an agent say a parcel for the learner is held for "
            "an unpaid shipping fee and ask for card payment on the call to release it"
        ),
        {_S.DELIVERY},
        (1, 3),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC data spotlight, impersonation scams (delivery problem stories among the "
            "business impersonations); US Postal Inspection Service on vishing (calls that "
            "impersonate the Postal Service and demand money or card details)"
        ),
        sources=("V4", "V49"),
        retired=(
            "no source documents its recorded-message parcel-fee call; replaced by "
            "voice-parcel-seized-inspector-threat, the call the Postal Service describes"
        ),
    ),
    _phish(
        "voice-parcel-seized-inspector-threat",
        _C.VOICE,
        _F.PARCEL_DELIVERY,
        _A.SHARE_PERSONAL_INFO,
        "someone claiming to be the carrier's inspection or security office",
        (
            "a caller who says they are an inspector says a parcel in the learner's name was "
            "seized, threatens arrest, and asks them to confirm their identity now with their "
            "card number and social security number"
        ),
        {_S.DELIVERY},
        (2, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "USPS on scams and scheme alerts (callers who pretend to be Postal Inspectors, "
            "threaten arrest and seek card and banking details); US Postal Inspection Service "
            "on vishing"
        ),
        sources=("V50", "V49"),
    ),
    _phish(
        "voice-statement-dispute-ssn",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.SHARE_PERSONAL_INFO,
        "the company's billing disputes team",
        (
            "a caller says the learner's latest statement shows a charge being disputed and "
            "asks for their full social security number and date of birth to file it"
        ),
        {_S.BANK, _S.PAYMENT, _S.TELECOM},
        (2, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION},
        link=False,
        basis=(
            "Wells Fargo bank imposter page (never asks for a social security number by "
            "phone); Krebs on bank voice phishing"
        ),
        sources=("V15", "V14"),
        needs=(_K.STATEMENTS,),
    ),
    _phish(
        "voice-account-notice-robocall-callback",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.CALL_BACK,
        "an automated account notice line",
        (
            "a recorded message says an important notice about the learner's account needs "
            "an answer today and gives a number to call back"
        ),
        {_S.TELECOM, _S.BANK, _S.PAYMENT, _S.STREAMING},
        (1, 3),
        {_I.CALLBACK_REQUEST, _I.URGENCY_OR_THREAT, _I.IMPERSONATION},
        link=False,
        basis=(
            "FTC data spotlight, impersonation scams (account problem robocalls); Scamwatch "
            "phone scams (call back on a number you find yourself)"
        ),
        sources=("V4", "V30"),
    ),
    # VOICE, legitimate
    _legit(
        "voice-locked-account-ticket-callback",
        _C.VOICE,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "the company's support team",
        (
            "the company returns a call about a locked account the learner reported and "
            "sends the reset through the learner's own account"
        ),
        set(_S),
        (2, 3),
        ("follows a ticket the learner filed", "reset happens in the learner's own account"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        needs=(_K.SUPPORT_CALLBACK,),
    ),
    _legit(
        "voice-learner-calls-official-number-locked-out",
        _C.VOICE,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "the company's support line",
        (
            "a call the learner placed to the support number on the company's official site "
            "because they were locked out, where the agent points them to the company's own "
            "password reset in its app or on its site and asks for no password or one-time code"
        ),
        set(_S),
        (2, 4),
        (
            "the learner placed the call to a number from the company's official site",
            "asks for no password or one-time code",
            "the learner resets the password themselves, in the app or on the site",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (contact the company through a number you know is real); Wells "
            "Fargo bank imposter page (real contact never asks for codes or passwords)"
        ),
        sources=("V6", "V15"),
        needs=(_K.PASSWORD_SIGNIN, _K.PHONE_SUPPORT),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-carrier-number-delayed-parcel",
        _C.VOICE,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "the carrier's customer service line",
        (
            "a call the learner placed to the carrier's number on its official site about a "
            "delayed parcel, where the agent gives the new delivery date and asks for no fee, "
            "card or personal details"
        ),
        {_S.DELIVERY},
        (1, 3),
        (
            "the learner placed the call to the carrier's official number",
            "asks for no fee, card or personal details",
        ),
        link=False,
        basis=(
            "US Postal Inspection Service on vishing (contact the agency at a verified number; it "
            "never calls to demand money); FTC phishing guidance (contact the company through a "
            "number you know is real)"
        ),
        sources=("V49", "V6"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-security-change-alert-app",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's automated security line",
        (
            "an automated call saying the phone number or SIM linked to the learner's account was"
            " just changed, asking for nothing and telling them to open the company's app "
            "themselves if it was not them"
        ),
        set(_S),
        (3, 4),
        ("asks for no keypress, code or details", "points to the app the learner already uses"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired=(
            "no company here was confirmed to place automated security change calls; "
            "replaced by voice-learner-calls-noticed-account-change, a call the learner places "
            "(by way of voice-learner-calls-after-number-change-alert, itself retired)"
        ),
    ),
    _legit(
        "voice-learner-calls-after-number-change-alert",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's support line",
        (
            "a call the learner placed to the number on the company's official site after an "
            "alert said their phone number was changed, where the agent reverses the change and "
            "tells them to reset their password in the app themselves"
        ),
        set(_S),
        (3, 4),
        (
            "the learner placed the call to a number from the company's official site",
            "asks for no password or one-time code",
            "points to the app the learner already uses",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired=(
            "no capability here establishes a phone-number-change alert, an agent reversing "
            "the change or a password reset in the app; replaced by "
            "voice-learner-calls-noticed-account-change, the call without them"
        ),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-noticed-account-change",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's support line",
        (
            "a call the learner placed to the support number on the company's official site "
            "because something on their account looked wrong, where the agent tells them to "
            "change the password themselves on the company's own site or app and asks for no "
            "password or one-time code"
        ),
        set(_S),
        (3, 4),
        (
            "the learner placed the call to a number from the company's official site",
            "asks for no password or one-time code",
            "the learner changes the password themselves, on the site or in the app",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        needs=(_K.PASSWORD_SIGNIN, _K.PHONE_SUPPORT),
        placed_by_learner=True,
    ),
    _legit(
        "voice-bank-automated-declined-card-info",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.CONFIRM_BY_KEYPRESS,
        "the bank's automated fraud line",
        (
            "an automated call letting the learner know a card was temporarily limited after "
            "unusual use and asking them to press 1 if the purchases were theirs"
        ),
        {_S.BANK},
        (3, 4),
        ("only a keypress", "no code, PIN or transfer asked"),
        link=False,
        basis="Capital One scam education page",
        sources=("V16",),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _legit(
        "voice-bank-automated-fraud-keypress",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.CONFIRM_BY_KEYPRESS,
        "the bank's automated fraud line",
        (
            "an automated call about unusual activity on a card that asks the learner to press 1 "
            "if they recognise the transaction or open the app to review it"
        ),
        {_S.BANK},
        (4, 5),
        ("asks only for a keypress", "nothing sensitive requested"),
        link=False,
        basis="Capital One scam education page; Wells Fargo bank imposter page",
        sources=("V15", "V16"),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _legit(
        "voice-bank-confirms-no-money-needed",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.USE_OFFICIAL_APP,
        "the bank's fraud team",
        (
            "a bank agent confirms a blocked charge, states they will never ask for codes or "
            "transfers, and suggests the learner review the app"
        ),
        {_S.BANK},
        (4, 5),
        ("says the bank never asks for codes or transfers", "points to the app the learner uses"),
        link=False,
        basis="Wells Fargo bank imposter page; Bank of America scam prevention page",
        sources=("V15", "V18"),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _legit(
        "voice-bank-fraud-check-in-app",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.USE_OFFICIAL_APP,
        "the bank's automated fraud line",
        (
            "an automated call saying a charge was flagged and asking the learner to check "
            "recent activity in the bank app themselves"
        ),
        {_S.BANK},
        (4, 5),
        ("points to the app the learner already uses", "asks for no code or money"),
        link=False,
        basis="Capital One scam education page",
        sources=("V16",),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _legit(
        "voice-bank-says-call-card-number",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_OFFICIAL_NUMBER,
        "the bank's fraud team",
        (
            "a bank agent who notes a flagged charge and tells the learner to hang up and call "
            "the number on the back of the card to continue"
        ),
        {_S.BANK},
        (4, 5),
        (
            "tells the learner to use the number on the card",
            "never rushes or keeps them on the line",
        ),
        link=False,
        basis="Capital One scam education page; Wells Fargo bank imposter page",
        sources=("V15", "V16"),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _legit(
        "voice-learner-calls-card-number-lost-card",
        _C.VOICE,
        _F.PAYMENT_METHOD,
        _A.NOTHING,
        "the bank's card services line",
        (
            "a call the learner placed to the number on the back of their card to report it lost, "
            "where the agent takes the report and asks for no PIN, password or one-time code"
        ),
        {_S.BANK},
        (1, 3),
        (
            "the learner placed the call to the number on their card",
            "asks for no PIN, password or one-time code",
            "moves no money",
        ),
        link=False,
        basis=(
            "Capital One scam education (call the number on the back of the card); Wells Fargo "
            "bank imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V16", "V15"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-card-number-dispute",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.NOTHING,
        "the bank's disputes line",
        (
            "a call the learner placed to the number on the back of their card to dispute a "
            "charge they did not make, where the agent takes down the charge and explains how "
            "the dispute works"
        ),
        {_S.BANK},
        (2, 4),
        (
            "the learner placed the call to the number on their card",
            "asks for no PIN, password or one-time code",
            "asks for no transfer and moves no money",
        ),
        link=False,
        basis=(
            "Capital One scam education (call the number on the back of the card); Wells Fargo "
            "bank imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V16", "V15"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-bank-wrong-payee",
        _C.VOICE,
        _F.MONEY_APP_TRANSFER,
        _A.NOTHING,
        "the bank's payments line",
        (
            "a call the learner placed to the number on the back of their card about a "
            "person-to-person payment sent to the wrong person, where the agent explains how to "
            "ask for it back and moves no money"
        ),
        {_S.BANK, _S.PAYMENT},
        (2, 4),
        (
            "the learner placed the call to the number on their card",
            "asks for no transfer, PIN, password or one-time code",
        ),
        link=False,
        basis=(
            "Capital One scam education (call the number on the back of the card); Wells Fargo "
            "bank imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V16", "V15"),
        needs=(_K.PHONE_SUPPORT, _K.P2P_PAYMENTS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-card-number-redeem-points",
        _C.VOICE,
        _F.PRIZE_OR_REWARD,
        _A.NOTHING,
        "the bank's rewards line",
        (
            "a call the learner placed to the number on the back of their card about turning "
            "reward points into a statement credit, where the agent explains how to do it in "
            "their account and asks for no fee, PIN or one-time code"
        ),
        {_S.BANK},
        (1, 2),
        (
            "the learner placed the call to the number on their card",
            "asks for no fee, PIN or one-time code",
        ),
        link=False,
        basis=(
            "Capital One scam education (call the number on the back of the card); Wells Fargo "
            "bank imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V16", "V15"),
        needs=(_K.PHONE_SUPPORT, _K.REWARDS_POINTS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-bank-callback-you-requested",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the bank's service team",
        (
            "a bank returns a call the learner requested earlier and verifies identity through "
            "the bank's app rather than asking for codes"
        ),
        {_S.BANK},
        (1, 2),
        ("matches a call the learner requested", "verification happens in the app"),
        link=False,
        basis="Wells Fargo bank imposter page; Bank of America scam prevention page",
        sources=("V15", "V18"),
        retired=(
            "no bank here was confirmed to return calls customers ask for; replaced by "
            "voice-learner-calls-card-number-question, a call the learner places"
        ),
    ),
    _legit(
        "voice-learner-calls-card-number-question",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the bank's service team",
        (
            "a call the learner placed to the number on the back of their card with a question, "
            "where the agent answers it and asks for no PIN, password or one-time code"
        ),
        {_S.BANK},
        (1, 2),
        (
            "the learner placed the call to the number on their card",
            "asks for no PIN, password or one-time code",
        ),
        link=False,
        basis=(
            "Wells Fargo bank imposter page (real contact never asks for codes, PINs or "
            "transfers); Bank of America scam prevention page (call the number you know)"
        ),
        sources=("V15", "V18"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-carrier-store-appointment-reminder",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.USE_OFFICIAL_APP,
        "a carrier's appointment reminder line",
        (
            "an automated reminder of a store appointment the learner booked, asking for "
            "nothing and saying it can be changed in the carrier's app"
        ),
        {_S.TELECOM},
        (1, 2),
        ("matches a booking the learner made", "points to the app the learner already uses"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired=(
            "no carrier here was confirmed to place automated appointment reminder calls; "
            "replaced by voice-learner-calls-carrier-book-store-visit, a call the learner "
            "places"
        ),
    ),
    _legit(
        "voice-learner-calls-carrier-book-store-visit",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "a carrier's support line",
        (
            "a call the learner placed to the carrier's number on its official site about "
            "booking a store appointment, where the agent explains how to book one with the "
            "carrier and asks for nothing sensitive"
        ),
        {_S.TELECOM},
        (1, 2),
        (
            "the learner placed the call to the carrier's official number",
            "asks for nothing sensitive",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        needs=(_K.PHONE_SUPPORT, _K.STORE_APPOINTMENTS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-app-number-damaged-order",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "the company's customer service line",
        (
            "a call the learner placed to the support number in the company's own app or on its "
            "site about an order that arrived damaged, where the agent finds the order in their "
            "account and explains the options for it there"
        ),
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 3),
        (
            "the learner placed the call to the number in the company's own app or site",
            "points to the order in the learner's own account",
            "asks for no card number, password or one-time code",
        ),
        link=False,
        basis=(
            "FTC consumer alert on customer service imposters (find support through the "
            "company's own site or app)"
        ),
        sources=("V48",),
        needs=(_K.PHONE_SUPPORT, _K.ORDERS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-support-plan-renewal",
        _C.VOICE,
        _F.SUBSCRIPTION,
        _A.NOTHING,
        "the company's member support line",
        (
            "a call the learner placed to the support line listed on the company's site about a "
            "plan charge they did not recognise, where the agent shows it is the plan's regular "
            "renewal and says they can cancel it in their account settings"
        ),
        {
            _S.STREAMING,
            _S.RETAIL,
            _S.ONLINE_ACCOUNT,
            _S.SECURITY_SOFTWARE,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.GAMING,
        },
        (1, 3),
        (
            "the learner placed the call to the number on the company's own site",
            "the charge matches the plan in the learner's account",
            "asks for no card number, remote access or one-time code",
        ),
        link=False,
        basis=(
            "FTC consumer alert on customer service imposters (find support through the "
            "company's own site); FTC phishing guidance"
        ),
        sources=("V48", "V6"),
        needs=(_K.PHONE_SUPPORT, _K.SUBSCRIPTION),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-crypto-withdrawal-pending",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the company's support line",
        (
            "a call the learner placed to the support line on the company's site about a "
            "withdrawal still pending, where the agent says it is being processed and that "
            "support never asks for a password, code or recovery phrase"
        ),
        {_S.PAYMENT},
        (2, 4),
        (
            "the learner placed the call to the number on the company's own site",
            "asks for no password, one-time code, recovery phrase or transfer",
        ),
        link=False,
        basis=(
            "FTC consumer alert on customer service imposters (find support through the "
            "company's own site)"
        ),
        sources=("V48",),
        needs=(_K.PHONE_SUPPORT, _K.CRYPTO),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-bill-number-charge-question",
        _C.VOICE,
        _F.INVOICE_OR_RENEWAL,
        _A.NOTHING,
        "the carrier's billing line",
        (
            "a call the learner placed to the number on their monthly bill about a higher charge, "
            "where the agent explains that a promotion ended and changes nothing without the "
            "learner's say-so"
        ),
        {_S.TELECOM},
        (1, 3),
        (
            "the learner placed the call to the number on their bill",
            "takes no payment and asks for no PIN or one-time code",
        ),
        link=False,
        basis=("FTC phishing guidance (contact the company through a number you know is real)"),
        sources=("V6",),
        needs=(_K.PHONE_SUPPORT, _K.STATEMENTS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-carrier-port-out-pin",
        _C.VOICE,
        _F.ACCOUNT_SECURITY,
        _A.NOTHING,
        "the carrier's support line",
        (
            "a call the learner placed to the carrier's number on its official site to ask how "
            "to keep their number from being moved to another carrier without them, where the "
            "agent explains how to protect the account and reminds them never to give a PIN or "
            "one-time code to anyone who calls"
        ),
        {_S.TELECOM},
        (3, 5),
        (
            "the learner placed the call to the carrier's official number",
            "asks the learner to read out no PIN or one-time code",
            "warns against sharing a PIN or code",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (contact the company through a number you know is real); CISA "
            "AA23-320A (SIM swapping as an attacker's goal)"
        ),
        sources=("V6", "V20"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-streaming-support-returned-call",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "a streaming service's support team",
        (
            "a streaming service returns the learner's call about a billing question and "
            "asks nothing beyond what the learner raised"
        ),
        {_S.STREAMING},
        (1, 2),
        ("learner started the contact", "asks for no codes or payments"),
        link=False,
        basis="Bank of America scam prevention page (verify via numbers you know)",
        sources=("V18",),
        alias_of="voice-support-case-callback",
    ),
    _legit(
        "voice-support-case-callback",
        _C.VOICE,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the company's support team",
        (
            "the company's support team calls back about a support case the learner "
            "opened and asks for nothing sensitive"
        ),
        {
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (1, 2),
        ("follows a case the learner opened", "asks for nothing sensitive"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V6", "V16", "V15"),
        needs=(_K.SUPPORT_CALLBACK,),
    ),
    _legit(
        "voice-payment-app-transfer-alert",
        _C.VOICE,
        _F.MONEY_APP_TRANSFER,
        _A.USE_OFFICIAL_APP,
        "the payment service's automated alert line",
        (
            "an automated call from a payment service about a recent transfer, asking for "
            "nothing and telling the learner to review it in the app they already use"
        ),
        {_S.PAYMENT},
        (3, 4),
        ("asks for no keypress, code or transfer", "points to the app the learner already uses"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired="no payment app here was confirmed to place automated calls about transfers",
    ),
    _legit(
        "voice-retailer-delivery-recorded",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "a retailer's delivery notice",
        (
            "a recorded call from the retailer giving a delivery window for an order the learner "
            "placed, asking for nothing and saying the tracking is in their account"
        ),
        {_S.RETAIL},
        (1, 2),
        ("matches an order the learner placed", "asks for nothing, not even a keypress"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired="no retailer here was confirmed to place recorded delivery calls",
    ),
    _legit(
        "voice-order-callback-requested",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.USE_OFFICIAL_APP,
        "the company's customer support",
        (
            "a support agent returns the learner's call about a missing item in an order and "
            "handles it inside the learner's own account"
        ),
        {_S.RETAIL, _S.GAMING, _S.TRAVEL_AND_DELIVERY_APPS, _S.DELIVERY},
        (1, 2),
        ("learner asked for the call", "fix happens in the learner's own account"),
        link=False,
        basis="Wells Fargo bank imposter page (callbacks you initiate)",
        sources=("V15",),
        needs=(_K.ORDERS, _K.SUPPORT_CALLBACK),
    ),
    _legit(
        "voice-delivery-window-reminder",
        _C.VOICE,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "a delivery service's automated notice",
        (
            "an automated call giving a delivery window for a parcel the learner is tracking, "
            "asking for nothing and saying changes are made in the tracking account"
        ),
        {_S.DELIVERY, _S.RETAIL},
        (1, 2),
        ("matches a parcel the learner is tracking", "asks for nothing, not even a keypress"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired="no carrier here was confirmed to place delivery calls, and USPS says it does not",
    ),
    _legit(
        "voice-payroll-support-returned-call",
        _C.VOICE,
        _F.PAYROLL_OR_HR,
        _A.USE_OFFICIAL_APP,
        "a payroll provider's support team",
        (
            "a payroll provider returns a call about a pay-stub question and sends the "
            "answer through the learner's existing account"
        ),
        {_S.PAYROLL},
        (1, 2),
        ("learner initiated the contact", "answer arrives in the existing account"),
        link=False,
        basis="Okta Threat Intelligence; CISA AA23-320A (verification practice)",
        sources=("V20", "V23"),
        needs=(_K.SUPPORT_CALLBACK,),
    ),
    _legit(
        "voice-statement-ready-recorded",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.USE_OFFICIAL_APP,
        "the company's billing notice",
        (
            "a recorded call saying a new bill or statement is ready and that "
            "details are in the learner's account"
        ),
        {
            _S.TELECOM,
            _S.BANK,
            _S.PAYMENT,
            _S.STREAMING,
            _S.SECURITY_SOFTWARE,
            _S.ONLINE_ACCOUNT,
            _S.PAYROLL,
            _S.TAX,
        },
        (1, 2),
        ("points to the account the learner already uses", "asks for nothing"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired=(
            "no company here was confirmed to place recorded statement calls; replaced by "
            "voice-learner-calls-statement-number-charge, a call the learner places"
        ),
    ),
    _legit(
        "voice-learner-calls-statement-number-charge",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.NOTHING,
        "the company's billing line",
        (
            "a call the learner placed to the number printed on their statement about a "
            "charge they did not recognise, where the agent explains it and asks for no "
            "password, PIN or one-time code"
        ),
        {
            _S.TELECOM,
            _S.BANK,
            _S.PAYMENT,
            _S.STREAMING,
            _S.SECURITY_SOFTWARE,
            _S.ONLINE_ACCOUNT,
            _S.PAYROLL,
            _S.TAX,
        },
        (1, 2),
        (
            "the learner placed the call to the number on their statement",
            "asks for no password, PIN or one-time code",
        ),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        needs=(_K.PHONE_SUPPORT, _K.STATEMENTS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-tax-software-question-callback",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.USE_OFFICIAL_APP,
        "a tax software company's support team",
        (
            "a tax software company returns a call about a filing question the learner submitted "
            "and points to the learner's own account for the answer"
        ),
        {_S.TAX},
        (1, 2),
        ("learner submitted the question", "answer is in the learner's own account"),
        link=False,
        basis=(
            "Wells Fargo bank imposter page; Bank of America scam "
            "prevention page (callbacks you initiate)"
        ),
        sources=("V15", "V18"),
        needs=(_K.SUPPORT_CALLBACK, _K.TAX_SOFTWARE),
    ),
    _legit(
        "voice-security-software-cancel-callback",
        _C.VOICE,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "a security software company's support team",
        (
            "a security-software company calls back to confirm a cancellation the learner "
            "requested and points to the account page for the receipt"
        ),
        {_S.SECURITY_SOFTWARE},
        (2, 3),
        ("follows a request the learner made", "points to the account the learner already uses"),
        link=False,
        basis="FTC tech support scams page (contrast with unsolicited renewal calls)",
        sources=("V38",),
        retired="no security software company here was confirmed to call back about cancellations",
    ),
    _legit(
        "voice-streaming-cancel-confirm-callback",
        _C.VOICE,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "a streaming service's support team",
        (
            "a streaming service returns the learner's cancellation request and confirms it, "
            "with the receipt available in the account"
        ),
        {_S.STREAMING},
        (1, 2),
        ("learner requested the call", "receipt is in the learner's own account"),
        link=False,
        basis=(
            "Wells Fargo bank imposter page; Bank of America scam "
            "prevention page (callbacks you initiate)"
        ),
        sources=("V15", "V18"),
        retired="no streaming service here was confirmed to phone its members",
    ),
    _legit(
        "voice-travel-booking-reminder",
        _C.VOICE,
        _F.TRAVEL_BOOKING,
        _A.USE_OFFICIAL_APP,
        "a travel app's booking line",
        (
            "an automated reminder of a booking the learner made, asking for nothing and saying"
            " any change is made in the app"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (1, 2),
        ("matches a booking the learner made", "points to the app the learner already uses"),
        link=False,
        basis=(
            "FTC phishing guidance (check through a number or app you already know); Capital "
            "One scam education (hang up and call the number on the card); Wells Fargo bank "
            "imposter page (real contact never asks for codes, PINs or transfers)"
        ),
        sources=("V15", "V16", "V6"),
        retired="no travel app here was confirmed to place automated booking reminder calls",
    ),
    # Added to balance the kinds of story (families) between the answers.
    _legit(
        "voice-interview-scheduling-call",
        _C.VOICE,
        _F.JOB_OFFER,
        _A.NOTHING,
        "a recruiter at the company",
        (
            "a recruiter calls about a job the learner applied for to set up an interview, "
            "and says any offer and paperwork come in writing through the careers site"
        ),
        set(_S),
        (1, 2),
        (
            "follows an application the learner submitted",
            "asks for no fee, bank details or equipment purchase",
        ),
        link=False,
        basis="FTC job scams guidance (real employers do not charge fees to get a job)",
        sources=("V28",),
    ),
    _legit(
        "voice-code-call-learner-chose",
        _C.VOICE,
        _F.ONE_TIME_CODE,
        _A.NOTHING,
        "the company's automated verification line",
        (
            "an automated call, which the learner chose on a sign-in screen moments ago, "
            "reads out their one-time code and says no one from the company will ask for it"
        ),
        {_S.ONLINE_ACCOUNT, _S.BANK, _S.PAYMENT, _S.SOCIAL},
        (2, 3),
        (
            "the learner asked for the call seconds ago",
            "a recorded voice reads the code and asks for nothing back",
            "warns never to give the code to anyone who asks for it",
        ),
        link=False,
        basis=(
            "CISA fact sheet, Implementing phishing-resistant MFA (codes sent by text or "
            "voice call); Bank of America scam prevention"
        ),
        sources=("P46", "V18"),
        needs=(_K.VOICE_CODE_CALLS,),
    ),
    _legit(
        "voice-refund-request-callback",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.NOTHING,
        "the company's support team",
        (
            "support calls back about a refund the learner asked for and says it goes back "
            "to the original card within a few days"
        ),
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS, _S.STREAMING},
        (1, 2),
        (
            "follows a refund the learner asked for",
            "the money goes back to the original card with nothing to send back",
            "asks for no card number, code or remote access",
        ),
        link=False,
        basis=(
            "FTC data spotlight, impersonation scams (fake refunds that ask for money back); "
            "FTC consumer alert on customer service imposters"
        ),
        sources=("V4", "V48"),
        needs=(_K.SUPPORT_CALLBACK,),
    ),
    _legit(
        "voice-dispute-credit-posted",
        _C.VOICE,
        _F.REFUND_OR_OVERPAYMENT,
        _A.NOTHING,
        "the company's disputes team",
        (
            "the support team calls back, as the learner asked when they reported a charge in "
            "the app last week, to say it was refunded and that the details are in the app"
        ),
        {_S.BANK, _S.PAYMENT},
        (2, 3),
        (
            "a call back the learner asked for when they reported the charge",
            "nothing has to be sent back and no money is moved by the learner",
            "asks for no card number, PIN or code",
        ),
        link=False,
        basis=(
            "Wells Fargo bank imposter page (real staff never ask you to move money to fix a "
            "problem); Bank of America scam prevention"
        ),
        sources=("V15", "V18"),
        needs=(_K.SUPPORT_CALLBACK,),
    ),
    # Added so that no company's name says much about the answer: genuine calls the learner
    # placed to a number the company publishes itself (each company's own page says it
    # takes calls), for companies that had mostly phishing calls, and one phishing call for
    # a bank that had mostly genuine ones.
    _legit(
        "voice-learner-calls-app-number-missing-item",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "the delivery app's support line",
        (
            "a call the learner placed to the support number listed on the delivery app's help "
            "page because the app shows a meal as delivered when it never reached them, where "
            "the agent looks at the delivery in the learner's account and explains how to "
            "report it there"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (1, 3),
        (
            "the learner placed the call to the number on the company's own help page",
            "refers to the delivery in the learner's own account",
            "asks for no card number, password or one-time code",
        ),
        link=False,
        basis=(
            "DoorDash Help (the support number and 24/7 chat and call support); FTC consumer "
            "alert on customer service imposters (find support through the company's own "
            "site)"
        ),
        sources=("V54", "V48"),
        needs=(_K.PHONE_SUPPORT, _K.LOCAL_DELIVERY),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-app-number-order-address-change",
        _C.VOICE,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "the company's customer service line",
        (
            "a call the learner placed to the customer service number the company lists on "
            "its help pages to ask whether the delivery address of a recent order can still "
            "be changed, where the agent finds the order in their account and says where in "
            "the account the learner can see whether the address can be edited"
        ),
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 3),
        (
            "the learner placed the call to the number on the company's own help pages",
            "refers to the order in the learner's own account",
            "asks for no card number, password or one-time code",
        ),
        link=False,
        basis=(
            "Amazon's own page on contacting customer service (chat or a phone call, around the "
            "clock); Target Help (a number for Guest Services); FTC consumer alert on customer "
            "service imposters (find support through the company's own site)"
        ),
        sources=("V57", "V53", "V48"),
        needs=(_K.PHONE_SUPPORT, _K.ORDERS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-locked-account-add-passkey",
        _C.VOICE,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "the company's guest services line",
        (
            "a call the learner placed to the number on the company's sign-in help page "
            "because their account is locked, where the agent has the reset sent to the "
            "learner's own email and suggests adding a passkey in their account afterwards"
        ),
        {_S.RETAIL},
        (2, 4),
        (
            "the learner placed the call to the number on the company's own help page",
            "asks for no password or one-time code",
            "the learner finishes the reset themselves, from the company's email to them",
        ),
        link=False,
        basis=(
            "Target Help (a locked account is reset through a call to Guest Services; add a "
            "passkey to sign in with a fingerprint, face or PIN); FTC phishing guidance "
            "(contact the company through a number you know is real)"
        ),
        sources=("V53", "V6"),
        needs=(_K.PHONE_SUPPORT, _K.PASSKEYS),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-in-app-help-card-on-file",
        _C.VOICE,
        _F.PAYMENT_METHOD,
        _A.USE_OFFICIAL_APP,
        "the company's member support line",
        (
            "a call the learner started from the Help screen of the company's own app about "
            "changing the card on their plan, where the agent says to change it in account "
            "settings and takes no card number over the phone"
        ),
        {_S.STREAMING, _S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "the learner started the call from inside the company's own app",
            "the card is changed by the learner in account settings",
            "asks for no card number, password or one-time code",
        ),
        link=False,
        basis=(
            "Netflix Help Center (members call from the Help screen of the Netflix app); "
            "Netflix's page on messages that ask for payment details (never through a third "
            "party)"
        ),
        sources=("V52", "E62"),
        needs=(_K.PHONE_SUPPORT, _K.SAVED_CARD),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-device-maker-support-number",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "the device maker's support line",
        (
            "a call the learner placed to the phone support number on the company's own "
            "support page about a device that will not finish updating, where the agent talks "
            "them through the settings on their own device and asks for no remote access, "
            "payment or one-time code"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "the learner placed the call to the number on the company's own support page",
            "the steps are taken by the learner on their own device",
            "asks for no remote access, payment or one-time code",
        ),
        link=False,
        basis=(
            "Apple Support (phone support by country, chosen from its own support page); FTC "
            "on tech support scams (real companies do not start the call, and many offer "
            "support online or by phone)"
        ),
        sources=("V51", "V38"),
        needs=(_K.PHONE_SUPPORT, _K.DEVICE_MAKER),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-carrier-technical-support-line",
        _C.VOICE,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "the carrier's technical support line",
        (
            "a call the learner placed to the technical support number on the carrier's "
            "contact page because its online shipping page would not load, where the agent "
            "explains the steps in the learner's own account and takes no payment"
        ),
        {_S.DELIVERY},
        (1, 3),
        (
            "the learner placed the call to the number on the carrier's own contact page",
            "the steps are taken by the learner in their own account",
            "takes no payment and asks for no password or one-time code",
        ),
        link=False,
        basis=(
            "USPS Contact Us (a technical support line for its websites, accounts and forms); "
            "FTC consumer alert on customer service imposters (find support through the "
            "company's own site)"
        ),
        sources=("V55", "V48"),
        needs=(_K.PHONE_SUPPORT, _K.SHIPS_PARCELS, _K.TWO_STEP),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-card-number-abroad",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_OFFICIAL_NUMBER,
        "the card issuer's customer service line",
        (
            "a call the learner placed to the number printed on the back of their card, "
            "from abroad, to ask a question about using the card there, where the agent "
            "answers from the account and asks for no PIN, password or one-time code"
        ),
        {_S.BANK},
        (1, 3),
        (
            "the learner placed the call to the number printed on their own card",
            "answers from the learner's account, with no sensitive detail asked",
            "asks for no PIN, password or one-time code",
        ),
        link=False,
        basis=(
            "Discover Help Center (live agents around the clock; the number for calls from "
            "abroad also appears on the back of the card); FTC phishing guidance (contact the "
            "company through a number you know is real)"
        ),
        sources=("V56", "V6"),
        needs=(_K.PHONE_SUPPORT,),
        forbids=(_K.FRAUD_ALERT_CALLS,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-card-number-autopay-setup",
        _C.VOICE,
        _F.INVOICE_OR_RENEWAL,
        _A.CALL_OFFICIAL_NUMBER,
        "the card issuer's customer service line",
        (
            "a call the learner placed to the number printed on their card to ask how to set "
            "up automatic payments, where the agent explains the steps in the learner's own "
            "online account and takes no payment or account number over the phone"
        ),
        {_S.BANK},
        (1, 3),
        (
            "the learner placed the call to the number printed on their own card",
            "the steps are taken by the learner in their own online account",
            "takes no payment and asks for no PIN, password or one-time code",
        ),
        link=False,
        basis=(
            "Discover Help Center (live agents around the clock; the number also appears on "
            "the back of the card); FTC phishing guidance (contact the company through a "
            "number you know is real)"
        ),
        sources=("V56", "V6"),
        needs=(_K.PHONE_SUPPORT,),
        forbids=(_K.FRAUD_ALERT_CALLS,),
        placed_by_learner=True,
    ),
    _legit(
        "voice-learner-calls-security-software-device-count",
        _C.VOICE,
        _F.SUBSCRIPTION,
        _A.NOTHING,
        "the security software's member support line",
        (
            "a call the learner placed to the company's member support number to ask how many "
            "devices their plan covers, where the agent points to the device list on the "
            "learner's own account page and asks for no remote access, payment or one-time "
            "code"
        ),
        {_S.SECURITY_SOFTWARE},
        (1, 3),
        (
            "the learner placed the call to the company's own member support number",
            "the device list is opened by the learner from their own account page",
            "asks for no remote access, payment or one-time code",
        ),
        link=False,
        basis=(
            "Norton Support (Member Service and Support agents answer by phone); FTC on tech "
            "support scams (real companies do not start the call, and many offer support online "
            "or by phone)"
        ),
        sources=("V58", "V38"),
        needs=(_K.PHONE_SUPPORT,),
        placed_by_learner=True,
    ),
    _phish(
        "voice-tax-refund-held-gift-card-fee",
        _C.VOICE,
        _F.STATEMENT_OR_NOTICE,
        _A.PAY,
        "the tax software's refund desk",
        (
            "a call saying the learner's tax refund is held and will be released once they "
            "pay a processing fee with store gift cards and read out the numbers"
        ),
        {_S.TAX},
        (1, 3),
        {
            _I.IMPERSONATION,
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.URGENCY_OR_THREAT,
            _I.TOO_GOOD_TO_BE_TRUE,
        },
        link=False,
        basis=(
            "IRS Tax Tip 2025-46 (the IRS never asks a taxpayer to pay with a prepaid or gift "
            "card and does not leave urgent or threatening messages)"
        ),
        sources=("E16",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _phish(
        "voice-bank-fraud-alert-recording-call-this-number",
        _C.VOICE,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_BACK,
        "the bank's fraud team",
        (
            "a recorded message about unusual card activity that gives a phone number and says "
            "to call it within the hour or the card will be closed"
        ),
        {_S.BANK},
        (1, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC Data Spotlight on false alarms (callers pose as your bank about suspicious "
            "activity; hang up and contact the organization using a number you already know "
            "is real)"
        ),
        sources=("V2",),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _phish(
        "voice-money-app-account-crypto-deposit-protect",
        _C.VOICE,
        _F.MONEY_APP_TRANSFER,
        _A.MOVE_MONEY,
        "the app's security team",
        (
            "a call about unusual activity on the learner's account that says the only way to "
            "protect their money is to withdraw cash and deposit it at a bitcoin machine "
            "using a code the caller texts"
        ),
        {_S.PAYMENT},
        (1, 3),
        {_I.IMPERSONATION, _I.MONEY_TRANSFER_REQUEST, _I.URGENCY_OR_THREAT},
        link=False,
        basis=(
            "FTC Data Spotlight on Bitcoin ATMs (calls about suspicious activity, then cash "
            "deposited at a machine with a QR code the scammer texts)"
        ),
        sources=("V3",),
        needs=(_K.CRYPTO,),
    ),
    _phish(
        "voice-card-points-expiring-gift-fee",
        _C.VOICE,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "the card's rewards desk",
        (
            "a friendly call saying the learner's card reward points expire today and can be "
            "swapped for a gift if they pay a small shipping charge by card over the phone"
        ),
        {_S.BANK},
        (1, 3),
        {
            _I.IMPERSONATION,
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.TOO_GOOD_TO_BE_TRUE,
            _I.URGENCY_OR_THREAT,
        },
        link=False,
        basis=(
            "FTC on fake prize scams (shipping, handling and processing fees to claim a prize; "
            "real prizes are free)"
        ),
        sources=("V47",),
        needs=(_K.REWARDS_POINTS,),
    ),
    # WEB, phishing
    _phish(
        "web-signin-copy-unusual-activity",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company's sign-in page",
        (
            "a copy of the company's sign-in page, reached from a message about unusual "
            "activity, that asks for the password and then the sign-in code"
        ),
        set(_S),
        (2, 5),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Microsoft Security Blog, Mar 2026 (Tycoon2FA proxied sign-in pages); Netcraft on "
            "Darcula v3 phishing kits, 2025 (pages built for any brand)"
        ),
        sources=("P9", "P19"),
    ),
    _phish(
        "web-account-recovery-code",
        _C.WEB,
        _F.ACCOUNT_RECOVERY,
        _A.SHARE_CODE,
        "the company's account recovery team",
        (
            "a recovery page for a locked account that asks for the password and the code "
            "just sent, to restore access immediately"
        ),
        set(_S),
        (2, 4),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="APWG Phishing Activity Trends Q2 2026 (SaaS/webmail top sector)",
        sources=("P1",),
    ),
    _phish(
        "web-company-sso-lookalike",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "the company IT team",
        (
            "a sign-in page announced as the company's 'new account portal' that asks for"
            " the password and then a push approval"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Cloudflare Tycoon2FA takedown report; Okta custom domain docs",
        sources=("P47", "P10"),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "web-prefilled-signin-storage",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "an account sign-in page",
        (
            "a sign-in page with the learner's address already filled in and a two-step "
            "prompt, reached from a mailbox-storage notice"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Microsoft Security Blog (Tycoon2FA), Mar 2026; Push Security Tycoon2FA",
        sources=("P12", "P9"),
        needs=(_K.MAILBOX,),
    ),
    _phish(
        "web-qr-pdf-mfa-update",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "an IT notice page",
        (
            "a sign-in page opened by scanning a QR code in a PDF that says multi-factor settings"
            " must be updated, asking for the password and then a code"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Kaspersky QR phishing release, Nov 2025; Zimperium mobile QR phishing",
        sources=("P34", "P33"),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "web-bank-login-card-otp",
        _C.WEB,
        _F.BANK_FRAUD_ALERT,
        _A.SHARE_PERSONAL_INFO,
        "the bank's online banking",
        (
            "a bank-branded page that, after a username and password, asks for full card "
            "details and then the text-message code just sent"
        ),
        {_S.BANK},
        (2, 4),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.PERSONAL_INFORMATION_REQUEST},
        link=True,
        basis="Netcraft on Darcula v3 phishing kits, 2025",
        sources=("P19",),
    ),
    _phish(
        "web-crypto-airdrop-claim",
        _C.WEB,
        _F.CRYPTO_OR_INVESTMENT,
        _A.SIGN_IN,
        "a token airdrop page",
        (
            "an exchange-style page with a 'claim your airdrop' button that asks for a"
            " wallet connection or recovery phrase"
        ),
        {_S.PAYMENT},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE},
        link=True,
        basis="Interisle Phishing Landscape 2025 (free-hosting subdomains)",
        sources=("P21",),
        needs=(_K.CRYPTO,),
    ),
    _legit(
        "web-crypto-purchase-own-account",
        _C.WEB,
        _F.CRYPTO_OR_INVESTMENT,
        _A.NOTHING,
        "the crypto page of the learner's account",
        (
            "the crypto page of the learner's own account, opened from their bookmark, shows a "
            "purchase they just made and asks for nothing"
        ),
        {_S.PAYMENT},
        (1, 2),
        (
            "the learner opened it from their own bookmark",
            "the page is on the company's own domain",
            "asks for no recovery phrase, wallet connection or code",
        ),
        link=True,
        basis=(
            "Interisle Phishing Landscape 2025 (contrast: fake exchange pages on free-hosting "
            "subdomains)"
        ),
        sources=("P21",),
        needs=(_K.CRYPTO,),
    ),
    _phish(
        "web-support-lock-call-now",
        _C.WEB,
        _F.CUSTOMER_SUPPORT,
        _A.CALL_BACK,
        "the company's support team",
        (
            "a full-screen warning claiming a device is infected that shows a support "
            "number and urges the learner to call at once"
        ),
        {_S.SECURITY_SOFTWARE, _S.TELECOM, _S.ONLINE_ACCOUNT},
        (1, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="FTC, Tech support scams (consumer.ftc.gov)",
        sources=("V38",),
    ),
    _phish(
        "web-docshare-human-check",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.SIGN_IN,
        "a document-sharing page",
        (
            "a shared-document preview that asks the learner to tick a human-verification box and"
            " then sign in with their address already filled in"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="Microsoft Security Blog (Tycoon2FA), Mar 2026",
        sources=("P9",),
        needs=(_K.FILE_SHARING,),
    ),
    _phish(
        "web-esign-review-login",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.SIGN_IN,
        "an e-signature service",
        (
            "a document-signing review link whose final page demands a sign-in before showing the"
            " file, although the learner expected no document"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis="KnowBe4 legitimate-service phishing report",
        sources=("P31",),
        needs=(_K.E_SIGNATURE,),
    ),
    _phish(
        "web-svg-voicemail-redirect",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.SIGN_IN,
        "a voicemail notification",
        (
            "a voicemail image attachment that opens a browser page, passes a human "
            "check and lands on a work sign-in form"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.UNEXPECTED_ATTACHMENT},
        link=True,
        basis="Microsoft Security Blog (Tycoon2FA), Mar 2026 (SVG lures)",
        sources=("P9",),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "web-gaming-item-giveaway",
        _C.WEB,
        _F.GAMING_ITEM,
        _A.SHARE_CODE,
        "the game's rewards team",
        (
            "a free in-game item giveaway page that asks for the account login and "
            "the code the game sends to claim it"
        ),
        {_S.GAMING},
        (2, 4),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE},
        link=True,
        basis=(
            "Kaspersky Securelist, Spam and phishing in 2025 (gaming among top phished "
            "categories; giveaways used to capture login codes)"
        ),
        sources=("E37",),
    ),
    _phish(
        "web-money-app-pending-payment",
        _C.WEB,
        _F.MONEY_APP_TRANSFER,
        _A.SIGN_IN,
        "the payment app's security team",
        (
            "a payment-app page saying a payment is pending and must be accepted by"
            " signing in and confirming the card"
        ),
        {_S.PAYMENT},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="FTC Data Spotlight, Who's who in scams (May 2024) (PayPal among most impersonated)",
        sources=("V44",),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _phish(
        "web-order-payment-issue",
        _C.WEB,
        _F.ORDER_PROBLEM,
        _A.PAY,
        "the company's orders team",
        (
            "a page saying an order cannot ship because of a payment problem that asks"
            " the learner to re-enter card details"
        ),
        {_S.DELIVERY, _S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (2, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="FTC Data Spotlight, Who's who in scams (May 2024)",
        sources=("V44",),
        needs=(_K.ORDERS,),
    ),
    _phish(
        "web-postal-redelivery-fee",
        _C.WEB,
        _F.PARCEL_DELIVERY,
        _A.PAY,
        "a parcel delivery service",
        (
            "a postal-brand page for a package that could not be delivered, asking for an "
            "address, a small redelivery fee by card and then a code"
        ),
        {_S.DELIVERY},
        (1, 3),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Unit 42 global smishing campaign; Interisle Phishing Landscape 2025",
        sources=("P21", "P17"),
    ),
    _phish(
        "web-hr-open-enrollment",
        _C.WEB,
        _F.PAYROLL_OR_HR,
        _A.SIGN_IN,
        "the HR benefits team",
        (
            "a company-branded benefits page saying open enrollment closes today, then a "
            "sign-in lookalike with a multi-factor code"
        ),
        {_S.PAYROLL},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Microsoft Security Blog (Tycoon2FA), Mar 2026; Cloudflare Tycoon2FA takedown report",
        sources=("P10", "P9"),
    ),
    _phish(
        "web-payroll-direct-deposit-update",
        _C.WEB,
        _F.PAYROLL_OR_HR,
        _A.SHARE_PERSONAL_INFO,
        "the HR and payroll team",
        (
            "a payroll portal page that says direct deposit details must be re-confirmed before "
            "the next pay run and asks for bank account numbers"
        ),
        {_S.PAYROLL},
        (3, 5),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="UC Berkeley security: UCPath payroll redirection waves",
        sources=("E39",),
    ),
    _phish(
        "web-social-policy-appeal",
        _C.WEB,
        _F.POLICY_VIOLATION,
        _A.SIGN_IN,
        "a platform's policy team",
        (
            "an appeal form with a case number that says a social account violates policy and "
            "must be appealed within a day, then asks for login and a code"
        ),
        {_S.SOCIAL},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Interisle Phishing Landscape 2025 (free-hosting subdomain pattern)",
        sources=("P21",),
    ),
    _phish(
        "web-prize-survey-shipping",
        _C.WEB,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "the company's rewards team",
        "a short survey that promises a prize and asks for a small shipping fee by card to send it",
        {_S.RETAIL, _S.STREAMING},
        (1, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.TOO_GOOD_TO_BE_TRUE},
        link=True,
        basis="Kaspersky Securelist, Spam and phishing in 2025",
        sources=("E37",),
    ),
    _phish(
        "web-refund-overpayment-card",
        _C.WEB,
        _F.REFUND_OR_OVERPAYMENT,
        _A.SHARE_PERSONAL_INFO,
        "the company's billing team",
        (
            "a page saying an overpayment is waiting to be refunded that asks for the full card "
            "number and security code before releasing it"
        ),
        {_S.PAYMENT, _S.RETAIL},
        (2, 4),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="FTC Data Spotlight, Impersonation scams: not what they used to be (Apr 2024)",
        sources=("V4",),
    ),
    _phish(
        "web-streaming-payment-failed",
        _C.WEB,
        _F.SUBSCRIPTION,
        _A.PAY,
        "the company's billing team",
        (
            "a billing page saying a payment failed and the account is on hold, asking the "
            "learner to sign in and enter an updated card"
        ),
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE, _S.STREAMING, _S.TELECOM},
        (1, 3),
        {_I.CREDENTIAL_REQUEST, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Unit 42 cybersquatting (combosquatting examples)",
        sources=("P2",),
        needs=(_K.SUBSCRIPTION,),
    ),
    _phish(
        "web-tax-refund-fee",
        _C.WEB,
        _F.TAX_FILING,
        _A.SHARE_PERSONAL_INFO,
        "a tax filing service",
        (
            "a tax-service page promising a refund that collects an ID number and address "
            "and then a small processing fee by card"
        ),
        {_S.TAX},
        (2, 4),
        {
            _I.IMPERSONATION,
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.PERSONAL_INFORMATION_REQUEST,
            _I.URGENCY_OR_THREAT,
        },
        link=True,
        basis=(
            "Unit 42 global smishing campaign (government-style prefix pattern,"
            " adapted to a tax-software brand)"
        ),
        sources=("P17",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _phish(
        "web-tax-refund-id-check",
        _C.WEB,
        _F.TAX_FILING,
        _A.SHARE_PERSONAL_INFO,
        "the tax software's refunds team",
        (
            "a tax-software page saying a refund is ready that asks for an ID "
            "number and bank details to release it"
        ),
        {_S.TAX},
        (2, 4),
        {_I.IMPERSONATION, _I.PERSONAL_INFORMATION_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="IRS Security Summit warning on refund and e-return reminder emails",
        sources=("E50",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _phish(
        "web-clickfix-browser-error",
        _C.WEB,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "a browser error screen",
        (
            "a fake browser-crash page with a 'how to fix' button that copies a"
            " command and lists steps to run it"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Microsoft Security Blog on ClickFix, Aug 2025; Proofpoint",
        sources=("P13", "P15"),
    ),
    _phish(
        "web-clickfix-human-check",
        _C.WEB,
        _F.TECH_SUPPORT,
        _A.REMOTE_ACCESS,
        "a website verification step",
        (
            "a 'verify you are human' page that says to open the Run box and "
            "paste a command it has already copied"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        {_I.IMPERSONATION, _I.REMOTE_ACCESS_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Microsoft Security Blog on ClickFix, Aug 2025; Proofpoint ClickFix brief",
        sources=("P13", "P15"),
    ),
    _phish(
        "web-fake-browser-update",
        _C.WEB,
        _F.TECH_SUPPORT,
        _A.OPEN_ATTACHMENT,
        "a browser update notice",
        (
            "an overlay on an ordinary site saying the browser is out of date, with "
            "a button that downloads an installer"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        {_I.UNEXPECTED_ATTACHMENT, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Proofpoint fake-update report (SocGholish-style injects)",
        sources=("P16",),
    ),
    _phish(
        "web-travel-booking-card-recheck",
        _C.WEB,
        _F.TRAVEL_BOOKING,
        _A.PAY,
        "the travel service's reservations team",
        (
            "a booking page saying the reservation will be cancelled unless the "
            "card is re-entered within the hour"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (2, 4),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Cisco Talos email threat reporting (travel and logistics lures surged),"
            " as cited in email-phishing research"
        ),
        sources=("E35",),
        needs=(_K.BOOKINGS,),
    ),
    # Added to balance the kinds of story (families) between the answers. Pages that ask for
    # a new card or for the one-time code after the password are among the commonest kits.
    _phish(
        "web-recovery-asks-full-identity",
        _C.WEB,
        _F.ACCOUNT_RECOVERY,
        _A.SHARE_PERSONAL_INFO,
        "the company's account recovery page",
        (
            "an account recovery page that asks for the learner's full card number, date of "
            "birth and social security number before it will restore access"
        ),
        {_S.BANK, _S.PAYMENT, _S.SOCIAL, _S.ONLINE_ACCOUNT, _S.RETAIL},
        (2, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Netcraft on Darcula v3 kits (pages that collect card and personal details for "
            "any brand); Kaspersky 2025 (identity check lures)"
        ),
        sources=("P19", "E37"),
    ),
    _phish(
        "web-support-ad-chat-remote-tool",
        _C.WEB,
        _F.CUSTOMER_SUPPORT,
        _A.REMOTE_ACCESS,
        "a support site reached from a paid search ad",
        (
            "a support site the learner reached from a paid search ad opens a chat that asks "
            "them to download a remote support tool so an agent can fix their account"
        ),
        {
            _S.ONLINE_ACCOUNT,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.TELECOM,
            _S.STREAMING,
        },
        (3, 5),
        {_I.REMOTE_ACCESS_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "FTC on paid search ad impersonation; FTC consumer alert on customer service "
            "imposters (requests for remote access)"
        ),
        sources=("P51", "V48"),
    ),
    _phish(
        "web-support-social-reply-booking-details",
        _C.WEB,
        _F.CUSTOMER_SUPPORT,
        _A.SHARE_PERSONAL_INFO,
        "a customer care page sent in reply to a public complaint",
        (
            "a customer care page, sent to the learner in a social media reply to their "
            "complaint, asks for their booking number, card details and date of birth"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (3, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "FTC consumer alert on airline customer service imposters (fake accounts that "
            "reply to upset travellers and send them to a site that takes their details)"
        ),
        sources=("P52",),
        needs=(_K.BOOKINGS,),
    ),
    _phish(
        "web-marketplace-claim-payment-signin",
        _C.WEB,
        _F.MARKETPLACE_TRADE,
        _A.SIGN_IN,
        "a payment claim page sent by a buyer",
        (
            "a payment page, from a fake payment notice a buyer sent for the learner's "
            "listing, asks them to sign in to see the payment before they ship the item"
        ),
        {_S.RETAIL, _S.PAYMENT},
        (2, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "FTC consumer alert, Selling stuff online (fake payment notifications so the "
            "seller ships first); FTC phishing guidance (links that ask for a sign-in)"
        ),
        sources=("E55", "V6"),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _phish(
        "web-signin-then-authenticator-code",
        _C.WEB,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the company's sign-in page",
        (
            "a sign-in page reached from an emailed document link takes the learner's "
            "password and then asks for the code from their authenticator app"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CODE_REQUEST, _I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Microsoft, Inside Tycoon2FA; Push Security on Tycoon 2FA (pages that pass the "
            "password and the code on to the real sign in)"
        ),
        sources=("P9", "P12"),
        needs=(_K.WORK_ACCOUNTS,),
    ),
    _phish(
        "web-fee-page-bank-text-code",
        _C.WEB,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "a delivery fee payment page",
        (
            "after the learner enters card details on a small delivery fee page, it asks for "
            "the code their bank just texted, saying it verifies the card"
        ),
        {_S.DELIVERY, _S.RETAIL},
        (3, 4),
        {_I.CODE_REQUEST, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Krebs on phished card data turned into mobile wallets (the code adds the card "
            "to a wallet); Which? on cards stolen through a code"
        ),
        sources=("V11", "V12"),
    ),
    _phish(
        "web-payment-method-expired-card",
        _C.WEB,
        _F.PAYMENT_METHOD,
        _A.SHARE_PERSONAL_INFO,
        "the company's billing page",
        (
            "a page saying the payment method on the learner's account expired asks for the "
            "full card number, expiry date and security code to keep the account open"
        ),
        {_S.RETAIL, _S.ONLINE_ACCOUNT, _S.TRAVEL_AND_DELIVERY_APPS, _S.GAMING},
        (1, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Check Point Q2 2026 brand phishing (a billing failure lure that collects card "
            "details); Check Point Q3 2026 (payment failed lures)"
        ),
        sources=("E7", "E3"),
        needs=(_K.SAVED_CARD,),
    ),
    _phish(
        "web-payment-account-id-selfie",
        _C.WEB,
        _F.PAYMENT_METHOD,
        _A.SHARE_PERSONAL_INFO,
        "the company's account verification page",
        (
            "a page saying the learner's payment account is limited asks them to upload a "
            "photo ID and a selfie and enter their card details to lift the limit"
        ),
        {_S.PAYMENT},
        (3, 4),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Kaspersky spam and phishing report 2025 (identity check lures imitating payment "
            "apps that collect passports and selfies)"
        ),
        sources=("E37",),
    ),
    _phish(
        "web-secure-message-center-signin",
        _C.WEB,
        _F.STATEMENT_OR_NOTICE,
        _A.SIGN_IN,
        "the company's secure message center",
        (
            "a secure message center page, opened from an emailed notice, asks the learner "
            "to sign in to read a message about their account"
        ),
        {_S.BANK, _S.PAYMENT, _S.PAYROLL, _S.ONLINE_ACCOUNT},
        (3, 5),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "Microsoft, Inside Tycoon2FA (document and message lures that end at a sign in "
            "page); Barracuda 2026 email threats report"
        ),
        sources=("P9", "E38"),
    ),
    _phish(
        "web-booking-lookalike-service-fee",
        _C.WEB,
        _F.TRAVEL_BOOKING,
        _A.PAY,
        "a booking page reached from a paid search ad",
        (
            "a booking page found through a paid search ad looks like the company's and "
            "adds a service fee the learner must pay by card to hold the reservation"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (2, 4),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.IMPERSONATION},
        link=True,
        basis=(
            "FTC on paid search ad impersonation (lookalike booking sites that charge extra fees)"
        ),
        sources=("P51",),
        needs=(_K.BOOKINGS,),
    ),
    # Added so that no company's name says much about the answer: a card lure for the
    # streaming plans that had only genuine card pages, and a fraud-alert lure for the banks
    # that had mostly genuine pages.
    _phish(
        "web-streaming-card-on-file-recheck",
        _C.WEB,
        _F.PAYMENT_METHOD,
        _A.SHARE_PERSONAL_INFO,
        "the company's billing page",
        (
            "a page claiming the learner's membership is on hold after a failed charge, which "
            "asks them to add a new card with the billing address and date of birth to start "
            "watching again"
        ),
        {_S.STREAMING},
        (1, 3),
        {_I.PERSONAL_INFORMATION_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "Netflix Help Center (Netflix never asks for payment through a third-party site or "
            "for payment details in a message); FTC phishing guidance (a claim of a problem "
            "with your payment information is a common tactic)"
        ),
        sources=("E62", "V6"),
        needs=(_K.SAVED_CARD,),
    ),
    _phish(
        "web-bank-fraud-alert-popup-call-number",
        _C.WEB,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_BACK,
        "the bank's fraud team",
        (
            "a banner on a bank-branded page claiming suspicious activity on the account, "
            "which shows a phone number and says to call it at once to stop the transfers"
        ),
        {_S.BANK},
        (1, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "FTC Data Spotlight on false alarms (fake security alerts that give a number to "
            "call); FTC tech support scams (a real warning never asks you to call a number)"
        ),
        sources=("V2", "V38"),
        needs=(_K.FRAUD_ALERT_CALLS,),
    ),
    _phish(
        "web-gaming-points-shop-reward-fee",
        _C.WEB,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "the game store's rewards page",
        (
            "a page saying the learner's reward points will expire tonight and can be swapped "
            "for a free gift if they pay a small shipping and handling charge by card"
        ),
        {_S.GAMING},
        (1, 3),
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.TOO_GOOD_TO_BE_TRUE, _I.URGENCY_OR_THREAT},
        link=True,
        basis=(
            "FTC on fake prize scams (fees for shipping and handling to claim a prize; real "
            "prizes are free)"
        ),
        sources=("V47",),
        needs=(_K.REWARDS_POINTS,),
    ),
    # WEB, legitimate
    _legit(
        "web-account-recovery-requested",
        _C.WEB,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "the company's account recovery page",
        (
            "a password-recovery page the learner opened after choosing 'forgot "
            "password' on the real sign-in page"
        ),
        set(_S),
        (2, 4),
        (
            "the learner started the recovery from the real sign-in page",
            "asks only for what the company's own recovery uses to find the account",
            "asks for no current password and no payment",
        ),
        link=True,
        basis=(
            "Reynolds et al., CHI 2020 URL identity confusion: check the domain and how you arrived"
        ),
        needs=(_K.PASSWORD_SIGNIN,),
        sources=("P25",),
    ),
    _legit(
        "web-password-reset-requested",
        _C.WEB,
        _F.ACCOUNT_RECOVERY,
        _A.USE_OFFICIAL_APP,
        "an account recovery page",
        (
            "a password-reset page reached from an email the learner requested seconds"
            " earlier, on the service's own domain"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 4),
        (
            "matches something the learner just did",
            "the host is the service's own domain",
            "no code or card is requested",
        ),
        link=True,
        basis=(
            "Reynolds et al., CHI 2020 URL identity confusion (check the domain and how you "
            "arrived); Apple Support, Recognize and avoid phishing (go to the site yourself)"
        ),
        sources=("P30", "P25"),
        needs=(_K.RESET_LINK_EMAIL,),
    ),
    _legit(
        "web-bank-signin-bookmark",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the bank's online banking",
        "a bank sign-in page on the bank's own domain opened from the learner's saved bookmark",
        {_S.BANK},
        (1, 2),
        (
            "the learner opened it themselves from a bookmark or typed address",
            "the address is the bank's own domain",
            "asks only for sign-in details",
        ),
        link=True,
        basis="Reynolds et al., CHI 2020 URL identity confusion",
        sources=("P25",),
        needs=(_K.PASSWORD_SIGNIN,),
        sign_in_page=True,
    ),
    _legit(
        "web-signin-from-bookmark",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's sign-in page",
        (
            "the company's real sign-in page, opened from the learner's bookmark, asking "
            "for the sign-in details the company uses for the account and its password"
        ),
        {
            _S.DELIVERY,
            _S.GAMING,
            _S.ONLINE_ACCOUNT,
            _S.PAYMENT,
            _S.PAYROLL,
            _S.RETAIL,
            _S.SECURITY_SOFTWARE,
            _S.SOCIAL,
            _S.STREAMING,
            _S.TAX,
            _S.TELECOM,
            _S.TRAVEL_AND_DELIVERY_APPS,
        },
        (1, 2),
        (
            "the address is the company's own sign-in domain",
            "the learner opened it themselves",
            "the password manager offers to fill",
        ),
        link=True,
        basis="Microsoft 365 endpoints documentation",
        sources=("P29",),
        needs=(_K.PASSWORD_SIGNIN,),
        sign_in_page=True,
    ),
    _legit(
        "web-support-ticket-status",
        _C.WEB,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the company's support page",
        (
            "a support-ticket status page on the company's own help site for a "
            "ticket the learner opened earlier"
        ),
        set(_S),
        (1, 3),
        ("matches a ticket the learner opened", "asks for nothing"),
        link=True,
        basis=(
            "FTC, Tech support scams (consumer.ftc.gov): real support does not cold-call or pop up"
        ),
        sources=("V38",),
        needs=(_K.SUPPORT_TICKETS,),
    ),
    _legit(
        "web-drive-share-from-colleague",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "a document-sharing service",
        (
            "a document-sharing link from a colleague who just mentioned it, opening on "
            "the cloud-storage provider's own domain"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 5),
        (
            "the link host is the provider's",
            "the learner expected the document from a known colleague",
        ),
        link=True,
        basis=(
            "KnowBe4 legitimate-service phishing report; Malwarebytes, Jan 2026 (verify host "
            "and expectation)"
        ),
        sources=("P31", "P32"),
        needs=(_K.FILE_SHARING,),
    ),
    _legit(
        "web-game-store-purchase",
        _C.WEB,
        _F.GAMING_ITEM,
        _A.USE_OFFICIAL_APP,
        "the game's store",
        (
            "an in-game store checkout for an item the learner chose, on the game's own "
            "domain, asking for the saved payment method"
        ),
        {_S.GAMING},
        (1, 3),
        ("the learner chose the item", "reached from inside the game account"),
        link=True,
        basis=(
            "Kaspersky Securelist, Spam and phishing in 2025 (gaming is a top "
            "phished category, so verify the domain)"
        ),
        sources=("E37",),
    ),
    _legit(
        "web-marketplace-payout-settings",
        _C.WEB,
        _F.MARKETPLACE_TRADE,
        _A.USE_OFFICIAL_APP,
        "the marketplace's seller settings",
        (
            "a payout settings page in the seller's signed-in marketplace "
            "account showing the bank already on file"
        ),
        {_S.RETAIL},
        (2, 4),
        ("opened by the seller from their own account", "no fee requested to receive money"),
        link=True,
        basis=(
            "FTC Data Spotlight, Who's who in scams (May 2024) (marketplaces are "
            "impersonated, so use the real account)"
        ),
        sources=("V44",),
        needs=(_K.MARKETPLACE_SALES,),
    ),
    _legit(
        "web-second-step-after-bookmark-signin",
        _C.WEB,
        _F.ONE_TIME_CODE,
        _A.USE_OFFICIAL_APP,
        "the company's sign-in page",
        (
            "on the company's site, opened from the learner's bookmark, the page after the "
            "password asks for the code of the second step they set up, sent to their phone, "
            "email or the company's own app"
        ),
        set(_S),
        (1, 3),
        (
            "the learner opened the site themselves and just typed their password",
            "the code is the second step they set up",
            "the page is on the company's own domain",
        ),
        link=True,
        basis=(
            "CISA fact sheet, Implementing phishing-resistant MFA; Apple Support, Recognize "
            "and avoid phishing (go to the site yourself)"
        ),
        sources=("P46", "P30"),
        needs=(_K.PASSWORD_SIGNIN, _K.TWO_STEP),
    ),
    _legit(
        "web-authenticator-code-prompt",
        _C.WEB,
        _F.ONE_TIME_CODE,
        _A.USE_OFFICIAL_APP,
        "the company's sign-in page",
        (
            "a two-step sign-in page asking for the code from the learner's own authenticator "
            "app right after they typed their password"
        ),
        set(_S),
        (2, 4),
        (
            "the page is on the company's own domain",
            "the learner just signed in",
            "the code comes from the learner's own app",
            "matches something the learner just did",
        ),
        link=True,
        basis="CISA fact sheet, Implementing phishing-resistant MFA",
        sources=("P46",),
        needs=(_K.AUTHENTICATOR_APP, _K.PASSWORD_SIGNIN),
    ),
    _legit(
        "web-device-login-self-started",
        _C.WEB,
        _F.ONE_TIME_CODE,
        _A.USE_OFFICIAL_APP,
        "a device sign-in page",
        (
            "a device sign-in page where the learner types a code that their own TV "
            "app or command-line tool just displayed"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "the page is on the company's own domain",
            "the learner started the flow on their own device",
            "the code came from their own device, not from a message",
        ),
        link=True,
        basis="Microsoft Entra authentication flows; Microsoft Security Blog (Storm-2372)",
        sources=("P28", "P14"),
        needs=(_K.DEVICE_CODE_SIGNIN,),
    ),
    _legit(
        "web-order-tracking-own-site",
        _C.WEB,
        _F.ORDER_PROBLEM,
        _A.NOTHING,
        "the company's tracking page",
        (
            "an order-tracking page on the company's own site showing a delayed delivery, "
            "opened from the learner's order history"
        ),
        {_S.DELIVERY, _S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 3),
        ("opened from the learner's own order history", "asks for nothing"),
        link=True,
        basis=(
            "Apple Support, Recognize and avoid phishing: go to the site "
            "yourself rather than follow a message"
        ),
        sources=("P30",),
        needs=(_K.ORDERS,),
    ),
    _legit(
        "web-card-update-in-settings",
        _C.WEB,
        _F.PAYMENT_METHOD,
        _A.USE_OFFICIAL_APP,
        "the company's account settings",
        (
            "a card-update form inside account settings after the learner signed in"
            " on their own, with only card fields"
        ),
        {_S.RETAIL, _S.STREAMING},
        (2, 4),
        (
            "reached after the learner signed in",
            "the learner chose to update the card",
            "no code or password asked again",
        ),
        link=True,
        basis="Reynolds et al., CHI 2020 URL identity confusion",
        sources=("P25",),
        needs=(_K.SAVED_CARD,),
    ),
    _legit(
        "web-checkout-on-brand-site",
        _C.WEB,
        _F.PAYMENT_METHOD,
        _A.USE_OFFICIAL_APP,
        "a retailer checkout",
        (
            "a card checkout on a retailer's own site, reached by the learner "
            "from their cart after choosing items"
        ),
        {_S.RETAIL},
        (1, 3),
        ("the learner started the purchase", "the registrable domain is the retailer's"),
        link=True,
        basis=(
            "Reynolds et al., CHI 2020 URL identity confusion (the domain and how you arrived "
            "are the signals, not a padlock or polish)"
        ),
        sources=("P25",),
    ),
    _legit(
        "web-paystub-employer-portal",
        _C.WEB,
        _F.PAYROLL_OR_HR,
        _A.USE_OFFICIAL_APP,
        "the employer's payroll portal",
        (
            "a pay-stub page in the employer's payroll portal that the learner opened"
            " from the company's intranet bookmark"
        ),
        {_S.PAYROLL},
        (1, 3),
        (
            "the learner opened it themselves from a bookmark or typed address",
            "shows information only",
            "no bank details requested",
        ),
        link=True,
        basis=(
            "UC Berkeley security: UCPath payroll redirection waves "
            "(use the real portal, not links)"
        ),
        sources=("E39",),
    ),
    _legit(
        "web-refund-status-signed-in",
        _C.WEB,
        _F.REFUND_OR_OVERPAYMENT,
        _A.NOTHING,
        "the retailer's order history",
        (
            "a refund-status page in the learner's signed-in order history "
            "showing a returned item and expected date"
        ),
        {_S.RETAIL},
        (1, 3),
        ("reached after the learner signed in", "shows status only", "asks for no card number"),
        link=True,
        basis="FTC Data Spotlight, Impersonation scams: not what they used to be (Apr 2024)",
        sources=("V4",),
    ),
    _legit(
        "web-statement-ready-signed-in",
        _C.WEB,
        _F.STATEMENT_OR_NOTICE,
        _A.NOTHING,
        "the company's account page",
        (
            "a notice inside the signed-in account that a new statement is "
            "ready, with a button to view it"
        ),
        {_S.BANK, _S.PAYMENT, _S.TELECOM},
        (1, 3),
        (
            "the notice sits inside an account the learner signed in to",
            "asks for nothing beyond viewing",
        ),
        link=True,
        basis="Apple Support, Recognize and avoid phishing",
        sources=("P30",),
        needs=(_K.STATEMENTS,),
    ),
    _legit(
        "web-tax-software-status",
        _C.WEB,
        _F.TAX_FILING,
        _A.NOTHING,
        "the tax software's account page",
        (
            "a filing-status page inside the learner's signed-in tax-software "
            "account showing a return accepted"
        ),
        {_S.TAX},
        (1, 3),
        (
            "reached after the learner signed in",
            "shows status only",
            "no fee or ID number requested",
        ),
        link=True,
        basis="IRS Security Summit warning on refund and e-return reminder emails",
        sources=("E50",),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _legit(
        "web-manage-booking-signed-in",
        _C.WEB,
        _F.TRAVEL_BOOKING,
        _A.NOTHING,
        "the travel service's bookings page",
        "a manage-booking page in the learner's signed-in account showing a changed start time",
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (1, 3),
        ("reached after the learner signed in", "no card or code requested"),
        link=True,
        basis="Reynolds et al., CHI 2020 URL identity confusion",
        sources=("P25",),
        needs=(_K.BOOKINGS,),
    ),
    # Added to balance the kinds of story (families) between the answers. Each is a page the
    # learner reached on their own (a bookmark, the app, a typed address), never from a link
    # in a message, and none asks them to run, install or read back anything.
    _legit(
        "web-security-checkup-own-settings",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's security checkup page",
        (
            "the account's security checkup page, opened from the learner's own settings, "
            "lists the signed-in devices and suggests removing any they do not recognise"
        ),
        {_S.ONLINE_ACCOUNT, _S.SOCIAL, _S.STREAMING, _S.GAMING},
        (2, 3),
        (
            "the learner opened it from their own settings",
            "the page is on the company's own domain",
            "asks for no new password, code or payment",
        ),
        link=True,
        basis=(
            "Google Gmail phishing guidance (check security activity on the account's own page)"
        ),
        sources=("E41",),
        needs=(_K.DEVICE_LIST,),
    ),
    _legit(
        "web-passkey-offer-after-signin",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's sign-in page",
        (
            "right after the learner signs in on the company's site from their bookmark, a "
            "page offers to create a passkey on their device, with a skip option"
        ),
        {_S.ONLINE_ACCOUNT, _S.PAYMENT, _S.RETAIL, _S.SOCIAL},
        (2, 3),
        (
            "the page is on the company's own domain",
            "the learner just signed in from their bookmark",
            "the passkey is made by the learner's own device, and skipping is allowed",
        ),
        link=True,
        basis=(
            "FIDO Alliance on passkeys (phishing resistant sign in); CISA fact sheet, "
            "Implementing phishing-resistant MFA"
        ),
        sources=("P45", "P46"),
        needs=(_K.PASSKEYS,),
    ),
    _legit(
        "web-bank-flagged-purchase-signed-in",
        _C.WEB,
        _F.BANK_FRAUD_ALERT,
        _A.USE_OFFICIAL_APP,
        "the bank's own site",
        (
            "the bank's site, which the learner opened from their bookmark, shows a banner "
            "asking them to confirm or deny a flagged purchase on their card"
        ),
        {_S.BANK},
        (4, 5),
        (
            "the learner opened the site from their own bookmark",
            "the page is on the company's own domain",
            "asks for no transfer, PIN or code, only yes or no about the purchase",
        ),
        link=True,
        basis=(
            "Wells Fargo bank imposter guidance (use the app or the site you know); Capital "
            "One scam education"
        ),
        sources=("E17", "V16"),
    ),
    _legit(
        "web-help-chat-opened-in-app",
        _C.WEB,
        _F.CUSTOMER_SUPPORT,
        _A.NOTHING,
        "the company's help center",
        (
            "the support chat the learner opened from the app's own menu answers the "
            "question they asked about their own account and asks for no password, code or "
            "card"
        ),
        {
            _S.RETAIL,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.STREAMING,
            _S.TELECOM,
            _S.GAMING,
            _S.PAYMENT,
        },
        (1, 2),
        (
            "the learner opened it from the app's own menu",
            "the page is on the company's own domain",
            "asks for no password, code, card or remote access",
        ),
        link=True,
        basis=(
            "FTC consumer alert on customer service imposters (find support through the "
            "company's own site); FTC on paid search ad impersonation"
        ),
        sources=("V48", "P51"),
        needs=(_K.LIVE_CHAT,),
    ),
    _legit(
        "web-esign-access-code-typed-site",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "the e-signature service's own site",
        (
            "the e-signature service's own site, whose address the learner typed, asks for "
            "the access code the sender gave them separately before it opens the agreement "
            "they expected"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        (
            "the learner typed the address themselves",
            "the page is on the company's own domain",
            "the document is one the learner was expecting",
            "the code came from the sender separately, not with a link",
        ),
        link=True,
        basis=(
            "ThreatDown on Docusign phishing (go to the site and use the access code from "
            "the email); Docusign on spotting fraud"
        ),
        sources=("E19", "E18"),
        retired=(
            "it described opening an agreement by typing the service's address and a code, "
            "which neither e-signature service here documents; replaced by "
            "web-esign-request-access-code"
        ),
    ),
    _legit(
        "web-esign-request-access-code",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.USE_OFFICIAL_APP,
        "the e-signature service's own site",
        (
            "the e-signature service's page for a signature request the learner was told to "
            "expect asks for the access code or document password the sender gave them "
            "separately before the document opens for signing"
        ),
        {_S.ONLINE_ACCOUNT},
        (3, 4),
        (
            "the page is on the company's own domain",
            "the document is one the learner was expecting",
            "the code or password came from the sender separately, not in the request",
            "asks for no sign-in and no account password",
        ),
        link=True,
        basis=(
            "Dropbox Sign help on signer access codes (the sender sets a code the signer "
            "enters before viewing); Box Sign help on recipient authentication (the recipient "
            "enters the password the sender provides before signing)"
        ),
        sources=("E60", "E61"),
        needs=(_K.E_SIGNATURE, _K.E_SIGNATURE_ACCESS_CODE),
        document_secret=True,
    ),
    _legit(
        "web-money-app-new-recipient-warning",
        _C.WEB,
        _F.MONEY_APP_TRANSFER,
        _A.USE_OFFICIAL_APP,
        "the payment app's own site",
        (
            "before the learner sends money to a new recipient on the payment app's own "
            "site, a warning says to pay only people they know and shows the name to check"
        ),
        {_S.PAYMENT},
        (3, 4),
        (
            "the learner started the payment themselves",
            "the page is on the company's own domain",
            "it slows the payment down and asks for nothing more",
        ),
        link=True,
        basis=(
            "Wells Fargo bank imposter guidance (no real staff directs a payment); Bank of "
            "America scam prevention (stop and check before paying)"
        ),
        sources=("E17", "V18"),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _legit(
        "web-carrier-tracking-number-typed",
        _C.WEB,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "the carrier's own tracking page",
        (
            "the carrier's own tracking page, where the learner typed their tracking number, "
            "shows a delivery exception and a new delivery date with nothing to pay"
        ),
        {_S.DELIVERY},
        (2, 3),
        (
            "the learner typed the tracking number themselves",
            "the page is on the company's own domain",
            "asks for no fee, card or personal details",
        ),
        link=True,
        basis=(
            "US Postal Inspection Service, fake USPS emails (no delivery attempt emails "
            "asking for money); Apple Support on checking a site before entering details"
        ),
        sources=("E51", "P30"),
    ),
    _legit(
        "web-benefits-enrollment-from-portal",
        _C.WEB,
        _F.PAYROLL_OR_HR,
        _A.USE_OFFICIAL_APP,
        "the payroll provider's benefits page",
        (
            "during open enrollment, the benefits page the learner opened from their "
            "employer portal bookmark lists the plan choices to review"
        ),
        {_S.PAYROLL},
        (2, 3),
        (
            "the learner opened it from their own bookmark",
            "the page is on the company's own domain",
            "matches the open enrollment period the employer announced",
        ),
        link=True,
        basis=(
            "KnowBe4 Q4 2025 phishing trends (benefits and enrollment themes); UC Berkeley "
            "Information Security on payroll redirection phish"
        ),
        sources=("E4", "E39"),
    ),
    _legit(
        "web-account-status-in-settings",
        _C.WEB,
        _F.POLICY_VIOLATION,
        _A.USE_OFFICIAL_APP,
        "the social app's account status page",
        (
            "the account status page in the learner's own settings shows that one of their "
            "posts was removed and offers a request for review"
        ),
        {_S.SOCIAL},
        (3, 4),
        (
            "the learner opened it from their own settings",
            "the page is on the company's own domain",
            "asks for no password, code or payment to appeal",
        ),
        link=True,
        basis="Instagram on Account Status (removed content and requests for review)",
        sources=("E58",),
        needs=(_K.ACCOUNT_STATUS,),
    ),
    _legit(
        "web-rewards-page-signed-in",
        _C.WEB,
        _F.PRIZE_OR_REWARD,
        _A.NOTHING,
        "the rewards page of the learner's account",
        (
            "the rewards page of the learner's own account shows the points they earned "
            "and items they can redeem at no cost"
        ),
        {_S.BANK, _S.GAMING},
        (1, 2),
        (
            "the learner opened it from their own account",
            "the page is on the company's own domain",
            "asks for no fee or shipping charge",
        ),
        link=True,
        basis="FTC on fake prize, sweepstakes and lottery scams (real prizes are free)",
        sources=("V47",),
        needs=(_K.REWARDS_POINTS,),
    ),
    _legit(
        "web-membership-page-signed-in",
        _C.WEB,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "the membership page of the learner's account",
        (
            "the membership page of the learner's own account shows their plan, price and "
            "next billing date, with options to change or cancel"
        ),
        {
            _S.STREAMING,
            _S.ONLINE_ACCOUNT,
            _S.SECURITY_SOFTWARE,
            _S.RETAIL,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.TELECOM,
            _S.GAMING,
        },
        (1, 2),
        (
            "the learner opened it from their own account",
            "the page is on the company's own domain",
            "matches the plan the learner has",
        ),
        link=True,
        basis=(
            "FTC consumer alert on cloud storage scam messages (sign in yourself to check "
            "your plan); Reynolds et al., CHI 2020, on reading a site's address"
        ),
        sources=("E56", "P25"),
        needs=(_K.SUBSCRIPTION,),
    ),
    _legit(
        "web-human-check-tick-box",
        _C.WEB,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "a human check on the company's own site",
        (
            "before the company's sign-in or checkout page loads, a short security check "
            "page says it is checking the connection and has only a Continue button"
        ),
        {
            _S.ONLINE_ACCOUNT,
            _S.RETAIL,
            _S.TRAVEL_AND_DELIVERY_APPS,
            _S.SOCIAL,
            _S.STREAMING,
            _S.GAMING,
        },
        (2, 3),
        (
            "the page is on the company's own domain",
            "asks the learner to type nothing and only to press Continue",
            "asks the learner to run, paste or download nothing",
        ),
        link=True,
        basis=(
            "Microsoft on ClickFix and Proofpoint on ClickFix (fake human checks copy real "
            "ones, and a real check never asks you to run a command)"
        ),
        sources=("P13", "P15"),
        retired=(
            "no company here was confirmed to show a human check page; replaced in its family "
            "by web-repair-status-signed-in"
        ),
    ),
    _legit(
        "web-repair-status-signed-in",
        _C.WEB,
        _F.TECH_SUPPORT,
        _A.NOTHING,
        "the device support page of the learner's account",
        (
            "the support page of the learner's own account, opened by typing the company's "
            "address, shows the repair they booked for their device and its status, and asks "
            "for nothing"
        ),
        {_S.ONLINE_ACCOUNT},
        (2, 3),
        (
            "the learner opened it from their own account",
            "the page is on the company's own domain",
            "asks for no payment, remote access or download",
        ),
        link=True,
        basis=(
            "FTC tech support scams guidance (real companies do not reach out unasked to fix "
            "a device); Apple Support, Recognize and avoid phishing (go to the site yourself)"
        ),
        sources=("V38", "P30"),
        needs=(_K.DEVICE_MAKER, _K.DEVICE_REPAIR),
    ),
    _legit(
        "web-trip-change-accept-or-refund",
        _C.WEB,
        _F.TRAVEL_BOOKING,
        _A.USE_OFFICIAL_APP,
        "the bookings page of the learner's account",
        (
            "the bookings page of the learner's own account shows a change to their "
            "booking and lets them accept it or cancel it"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (3, 4),
        (
            "the learner opened it from the app they already use",
            "the page is on the company's own domain",
            "asks for no new payment or card details",
        ),
        link=True,
        basis=(
            "FTC on paid search ad impersonation (go to the company's own site rather than "
            "an ad); Reynolds et al., CHI 2020, on reading a site's address"
        ),
        sources=("P51", "P25"),
        needs=(_K.BOOKINGS,),
    ),
    # Added so that no company's name says much about the answer: pages the learner reached
    # on their own (the app, a bookmark, a typed address), for companies that had mostly
    # phishing pages.
    _legit(
        "web-storage-upgrade-from-own-account",
        _C.WEB,
        _F.SUBSCRIPTION,
        _A.USE_OFFICIAL_APP,
        "the company's storage settings",
        (
            "the storage page of the learner's own signed-in account, which the learner "
            "opened to see what uses their space and which lists the plans they could "
            "choose, with nothing to enter but their own choice"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "reached after the learner signed in on their own",
            "the learner chose to look at their storage",
            "no password, code or card number asked again",
        ),
        link=True,
        basis=(
            "Google Drive Help (storage is checked and more is bought from the signed-in "
            "account's storage page); Apple Support (upgrade iCloud+ from the device); FTC "
            "consumer alert on cloud storage scam messages (check the account itself)"
        ),
        sources=("P56", "P55", "E56"),
        needs=(_K.CLOUD_STORAGE,),
    ),
    _legit(
        "web-devices-page-sign-out-in-settings",
        _C.WEB,
        _F.ACCOUNT_SECURITY,
        _A.USE_OFFICIAL_APP,
        "the company's devices page",
        (
            "the devices page in the learner's own account settings, opened by the learner to "
            "see which devices were recently active and to sign out of one they no longer use, "
            "with nothing to enter beyond that choice"
        ),
        {_S.ONLINE_ACCOUNT, _S.STREAMING, _S.SOCIAL},
        (2, 4),
        (
            "reached after the learner signed in on their own",
            "the learner chose to review their devices",
            "no password, code or payment asked for signing a device out",
        ),
        link=True,
        basis=(
            "Google Account Help (Manage all devices lists where the account was signed in and "
            "lets the user sign a device out); Netflix Help Center (a Manage Access and Devices "
            "page lists recent devices and signs one or all out)"
        ),
        sources=("P59", "P60"),
        needs=(_K.DEVICE_LIST,),
    ),
    _legit(
        "web-status-page-typed-address",
        _C.WEB,
        _F.STATEMENT_OR_NOTICE,
        _A.NOTHING,
        "the company's service status page",
        (
            "the company's public status page, which the learner opened by typing its address "
            "after the service seemed slow, listing each service as operational or affected "
            "with the latest incident updates, and nothing to sign in to or enter"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "the learner opened it on their own, by a typed or saved address",
            "lists services and incident updates only",
            "asks for no password, code or payment, and no sign in",
        ),
        link=True,
        basis=(
            "Dropbox status page (component statuses, incident updates and optional "
            "subscriptions by email, text or Slack); Okta status page (incident records with "
            "status and audience)"
        ),
        sources=("P61", "P62"),
        needs=(_K.STATUS_PAGE,),
    ),
    _legit(
        "web-tax-software-return-pending-status",
        _C.WEB,
        _F.TAX_FILING,
        _A.NOTHING,
        "the tax software's home screen",
        (
            "the home screen of the learner's own signed-in tax-software account showing a "
            "filed return as pending while the tax agency processes it, with a note that "
            "emails follow when the status changes, and nothing to pay or enter"
        ),
        {_S.TAX},
        (2, 4),
        (
            "reached after the learner signed in on their own",
            "shows a status only, which changes when the tax agency has processed the return",
            "asks for no fee, ID number, card or one-time code",
        ),
        link=True,
        basis=(
            "TurboTax Support (after e-filing a return is pending until the IRS accepts or "
            "rejects it; the status is on the Tax Home screen and emails follow status "
            "changes); IRS Security Summit warning on refund and e-return reminder emails"
        ),
        sources=("P58", "E50"),
        needs=(_K.TAX_SOFTWARE,),
    ),
    _legit(
        "web-sharing-manage-access-own-account",
        _C.WEB,
        _F.DOCUMENT_SHARE,
        _A.NOTHING,
        "the company's sharing settings",
        (
            "the sharing settings of a file in the learner's own signed-in account, opened by "
            "the learner to see who has access and to remove one person, with nothing to "
            "enter but their own choice"
        ),
        {_S.ONLINE_ACCOUNT},
        (1, 3),
        (
            "reached after the learner signed in on their own",
            "the learner chose to review who has access",
            "no password, code or payment asked",
        ),
        link=True,
        basis=(
            "Google Drive Help (a signed-in user finds who has access under Manage access and "
            "can remove access)"
        ),
        sources=("P57",),
        needs=(_K.FILE_SHARING,),
    ),
    _legit(
        "web-booking-checkout-pays-inside-platform",
        _C.WEB,
        _F.TRAVEL_BOOKING,
        _A.USE_OFFICIAL_APP,
        "the travel service's checkout",
        (
            "the checkout of a booking the learner started in the service's own app, where "
            "the payment is made in that checkout, with no request to pay by transfer or "
            "outside the service"
        ),
        {_S.TRAVEL_AND_DELIVERY_APPS},
        (2, 4),
        (
            "reached from a booking the learner started in the app",
            "the payment is taken in the service's own checkout",
            "no request to pay by wire, bank transfer or outside the service",
        ),
        link=True,
        basis=(
            "Airbnb Help Center (payments for bookings stay on the Airbnb platform; a request "
            "to pay outside it may be fraudulent)"
        ),
        sources=("P53",),
        needs=(_K.BOOKINGS,),
    ),
    _legit(
        "web-delivery-manager-hold-signed-in",
        _C.WEB,
        _F.PARCEL_DELIVERY,
        _A.USE_OFFICIAL_APP,
        "the carrier's delivery manager",
        (
            "the delivery manager in the learner's own signed-in account, where they chose to "
            "hold their deliveries while away, with no fee, card or code asked for the hold"
        ),
        {_S.DELIVERY},
        (1, 3),
        (
            "reached after the learner signed in on their own",
            "the learner chose the hold themselves",
            "asks for no fee, card number or one-time code for the hold",
        ),
        link=True,
        basis=(
            "FedEx Delivery Manager (a free account lets a recipient hold deliveries for up to "
            "two weeks at no extra charge)"
        ),
        sources=("P54",),
        needs=(_K.SHIPS_PARCELS, _K.DELIVERY_PHOTO),
    ),
    # SMS, phishing
    _phish(
        "sms-sso-reauthenticate-helpdesk",
        _C.SMS,
        _F.ACCOUNT_SECURITY,
        _A.SIGN_IN,
        "a caller posing as the IT help desk",
        (
            "a text from supposed IT saying the single sign-on session expired and asking the"
            " learner to sign in again through a link"
        ),
        {_S.ONLINE_ACCOUNT, _S.PAYROLL},
        (4, 4),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="CISA AA23-320A; Okta Threat Intelligence",
        sources=("V20", "V23"),
    ),
    _phish(
        "sms-bank-alert-card-locked-call",
        _C.SMS,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_BACK,
        "the bank's fraud alert service",
        (
            "a text saying the debit card is locked and asking the learner to call"
            " a number in the message right away"
        ),
        {_S.BANK},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight 2022 text scams",
        sources=("V45",),
    ),
    _phish(
        "sms-bank-alert-reply-yes-no",
        _C.SMS,
        _F.BANK_FRAUD_ALERT,
        _A.CALL_BACK,
        "the bank's fraud alert service",
        (
            "a text about a flagged purchase asking the learner to reply YES or NO and "
            "then call a number printed in the message"
        ),
        {_S.BANK},
        (3, 4),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2025 (top text scams 2024)",
        sources=("V1",),
    ),
    _phish(
        "sms-carrier-bill-overdue-link",
        _C.SMS,
        _F.INVOICE_OR_RENEWAL,
        _A.SIGN_IN,
        "a carrier's billing notice",
        (
            "a text saying the mobile bill is overdue and service will be suspended "
            "unless the learner signs in through a link"
        ),
        {_S.TELECOM},
        (2, 3),
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Verizon smishing and spam text page",
        sources=("V34",),
    ),
    _phish(
        "sms-renewal-call-to-cancel",
        _C.SMS,
        _F.INVOICE_OR_RENEWAL,
        _A.CALL_BACK,
        "a security software renewal notice",
        (
            "a text saying a costly security-software subscription renews today and asking the "
            "learner to call a number within 24 hours to cancel"
        ),
        {_S.SECURITY_SOFTWARE},
        (3, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight Apr 2024",
        sources=("V4",),
    ),
    _phish(
        "sms-job-task-whatsapp",
        _C.SMS,
        _F.JOB_OFFER,
        _A.CALL_BACK,
        "a recruiter",
        (
            "a text praising the learner's profile for a part-time remote job and asking them"
            " to contact a manager on a messaging app"
        ),
        {_S.SOCIAL},
        (2, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.TOO_GOOD_TO_BE_TRUE},
        link=False,
        basis="FTC Data Spotlight Apr 2025 (top text scams 2024); FTC job scams page",
        sources=("V1", "V28"),
    ),
    _phish(
        "sms-payment-app-pending-call",
        _C.SMS,
        _F.MONEY_APP_TRANSFER,
        _A.CALL_BACK,
        "a payment service's alert",
        (
            "a text about a pending payment the learner did not make, telling "
            "them to call a number to cancel it"
        ),
        {_S.PAYMENT},
        (3, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="Wells Fargo bank imposter page",
        sources=("V15",),
        needs=(_K.P2P_PAYMENTS,),
    ),
    _phish(
        "sms-otp-enter-code-on-page",
        _C.SMS,
        _F.ONE_TIME_CODE,
        _A.SHARE_CODE,
        "the bank's payment checks",
        (
            "a text saying the bank sent a code to confirm a payment and asking the "
            "learner to enter it on a page via a link"
        ),
        {_S.BANK},
        (4, 5),
        {_I.CODE_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Krebs Feb 2025; Which? digital wallet article",
        sources=("V11", "V12"),
    ),
    _phish(
        "sms-order-reply-one",
        _C.SMS,
        _F.ORDER_PROBLEM,
        _A.CALL_BACK,
        "a retailer's order verification alert",
        (
            "a text asking whether the learner ordered an expensive item and telling "
            "them to reply 1 to confirm or 2 to cancel"
        ),
        {_S.RETAIL},
        (3, 3),
        {_I.CALLBACK_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT},
        link=False,
        basis="FTC Data Spotlight 2022 text scams",
        sources=("V45",),
    ),
    _phish(
        "sms-imessage-reply-y-enable-link",
        _C.SMS,
        _F.PARCEL_DELIVERY,
        _A.PAY,
        "an automated shipping notice",
        "a delivery text asking the learner to reply Y so that the link in it becomes tappable",
        {_S.DELIVERY},
        (3, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="Krebs Feb 2025 (smishing triad)",
        sources=("V11",),
    ),
    _phish(
        "sms-package-redelivery-fee-link",
        _C.SMS,
        _F.PARCEL_DELIVERY,
        _A.PAY,
        "an automated shipping notice",
        (
            "a text saying a parcel could not be delivered and asking the learner to confirm "
            "their address and pay a small fee through a link"
        ),
        {_S.DELIVERY},
        (2, 3),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        link=True,
        basis="FTC Data Spotlight Apr 2025 (top text scams 2024); USPIS smishing page",
        sources=("V17", "V1"),
    ),
    _phish(
        "sms-free-gift-shipping-fee",
        _C.SMS,
        _F.PRIZE_OR_REWARD,
        _A.PAY,
        "a retailer's promotion",
        (
            "a text offering a free gift if the learner pays a small "
            "shipping charge by card through a link"
        ),
        {_S.RETAIL},
        (1, 2),
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.TOO_GOOD_TO_BE_TRUE},
        link=True,
        basis="FTC Data Spotlight 2022 text scams",
        sources=("V45",),
    ),
    # SMS, legitimate
    _legit(
        "sms-bank-fraud-text-open-app",
        _C.SMS,
        _F.BANK_FRAUD_ALERT,
        _A.USE_OFFICIAL_APP,
        "the bank's alert service",
        (
            "a bank text noting an unusual transaction and telling the learner to "
            "review it in the bank app they already use"
        ),
        {_S.BANK},
        (3, 4),
        ("points to the app the learner already uses", "no link, code or call requested"),
        link=False,
        basis="Capital One scam education page; Wells Fargo bank imposter page",
        sources=("V15", "V16"),
    ),
    _legit(
        "sms-bank-purchase-alert-short-code",
        _C.SMS,
        _F.BANK_FRAUD_ALERT,
        _A.NOTHING,
        "the bank's alert service",
        (
            "an opt-in text from the bank's short code reporting a card "
            "purchase and asking for nothing"
        ),
        {_S.BANK},
        (2, 3),
        ("opt-in alert from a short code", "asks for no code, money or call"),
        link=False,
        basis="Capital One scam education page",
        sources=("V16",),
    ),
    _legit(
        "sms-appointment-reminder-reply-c",
        _C.SMS,
        _F.CUSTOMER_SUPPORT,
        _A.CONFIRM_BY_KEYPRESS,
        "a service provider's reminder",
        (
            "a reminder of a store or service appointment the learner booked, "
            "asking them to reply C to confirm"
        ),
        {_S.TELECOM, _S.TRAVEL_AND_DELIVERY_APPS},
        (1, 1),
        ("matches a booking the learner made", "a single-letter reply and nothing sensitive"),
        link=False,
        basis="Verizon smishing and spam text page (appointment reminders)",
        sources=("V34",),
        needs=(_K.STORE_APPOINTMENTS,),
    ),
    _legit(
        "sms-carrier-bill-ready-app",
        _C.SMS,
        _F.INVOICE_OR_RENEWAL,
        _A.USE_OFFICIAL_APP,
        "the carrier's billing notice",
        "a carrier text saying the bill is ready and pointing to the carrier's app to view it",
        {_S.TELECOM},
        (1, 2),
        ("points to the app instead of a link", "asks for no personal information"),
        link=False,
        basis="Verizon smishing and spam text page",
        sources=("V34",),
    ),
    _legit(
        "sms-login-code-you-requested",
        _C.SMS,
        _F.ONE_TIME_CODE,
        _A.NOTHING,
        "a service's verification system",
        (
            "a one-time sign-in code that arrives just after the learner tried "
            "to sign in and says not to share it"
        ),
        {_S.BANK, _S.ONLINE_ACCOUNT, _S.SOCIAL},
        (2, 3),
        ("arrives right after the learner's own sign-in", "warns not to share the code"),
        link=False,
        basis="Verizon smishing and spam text page; Bank of America scam prevention page",
        sources=("V18", "V34"),
    ),
    _legit(
        "sms-order-shipped-track-account",
        _C.SMS,
        _F.ORDER_PROBLEM,
        _A.USE_OFFICIAL_APP,
        "a retailer's shipping notice",
        (
            "a retailer text saying a recent order has shipped and suggesting the"
            " learner track it in their account"
        ),
        {_S.RETAIL},
        (1, 1),
        ("matches an order the learner placed", "points to the learner's own account"),
        link=False,
        basis="Verizon smishing and spam text page (delivery notices)",
        sources=("V34",),
    ),
    _legit(
        "sms-parcel-tracking-opt-in",
        _C.SMS,
        _F.PARCEL_DELIVERY,
        _A.NOTHING,
        "a postal tracking service",
        (
            "a short tracking update for a parcel the learner signed up to follow, sent "
            "from a five digit short code with no link"
        ),
        {_S.DELIVERY},
        (1, 2),
        ("learner asked for tracking", "short code with no link"),
        link=False,
        basis="USPIS smishing page",
        sources=("V17",),
    ),
)


def _check_library(entries: tuple[Pretext, ...]) -> None:
    """Every live entry can be about at least one real company, and an alias names a live
    entry of the same channel, answer and family. Runs on import, so a broken entry fails the
    import and the tests, never a learner's lesson."""
    by_id = {p.id: p for p in entries}
    if len(by_id) != len(entries):
        raise ValueError("pretext ids are unique")
    for p in entries:
        if p.alias_of is not None:
            target = by_id.get(p.alias_of)
            if target is None or not target.live:
                raise ValueError(f"pretext {p.id}: an alias names a live entry")
            if (target.channel, target.verdict, target.family) != (p.channel, p.verdict, p.family):
                raise ValueError(f"pretext {p.id}: an alias has its entry's channel and answer")
        elif p.live and not any(p.fits(org) for org in ORGANIZATIONS):
            raise ValueError(
                f"pretext {p.id}: no company in its sectors offers {sorted(p.requires)}"
            )


_check_library(PRETEXTS)
