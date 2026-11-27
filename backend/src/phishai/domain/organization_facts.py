"""What each company really offers or does, and where that was confirmed.

A pretext names what a company must offer or do for its premise to be about it
(phishai.domain.pretext_model.Pretext.requires). A sector is broad (Okta and Dropbox are
both online accounts, DoorDash and Airbnb both travel and delivery apps), so a premise
about something only some of its companies offer names that thing, and a plan pairs it
only with a company that has it (phishai.domain.pretexts).

FACTS holds, for each company, only what it was confirmed to do today, each with the page
that says so: the company's own help, product or policy page (or its parent company's,
for YouTube, Instagram and WhatsApp), opened and read on 2026-11-24 for United States
customers, in a browser where a site refuses automated reading; the pages marked "read
2026-11-25" were opened and read in a browser on that day. OWN_BUSINESS marks a
capability that is what the company is (PayPal sends money between people, Airbnb takes
bookings, a bank sends statements and prints a support number on its cards), allowed only
for the capabilities in OWN_BUSINESS_CAPABILITIES. A fact that could not be confirmed on a
page opened directly is left out, even where it is probably true: leaving one out only
narrows which premises a company gets, while a wrong one would teach a learner something
false about it. A capability names one behaviour: an emailed sign-in code is not a code
that verifies a new address, a support chat with an agent is not a message form, a call
back the customer asks for is not a call the company places unprompted. No capability
says a company phones its customers unprompted about account security: none of these
companies was confirmed to, and Google and Microsoft say they do not
(phishai.domain.call_statements). The bank fraud alert call (FRAUD_ALERT_CALLS) is the
one unprompted call, confirmed per bank.
"""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class Capability(StrEnum):
    """What a company really offers or does today, which a pretext may require
    (phishai.domain.pretext_model). A sector is broad (Okta and Dropbox are both online
    accounts, DoorDash and Airbnb both travel and delivery apps), so a premise about
    something only some of its companies offer names that thing here, and a plan pairs it
    only with a company that has it. Each company's set holds only what its own pages
    confirm (the page for each is in FACTS below); a fact that
    could not be confirmed is left out, which only narrows what a plan may say."""

    # Products and services
    SHIPS_PARCELS = "ships_parcels"  # customers buy shipping from it and track parcels
    MERCHANT_PAYMENTS = "merchant_payments"  # customers pay online shops with it at checkout
    ORDERS = "orders"  # customers buy goods or items from or through it, with a receipt
    LOCAL_DELIVERY = "local_delivery"  # couriers bring orders from restaurants or stores
    BOOKINGS = "bookings"  # stays, scheduled rides or event tickets booked for a date
    MARKETPLACE_SALES = "marketplace_sales"  # people sell items, or are paid for them, here
    P2P_PAYMENTS = "p2p_payments"  # customers send money to other people with it
    CRYPTO = "crypto"  # customers buy, hold and send cryptocurrency in it
    CLOUD_STORAGE = "cloud_storage"  # files kept under a storage quota that can be raised
    FILE_SHARING = "file_sharing"  # people share files and folders with colleagues
    E_SIGNATURE = "e_signature"  # it runs its own e-signature service
    # The sender can protect a document with an access code or password, which the signer
    # enters after opening the signing request (not a code that finds a document).
    E_SIGNATURE_ACCESS_CODE = "e_signature_access_code"
    MAILBOX = "mailbox"  # it provides email mailboxes
    PHONE_SERVICE = "phone_service"  # phone numbers or lines with voicemail
    DEVICE_MAKER = "device_maker"  # consumer devices it makes, registered to an account it runs
    DEVICE_REPAIR = "device_repair"  # repair appointments for the devices it makes
    WORK_ACCOUNTS = "work_accounts"  # employers give staff accounts on it for work
    SUBSCRIPTION = "subscription"  # a recurring paid plan sold to individuals
    FREE_TRIAL = "free_trial"  # a free trial of that plan for new members
    SAVED_CARD = "saved_card"  # a payment card saved in the account
    AI_PLAN = "ai_plan"  # a paid plan whose main feature is an AI assistant
    REWARDS_POINTS = "rewards_points"  # points earned on purchases and redeemed
    STATEMENTS = "statements"  # periodic statements or bills
    TAX_SOFTWARE = "tax_software"
    STORE_APPOINTMENTS = "store_appointments"  # appointments at its own stores
    DELIVERY_PHOTO = "delivery_photo"  # a photo of the delivered parcel on its tracking page
    STATUS_PAGE = "status_page"  # a published service status page
    LIVE_CHAT = "live_chat"  # a support chat with its agents, opened from its own app or site
    SUPPORT_TICKETS = "support_tickets"  # support requests opened and followed online
    # Contact by phone
    # a support line the customer calls, where an agent helps with the caller's own account:
    # a number it publishes on its card, bill or site, or a call the customer starts from its
    # own app (not a line for general information only)
    PHONE_SUPPORT = "phone_support"
    SUPPORT_CALLBACK = "support_callback"  # support phones back when the customer asks it to
    FRAUD_ALERT_CALLS = "fraud_alert_calls"  # unasked calls about suspicious activity
    VOICE_CODE_CALLS = "voice_code_calls"  # a sign-in code read out by a call one chose
    # Account security
    TWO_STEP = "two_step"  # a second step at sign-in, after the password
    PASSWORD_SIGNIN = "password_signin"  # noqa: S105 (a name) customers sign in with a password
    AUTHENTICATOR_APP = "authenticator_app"  # codes from a third-party authenticator app
    PASSKEYS = "passkeys"
    # A one-time code sent by email to sign in (two-step or a new device), not one that only
    # verifies an address when an account is created (EMAIL_VERIFICATION_CODES) or one sent
    # to recover an account (ACCOUNT_RECOVERY).
    EMAIL_SIGNIN_CODES = "email_signin_codes"
    EMAIL_VERIFICATION_CODES = "email_verification_codes"  # verifies an address it was given
    NEW_SIGNIN_EMAIL = "new_signin_email"  # an email about a sign-in on a new device
    BLOCKED_SIGNIN_EMAIL = "blocked_signin_email"  # an email about a blocked attempt
    # A password reset email the customer asked for: one whose link opens the reset page, or
    # one that carries a code typed on the reset page already open (Coinbase emails a
    # six-digit code). A premise names one of them, so each needs its own page.
    RESET_LINK_EMAIL = "reset_link_email"
    RESET_CODE_EMAIL = "reset_code_email"
    CHANGE_EMAIL = "change_email"  # an email confirming the password was changed
    DEVICE_LIST = "device_list"  # settings list signed-in devices and sign them out
    DEVICE_CODE_SIGNIN = "device_code_signin"  # a TV or CLI shows a code typed on its site
    ACCOUNT_RECOVERY = "account_recovery"  # a recovery process that emails about requests
    ACCOUNT_STATUS = "account_status"  # removed posts and reviews on an account status page
    # One behaviour each, from the page that says it (read 2026-11-27).
    ADMIN_INVITATION_EMAIL = "admin_invitation_email"  # an administrator's invitation email
    STORAGE_PLAN_PAGE = "storage_plan_page"  # a signed-in page to see storage and get more
    SHARING_ACCESS_PAGE = "sharing_access_page"  # a signed-in page listing who has access
    # a signed-in screen showing a filed return as pending, accepted or rejected, with
    # emails when the status changes
    EFILE_STATUS_PAGE = "efile_status_page"
    TECH_SUPPORT_LINE = "tech_support_line"  # a phone line for its website or forms not working
    IN_APP_CALL = "in_app_call"  # a support call started from the Help screen of its app
    LOCKED_ACCOUNT_CALL = "locked_account_call"  # a locked account is reset by calling
    ABROAD_CARD_NUMBER = "abroad_card_number"  # a number for calls from abroad, on the card
    CALLS_RECORDED = "calls_recorded"  # support calls are recorded, with no opt out


_K = Capability
OWN_BUSINESS = "own business"
# The capabilities OWN_BUSINESS may stand for: products and services that define a company
# and its support line, never a security feature, which always needs a page.
OWN_BUSINESS_CAPABILITIES: frozenset[Capability] = frozenset(
    {
        _K.SHIPS_PARCELS,
        _K.MERCHANT_PAYMENTS,
        _K.ORDERS,
        _K.LOCAL_DELIVERY,
        _K.BOOKINGS,
        _K.MARKETPLACE_SALES,
        _K.P2P_PAYMENTS,
        _K.CRYPTO,
        _K.SUBSCRIPTION,
        _K.STATEMENTS,
        _K.PHONE_SERVICE,
        _K.PHONE_SUPPORT,
        _K.WORK_ACCOUNTS,
        _K.TAX_SOFTWARE,
    }
)

_ROBLOX_2SV = (
    "https://en.help.roblox.com/hc/en-us/articles/212459863-Add-2-Step-Verification-to-Your-Account"
)
# read 2026-11-25: reset by an emailed link or a texted code, then sign in with the password.
_ROBLOX_RESET = "https://en.help.roblox.com/hc/en-us/articles/203313070-I-Forgot-My-Password"
# read 2026-11-25: the password, then a code from a text or an authenticator app.
_TWITCH_2FA = "https://help.twitch.tv/s/article/two-factor-authentication?language=en_US"
# read 2026-11-25: a six-character code by email at a sign-in from an unrecognized device.
_TWITCH_NEW_DEVICE = (
    "https://help.twitch.tv/s/article/new-device-and-location-verification?language=en_US"
)
# read 2026-11-25: the password is reset with a six-digit code sent by email.
_COINBASE_RESET = "https://help.coinbase.com/en/coinbase/managing-my-account/get-back-into-my-account/reset-my-password"
# read 2026-11-25: 2-step verification is required; security keys, passkeys, push, SMS and
# authenticator apps.
_COINBASE_2SV = "https://help.coinbase.com/en/coinbase/managing-my-account/get-back-into-my-account/2-step-verification-troubleshooting"
# read 2026-11-25: "Your username is your login", a password reset at ups.com/lasso/forgot,
# and Customer Service at 1-800-742-5877 ("we can dig into it for you").
_UPS_SUPPORT = "https://www.ups.com/us/en/support/contact-us"
FACTS: Mapping[str, Mapping[Capability, str]] = MappingProxyType(
    {
        "chase": {
            _K.EMAIL_SIGNIN_CODES: (
                "https://www.chase.com/digital/resources/privacy-security/security/how-you-can-protect"
            ),
            _K.FRAUD_ALERT_CALLS: (
                "https://www.chase.com/digital/resources/privacy-security/security/how-we-protect-you"
            ),
            _K.P2P_PAYMENTS: "https://www.chase.com/personal/zelle",
            _K.PASSWORD_SIGNIN: "https://www.chase.com/business/support/banking/online-banking",
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.REWARDS_POINTS: (
                "https://www.chase.com/personal/credit-cards/education/basics/how-chase-ultimate-rewards-works"
            ),
            _K.STATEMENTS: OWN_BUSINESS,
            _K.TWO_STEP: (
                "https://www.chase.com/digital/resources/privacy-security/security/how-you-can-protect"
            ),
        },
        "bankofamerica": {
            _K.EMAIL_SIGNIN_CODES: (
                "https://secure.bankofamerica.com/auth/security-center/main/?request_locale=en-us&returnSiteIndicator=GAIMW"
            ),
            _K.FRAUD_ALERT_CALLS: "https://web.bankofamerica.com/en/security/fraud-protection",
            _K.P2P_PAYMENTS: "https://info.bankofamerica.com/en/digital-banking/zelle",
            _K.PASSWORD_SIGNIN: (
                "https://www.bankofamerica.com/customer-service/contact-us/bank-of-america-login-issues/"
            ),
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.STATEMENTS: OWN_BUSINESS,
        },
        "wellsfargo": {
            _K.EMAIL_SIGNIN_CODES: (
                "https://www.wellsfargo.com/privacy-security/fraud/articles/two-factor-authentication"
            ),
            _K.FRAUD_ALERT_CALLS: (
                "https://www.wellsfargo.com/help/credit-cards/credit-card-alerts-faqs/"
            ),
            _K.P2P_PAYMENTS: "https://www.wellsfargo.com/mobile-online-banking/zelle/",
            _K.PASSWORD_SIGNIN: "https://www.wellsfargo.com/help/online-banking/",
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.STATEMENTS: OWN_BUSINESS,
            _K.VOICE_CODE_CALLS: (
                "https://www.wellsfargo.com/privacy-security/fraud/articles/two-factor-authentication"
            ),
        },
        "americanexpress": {
            _K.PASSWORD_SIGNIN: "https://www.americanexpress.com/en-us/account/password/recover",
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.STATEMENTS: OWN_BUSINESS,
        },
        "discover": {
            _K.PASSWORD_SIGNIN: (
                "https://www.discover.com/credit-cards/card-smarts/change-password-and-recover-user-id/"
            ),
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.STATEMENTS: OWN_BUSINESS,
            # read 2026-11-27: the number for calls from outside the U.S. "also appears on the
            # back of your Discover Card".
            _K.ABROAD_CARD_NUMBER: "https://www.discover.com/credit-cards/help-center/",
            # read 2026-11-27: "We do not offer the option to opt out of the call being
            # recorded."
            _K.CALLS_RECORDED: "https://www.discover.com/credit-cards/help-center/",
        },
        "paypal": {
            _K.MERCHANT_PAYMENTS: OWN_BUSINESS,
            _K.EMAIL_SIGNIN_CODES: (
                "https://history.paypal.com/us/cshelp/article/what-is-multi-factor-authentication-and-a-remembered-device-help1156"
            ),
            _K.P2P_PAYMENTS: OWN_BUSINESS,
            _K.PASSKEYS: "https://www.paypal.com/us/security",
            _K.PASSWORD_SIGNIN: (
                "https://www.paypal.com/us/cshelp/article/i-forgot-my-password-how-do-i-reset-it-help143"
            ),
            _K.PHONE_SUPPORT: "https://www.paypal.com/us/cshelp/contact-us",
            _K.TWO_STEP: (
                "https://history.paypal.com/us/cshelp/article/what-is-multi-factor-authentication-and-a-remembered-device-help1156"
            ),
            _K.VOICE_CODE_CALLS: (
                "https://history.paypal.com/us/cshelp/article/what-is-multi-factor-authentication-and-a-remembered-device-help1156"
            ),
        },
        "venmo": {
            _K.MERCHANT_PAYMENTS: OWN_BUSINESS,
            _K.CRYPTO: "https://venmo.com/about/crypto/",
            _K.LIVE_CHAT: "https://help.venmo.com/cs/articles/contact-us-vhel282",
            _K.NEW_SIGNIN_EMAIL: "https://help.venmo.com/cs/articles/login-security-vhel151",
            _K.P2P_PAYMENTS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: "https://help.venmo.com/cs/articles/signing-in-faq-vhel229",
            _K.TWO_STEP: "https://help.venmo.com/cs/articles/login-security-vhel151",
        },
        "cashapp": {
            _K.MERCHANT_PAYMENTS: OWN_BUSINESS,
            _K.CRYPTO: "https://cash.app/bitcoin",
            _K.P2P_PAYMENTS: OWN_BUSINESS,
            _K.PHONE_SUPPORT: "https://cash.app/security",
            # No PASSWORD_SIGNIN: it signs in with a code sent to the phone or email.
            # read 2026-11-25: monthly account statements in the app and at cash.app/account.
            _K.STATEMENTS: "https://cash.app/help/us/en-us/3055-view-account-statements",
        },
        "coinbase": {
            _K.AUTHENTICATOR_APP: _COINBASE_2SV,
            _K.CRYPTO: OWN_BUSINESS,
            _K.PASSKEYS: _COINBASE_2SV,
            _K.PASSWORD_SIGNIN: _COINBASE_RESET,
            _K.PHONE_SUPPORT: "https://www.coinbase.com/security",
            _K.RESET_CODE_EMAIL: _COINBASE_RESET,
            _K.TWO_STEP: "https://www.coinbase.com/security",
        },
        "robinhood": {
            _K.CRYPTO: OWN_BUSINESS,
            _K.PASSKEYS: "https://robinhood.com/us/en/support/articles/passkeys",
            _K.PASSWORD_SIGNIN: "https://robinhood.com/us/en/support/articles/change-your-password/",
            # No PHONE_SUPPORT: its published line "is for general information only and
            # account-specific questions must be addressed through in-app support"; account
            # help by phone is a call back the customer requests (same page).
            _K.SUPPORT_CALLBACK: (
                "https://robinhood.com/us/en/support/articles/how-to-contact-support/"
            ),
        },
        "ups": {
            _K.PASSWORD_SIGNIN: _UPS_SUPPORT,
            _K.PHONE_SUPPORT: _UPS_SUPPORT,
            _K.SHIPS_PARCELS: OWN_BUSINESS,
            _K.EMAIL_VERIFICATION_CODES: (
                "https://learningcenter-ihub.ups.com/Support/KB/create-user-account-on-ups-com"
            ),
        },
        "fedex": {
            _K.PASSWORD_SIGNIN: "https://www.fedex.com/en-us/report-fraud.html",
            _K.SHIPS_PARCELS: OWN_BUSINESS,
            _K.DELIVERY_PHOTO: "https://www.fedex.com/en-us/tracking/picture-proof-delivery.html",
            _K.EMAIL_SIGNIN_CODES: "https://www.fedex.com/en-us/report-fraud.html",
            _K.PHONE_SUPPORT: "https://www.fedex.com/en-us/customer-support.html",
            _K.SUPPORT_TICKETS: "https://www.fedex.com/en-us/customer-support.html",
            _K.TWO_STEP: "https://www.fedex.com/en-us/report-fraud.html",
        },
        "dhl": {
            _K.SHIPS_PARCELS: OWN_BUSINESS,
            # No PASSWORD_SIGNIN (read 2026-11-25): its portals are for "business customers
            # with DHL payment accounts" (www.dhl.com/us-en/home/login.html), and MyDHL+ and
            # DHL Express contact live on mydhl.express.dhl, not dhl.com; no phone line was
            # shown on that contact page without signing in.
        },
        "usps": {
            _K.PASSWORD_SIGNIN: (
                "https://faq.usps.com/articles/Knowledge/Multifactor-Authentication-MFA"
            ),
            _K.SHIPS_PARCELS: OWN_BUSINESS,
            _K.AUTHENTICATOR_APP: (
                "https://faq.usps.com/articles/Knowledge/Multifactor-Authentication-MFA"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://faq.usps.com/articles/Knowledge/Multifactor-Authentication-MFA"
            ),
            _K.PHONE_SUPPORT: "https://www.usps.com/help/contact-us.htm",
            _K.TWO_STEP: "https://faq.usps.com/articles/Knowledge/Multifactor-Authentication-MFA",
            # read 2026-11-27: Technical Support, for when "a website application or form
            # doesn't work properly".
            _K.TECH_SUPPORT_LINE: "https://www.usps.com/help/contact-us.htm",
        },
        "netflix": {
            # read 2026-11-25: 'Reset your password' and 'Password updated' emails.
            _K.CHANGE_EMAIL: "https://help.netflix.com/en/node/115009",
            # read 2026-11-25: the Manage Access and Devices page lists signed-in devices.
            _K.DEVICE_LIST: "https://help.netflix.com/en/node/128180",
            _K.EMAIL_SIGNIN_CODES: "https://help.netflix.com/en/node/529303577956964",
            _K.NEW_SIGNIN_EMAIL: "https://help.netflix.com/en/node/100775",
            # read 2026-11-25 (node/126425, cited before, says neither).
            _K.PASSWORD_SIGNIN: "https://help.netflix.com/en/node/365",
            _K.PHONE_SUPPORT: "https://help.netflix.com/en/node/33335",
            # read 2026-11-25: "Open the email and click the Reset your password button."
            _K.RESET_LINK_EMAIL: "https://help.netflix.com/en/node/365",
            _K.SAVED_CARD: "https://help.netflix.com/en/node/41049",
            _K.SUBSCRIPTION: OWN_BUSINESS,
            # read 2026-11-27: sign in to the app, tap Help, then Call.
            _K.IN_APP_CALL: "https://help.netflix.com/en/node/33335",
        },
        "spotify": {
            _K.FREE_TRIAL: "https://www.spotify.com/us/premium/",
            _K.PASSWORD_SIGNIN: "https://support.spotify.com/us/article/reset-password/",
            _K.RESET_LINK_EMAIL: "https://support.spotify.com/us/article/reset-password/",
            _K.SAVED_CARD: "https://support.spotify.com/us/article/change-payment-details/",
            _K.SUBSCRIPTION: OWN_BUSINESS,
        },
        # YouTube signs in with a Google Account (support.google.com/youtube/answer/69961),
        # so these are Google Account features, shown on Google's own account host
        # (organizations.Organization.services), and its security emails are Google's.
        "youtube": {
            _K.AUTHENTICATOR_APP: "https://support.google.com/accounts/answer/185839",
            _K.NEW_SIGNIN_EMAIL: "https://support.google.com/accounts/answer/2590353",
            _K.PASSWORD_SIGNIN: "https://support.google.com/accounts/answer/41078",
            _K.SUBSCRIPTION: "https://support.google.com/youtube/answer/6308116",
            _K.TWO_STEP: "https://support.google.com/accounts/answer/185839",
        },
        "twitch": {
            _K.AUTHENTICATOR_APP: _TWITCH_2FA,
            _K.EMAIL_SIGNIN_CODES: _TWITCH_NEW_DEVICE,
            _K.PASSWORD_SIGNIN: _TWITCH_2FA,
            _K.SUBSCRIPTION: OWN_BUSINESS,
            _K.TWO_STEP: _TWITCH_2FA,
        },
        "microsoft": {
            _K.ACCOUNT_RECOVERY: (
                "https://support.microsoft.com/account-billing/b19c02d1-a782-dee6-93c3-dc8113b20c42"
            ),
            _K.AI_PLAN: "https://www.microsoft.com/en-us/microsoft-365/try-premium",
            _K.AUTHENTICATOR_APP: "https://support.microsoft.com/en-us/help/12408",
            _K.BLOCKED_SIGNIN_EMAIL: "https://support.microsoft.com/en-us/help/13967",
            _K.CHANGE_EMAIL: (
                "https://support.microsoft.com/en-us/accounts-billing/security/can-i-trust-email-from-the-microsoft-account-team"
            ),
            _K.CLOUD_STORAGE: (
                "https://support.microsoft.com/en-us/onedrive/microsoft-storage-quotas"
            ),
            _K.DEVICE_MAKER: (
                "https://support.microsoft.com/en-us/surface/register-your-surface-or-xbox"
            ),
            _K.DEVICE_REPAIR: "https://www.microsoft.com/en-us/store/answer-desk",
            _K.E_SIGNATURE: (
                "https://learn.microsoft.com/en-us/microsoft-365/documentprocessing/esignature-create-request-word?view=o365-worldwide"
            ),
            _K.EMAIL_SIGNIN_CODES: "https://support.microsoft.com/en-us/help/12428",
            _K.FILE_SHARING: (
                "https://support.microsoft.com/en-us/office/share-onedrive-files-and-folders-9fcc2f7d-de0c-4cec-93b0-a82024800c07"
            ),
            _K.MAILBOX: (
                "https://support.microsoft.com/en-us/accounts-billing/manage/how-to-create-a-new-microsoft-account"
            ),
            _K.NEW_SIGNIN_EMAIL: "https://support.microsoft.com/en-us/help/13782",
            _K.PASSKEYS: "https://support.microsoft.com/en-us/help/12428",
            _K.PASSWORD_SIGNIN: (
                "https://support.microsoft.com/en-us/accounts-billing/manage/reset-a-forgotten-microsoft-account-password"
            ),
            _K.PHONE_SERVICE: (
                "https://learn.microsoft.com/en-us/microsoftteams/here-s-what-you-get-with-phone-system"
            ),
            # a verification code sent to the email or phone the customer selects
            _K.RESET_CODE_EMAIL: (
                "https://support.microsoft.com/en-us/accounts-billing/manage/reset-a-forgotten-microsoft-account-password"
            ),
            _K.SAVED_CARD: (
                "https://support.microsoft.com/en-us/accounts-billing/add-a-new-bank-or-credit-card-to-your-microsoft-account"
            ),
            _K.SUBSCRIPTION: "https://www.microsoft.com/en-us/microsoft-365/try-premium",
            _K.SUPPORT_CALLBACK: (
                "https://support.microsoft.com/en-us/support/get-help/get-help-for-microsoft-personal-account-users"
            ),
            _K.TWO_STEP: "https://support.microsoft.com/en-us/help/12408",
            _K.WORK_ACCOUNTS: (
                "https://support.microsoft.com/en-us/accounts-billing/subscriptions/sign-in-to-microsoft-365"
            ),
        },
        "google": {
            _K.ACCOUNT_RECOVERY: "https://support.google.com/accounts/answer/7682439",
            _K.AI_PLAN: "https://one.google.com/about/plans",
            _K.AUTHENTICATOR_APP: "https://support.google.com/accounts/answer/185839",
            _K.BLOCKED_SIGNIN_EMAIL: "https://support.google.com/accounts/answer/6063333",
            _K.CLOUD_STORAGE: "https://one.google.com/about/plans",
            _K.DEVICE_LIST: "https://support.google.com/accounts/answer/3067630",
            _K.E_SIGNATURE: "https://support.google.com/docs/answer/12315692",
            _K.FILE_SHARING: "https://support.google.com/drive/answer/2494822",
            _K.MAILBOX: "https://support.google.com/mail/answer/56256",
            _K.NEW_SIGNIN_EMAIL: "https://support.google.com/accounts/answer/2590353",
            _K.PASSKEYS: "https://support.google.com/accounts/answer/185839",
            _K.PASSWORD_SIGNIN: "https://support.google.com/accounts/answer/7299973",
            _K.PHONE_SERVICE: "https://support.google.com/voice/answer/115061",
            # No RESET_*_EMAIL: its cited page is account recovery, not a reset email.
            _K.SAVED_CARD: "https://support.google.com/accounts/answer/9244912",
            _K.STATUS_PAGE: "https://www.google.com/appsstatus/dashboard/",
            _K.SUBSCRIPTION: "https://one.google.com/about/plans",
            _K.SUPPORT_TICKETS: (
                "https://knowledge.workspace.google.com/admin/support/contact-google-workspace-support"
            ),
            _K.TWO_STEP: "https://support.google.com/accounts/answer/185839",
            _K.VOICE_CODE_CALLS: "https://support.google.com/accounts/answer/185839",
            _K.WORK_ACCOUNTS: (
                "https://knowledge.workspace.google.com/admin/support/contact-google-workspace-support"
            ),
            # read 2026-11-27: sign in to see storage; "Get more storage with Google One".
            _K.STORAGE_PLAN_PAGE: "https://support.google.com/drive/answer/6374270",
            # read 2026-11-27: "click Manage access"; "Remove access".
            _K.SHARING_ACCESS_PAGE: "https://support.google.com/drive/answer/2494822",
        },
        "apple": {
            _K.ACCOUNT_RECOVERY: "https://support.apple.com/en-us/118574",
            _K.CHANGE_EMAIL: "https://support.apple.com/en-us/102614",
            _K.CLOUD_STORAGE: "https://www.apple.com/icloud/",
            _K.DEVICE_LIST: "https://support.apple.com/en-us/102649",
            _K.DEVICE_MAKER: "https://www.apple.com/icloud/",
            _K.DEVICE_REPAIR: "https://www.apple.com/retail/geniusbar/",
            # Sign-in codes come from a trusted device, a text or a call, never email
            # (support.apple.com/en-us/102606). An address is verified by an emailed link
            # (support.apple.com/en-us/102409, 102529), not a code: no
            # EMAIL_VERIFICATION_CODES.
            _K.FILE_SHARING: "https://www.apple.com/icloud/",
            _K.MAILBOX: "https://www.apple.com/icloud/",
            _K.NEW_SIGNIN_EMAIL: "https://support.apple.com/en-us/102614",
            _K.PASSWORD_SIGNIN: "https://support.apple.com/en-us/102409",
            # read 2026-11-25: United States, 1-800-275-2273.
            _K.PHONE_SUPPORT: "https://support.apple.com/en-us/106932",
            # No RESET_*_EMAIL: 102409 says an email is sent, not whether it holds a link or
            # a code.
            _K.STATUS_PAGE: "https://www.apple.com/support/systemstatus/",
            _K.STORE_APPOINTMENTS: "https://www.apple.com/retail/geniusbar/",
            _K.SUBSCRIPTION: "https://www.apple.com/apple-one/",
            _K.TWO_STEP: "https://support.apple.com/en-us/102606",
            _K.VOICE_CODE_CALLS: "https://support.apple.com/en-us/102606",
        },
        "dropbox": {
            _K.AUTHENTICATOR_APP: (
                "https://help.dropbox.com/account-access/enable-2-factor-authentication"
            ),
            _K.CHANGE_EMAIL: (
                "https://help.dropbox.com/accounts-billing/security/unauthorized-account-information-changed"
            ),
            _K.CLOUD_STORAGE: "https://www.dropbox.com/plans",
            _K.DEVICE_LIST: "https://help.dropbox.com/security/device-list-remote-sign-out",
            _K.E_SIGNATURE: "https://help.dropbox.com/security/dropbox-sign-signer-access-codes",
            _K.E_SIGNATURE_ACCESS_CODE: (
                "https://help.dropbox.com/security/dropbox-sign-signer-access-codes"
            ),
            _K.EMAIL_SIGNIN_CODES: "https://help.dropbox.com/account-access/one-time-code",
            _K.FILE_SHARING: "https://help.dropbox.com/files-folders/share/share-with-others",
            _K.PASSKEYS: "https://help.dropbox.com/account-access/passkey-log-in",
            _K.PASSWORD_SIGNIN: "https://help.dropbox.com/security/password-reset",
            _K.RESET_LINK_EMAIL: "https://help.dropbox.com/security/password-reset",
            _K.SAVED_CARD: (
                "https://help.dropbox.com/accounts-billing/payments-billing/change-information"
            ),
            _K.STATEMENTS: (
                "https://help.dropbox.com/accounts-billing/payments-billing/billing-history"
            ),
            _K.STATUS_PAGE: "https://status.dropbox.com",
            _K.SUBSCRIPTION: "https://www.dropbox.com/plans",
            _K.SUPPORT_TICKETS: "https://help.dropbox.com/business/customer-support-levels",
            _K.TWO_STEP: "https://help.dropbox.com/account-access/enable-2-factor-authentication",
            _K.WORK_ACCOUNTS: "https://help.dropbox.com/business/customer-support-levels",
        },
        "box": {
            _K.AUTHENTICATOR_APP: "https://support.box.com/hc/en-us/articles/360043697154",
            _K.CLOUD_STORAGE: "https://www.box.com/pricing",
            _K.E_SIGNATURE: "https://www.box.com/pricing",
            _K.E_SIGNATURE_ACCESS_CODE: (
                "https://support.box.com/hc/en-us/articles/4406861109907-Additional-Recipient-Authentication"
            ),
            _K.FILE_SHARING: "https://support.box.com/hc/en-us/articles/360044195193",
            _K.NEW_SIGNIN_EMAIL: (
                "https://support.box.com/hc/en-us/articles/50230917740051-Login-activity-email-repeatedly-sent"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://support.box.com/hc/en-us/articles/360043695174-Logging-in-to-Box"
            ),
            _K.STATUS_PAGE: "https://support.box.com/hc/en-us/articles/24153084493715-Box-Status",
            _K.SUBSCRIPTION: "https://www.box.com/pricing",
            _K.TWO_STEP: "https://support.box.com/hc/en-us/articles/360043697154",
            _K.WORK_ACCOUNTS: "https://www.box.com/pricing",
        },
        "zoom": {
            _K.ACCOUNT_RECOVERY: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0084509"
            ),
            _K.AUTHENTICATOR_APP: (
                "https://www.zoom.com/en/blog/secure-your-zoom-account-with-two-factor-authentication"
            ),
            _K.CHANGE_EMAIL: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0062436"
            ),
            _K.DEVICE_LIST: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0077145"
            ),
            _K.MAILBOX: "https://www.zoom.com/en/products/email-calendar/",
            _K.PASSKEYS: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0083521"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0062436"
            ),
            _K.PHONE_SERVICE: "https://www.zoom.com/en/products/voip-phone/",
            # "You will receive a verification code in an email"; "reset-password links stay
            # valid for 24 hours"
            _K.RESET_CODE_EMAIL: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0062436"
            ),
            _K.RESET_LINK_EMAIL: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0062436"
            ),
            _K.SUBSCRIPTION: (
                "https://www.zoom.com/en/products/collaboration-tools/zoom-workplace-pro/"
            ),
            _K.TWO_STEP: (
                "https://www.zoom.com/en/blog/secure-your-zoom-account-with-two-factor-authentication"
            ),
            _K.VOICE_CODE_CALLS: (
                "https://www.zoom.com/en/blog/secure-your-zoom-account-with-two-factor-authentication"
            ),
            _K.WORK_ACCOUNTS: (
                "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0077145"
            ),
        },
        "okta": {
            _K.AUTHENTICATOR_APP: (
                "https://help.okta.com/en-us/content/topics/security/mfa/mfa-factors.htm"
            ),
            _K.CHANGE_EMAIL: (
                "https://help.okta.com/en-us/content/topics/security/healthinsight/notifications-changed-password.htm"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://help.okta.com/en-us/content/topics/security/mfa/mfa-factors.htm"
            ),
            _K.NEW_SIGNIN_EMAIL: (
                "https://help.okta.com/en-us/content/topics/security/healthinsight/notifications-signon.htm"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://help.okta.com/en-us/content/topics/security/healthinsight/notifications-changed-password.htm"
            ),
            _K.STATUS_PAGE: "https://status.okta.com",
            _K.TWO_STEP: "https://help.okta.com/en-us/content/topics/security/mfa/mfa-factors.htm",
            _K.VOICE_CODE_CALLS: (
                "https://help.okta.com/en-us/content/topics/security/mfa/mfa-factors.htm"
            ),
            _K.WORK_ACCOUNTS: (
                "https://help.okta.com/en-us/content/topics/security/mfa/mfa-factors.htm"
            ),
        },
        "github": {
            _K.AI_PLAN: "https://docs.github.com/en/copilot/concepts/billing/individual-plans",
            _K.AUTHENTICATOR_APP: (
                "https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication"
            ),
            _K.DEVICE_CODE_SIGNIN: (
                "https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps"
            ),
            _K.DEVICE_LIST: (
                "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/viewing-and-managing-your-sessions"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/verifying-new-devices-when-signing-in"
            ),
            _K.PASSKEYS: (
                "https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/updating-your-github-access-credentials"
            ),
            _K.RESET_LINK_EMAIL: (
                "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/updating-your-github-access-credentials"
            ),
            _K.SUBSCRIPTION: "https://docs.github.com/en/copilot/concepts/billing/individual-plans",
            _K.SUPPORT_TICKETS: (
                "https://docs.github.com/en/support/contacting-github-support/creating-a-support-ticket"
            ),
            _K.TWO_STEP: (
                "https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication"
            ),
            _K.WORK_ACCOUNTS: (
                "https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/understanding-iam-for-enterprises/about-enterprise-managed-users"
            ),
            # read 2026-11-27: "the person receives an email with an invitation link".
            _K.ADMIN_INVITATION_EMAIL: (
                "https://docs.github.com/en/organizations/managing-membership-in-your-organization/inviting-users-to-join-your-organization"
            ),
        },
        "facebook": {
            _K.ACCOUNT_RECOVERY: "https://www.facebook.com/help/105487009541643",
            _K.ACCOUNT_STATUS: "https://facebook.com/help/1392616391875085/",
            _K.AUTHENTICATOR_APP: "https://www.facebook.com/help/148233965247823",
            _K.DEVICE_LIST: "https://www.facebook.com/help/211990645501187",
            _K.NEW_SIGNIN_EMAIL: "https://www.facebook.com/help/1200773850272982",
            _K.PASSKEYS: "https://www.facebook.com/help/148233965247823",
            _K.PASSWORD_SIGNIN: "https://www.facebook.com/help/213395615347144",
            # "get a reset link sent to your email"; "the confirmation code that was sent to
            # your email"
            _K.RESET_CODE_EMAIL: "https://www.facebook.com/help/213395615347144",
            _K.RESET_LINK_EMAIL: "https://www.facebook.com/help/213395615347144",
            _K.TWO_STEP: "https://www.facebook.com/help/148233965247823",
        },
        "instagram": {
            _K.ACCOUNT_RECOVERY: "https://help.instagram.com/149494825257596",
            _K.ACCOUNT_STATUS: "https://help.instagram.com/338481628002750/",
            _K.AUTHENTICATOR_APP: "https://help.instagram.com/1582474155197965",
            _K.PASSKEYS: "https://www.meta.com/help/meta-account/1991801474748071/",
            _K.PASSWORD_SIGNIN: "https://help.instagram.com/231141655544451/",
            # No RESET_*_EMAIL: its page renders no text to read whether a link or a code.
            _K.TWO_STEP: "https://help.instagram.com/1124604297705184/",
        },
        "whatsapp": {
            _K.ACCOUNT_RECOVERY: "https://faq.whatsapp.com/1131652977717250",
            _K.DEVICE_LIST: "https://faq.whatsapp.com/1428782138011916/?cms_platform=web",
            _K.EMAIL_VERIFICATION_CODES: "https://faq.whatsapp.com/1082491466048496",
            _K.PASSKEYS: "https://faq.whatsapp.com/1095301557782068/?locale=en_US",
            _K.SUPPORT_TICKETS: "https://faq.whatsapp.com/854037192262196/?cms_platform=web",
            # No TWO_STEP or PASSWORD_SIGNIN: it signs in with a code sent by SMS or a call
            # (faq.whatsapp.com/1131652977717250), and its two-step verification is a PIN asked
            # when the number is registered again, not a second step after a password.
            _K.VOICE_CODE_CALLS: "https://faq.whatsapp.com/1131652977717250",
        },
        "tiktok": {
            _K.ACCOUNT_STATUS: (
                "https://www.tiktok.com/en/safety-hc/account-and-user-safety/content-violations-and-bans"
            ),
            _K.DEVICE_LIST: (
                "https://www.tiktok.com/safety/en/tools-and-guides/privacy-and-security-on-tiktok"
            ),
            _K.PASSKEYS: "https://support.tiktok.com/en/log-in-troubleshoot/log-in",
            # read 2026-11-25: reset the password, then "log back in using your new password".
            _K.PASSWORD_SIGNIN: (
                "https://support.tiktok.com/en/log-in-troubleshoot/log-in/reset-password"
            ),
            _K.TWO_STEP: (
                "https://www.tiktok.com/safety/en/tools-and-guides/privacy-and-security-on-tiktok"
            ),
        },
        "snapchat": {
            _K.ACCOUNT_RECOVERY: (
                "https://help.snapchat.com/hc/en-us/articles/23102718270996-I-can-t-access-my-account"
            ),
            _K.AUTHENTICATOR_APP: (
                "https://help.snapchat.com/hc/en-us/articles/7012345351700-How-do-I-set-up-Two-Factor-Authentication-2FA-on-Snapchat-with-an-authentication-app"
            ),
            _K.BLOCKED_SIGNIN_EMAIL: (
                "https://help.snapchat.com/hc/en-gb/articles/45269894320404-I-got-a-sign-in-alert-I-didn-t-request"
            ),
            _K.DEVICE_LIST: (
                "https://help.snapchat.com/hc/en-us/articles/7012304746644-What-steps-can-I-take-to-help-protect-my-security-and-safety-on-Snapchat"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://help.snapchat.com/hc/en-us/articles/44906175841556-I-can-t-receive-my-code-to-log-into-Snapchat"
            ),
            _K.NEW_SIGNIN_EMAIL: (
                "https://help.snapchat.com/hc/en-gb/articles/45269894320404-I-got-a-sign-in-alert-I-didn-t-request"
            ),
            _K.PASSKEYS: (
                "https://help.snapchat.com/hc/en-us/articles/7012304746644-What-steps-can-I-take-to-help-protect-my-security-and-safety-on-Snapchat"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://help.snapchat.com/hc/en-us/articles/7012348977684-I-forgot-my-password-How-do-I-reset-it"
            ),
            _K.RESET_LINK_EMAIL: (
                "https://help.snapchat.com/hc/en-us/articles/7012348977684-I-forgot-my-password-How-do-I-reset-it"
            ),
            _K.SUPPORT_TICKETS: (
                "https://help.snapchat.com/hc/en-us/articles/23102718270996-I-can-t-access-my-account"
            ),
            _K.TWO_STEP: (
                "https://help.snapchat.com/hc/en-us/articles/7012345351700-How-do-I-set-up-Two-Factor-Authentication-2FA-on-Snapchat-with-an-authentication-app"
            ),
        },
        "linkedin": {
            _K.ACCOUNT_RECOVERY: (
                "https://www.linkedin.com/help/linkedin/answer/a1342692/verify-your-identity-to-recover-account-access?lang=en"
            ),
            _K.AUTHENTICATOR_APP: "https://www.linkedin.com/help/linkedin/answer/a1358878",
            _K.CHANGE_EMAIL: "https://www.linkedin.com/help/linkedin/answer/a1382101",
            _K.DEVICE_LIST: "https://www.linkedin.com/help/linkedin/answer/a1342354",
            _K.EMAIL_SIGNIN_CODES: (
                "https://www.linkedin.com/help/linkedin/answer/a1339220/security-verification-when-signing-in?lang=en"
            ),
            # With two-step verification on, an email at each sign-in from a new device or
            # browser (read 2026-11-25); without it, a warning email about an unusual access
            # location (www.linkedin.com/help/linkedin/answer/a1337273, read 2026-11-25).
            _K.NEW_SIGNIN_EMAIL: "https://www.linkedin.com/help/linkedin/answer/a1375117",
            _K.PASSKEYS: "https://www.linkedin.com/help/linkedin/answer/a1621596",
            _K.PASSWORD_SIGNIN: "https://www.linkedin.com/help/linkedin/answer/a1382101",
            _K.RESET_CODE_EMAIL: "https://www.linkedin.com/help/linkedin/answer/a1382101",
            _K.SUPPORT_TICKETS: "https://www.linkedin.com/help/linkedin/answer/a554153",
            _K.TWO_STEP: "https://www.linkedin.com/help/linkedin/answer/a1358878",
        },
        "amazon": {
            _K.DELIVERY_PHOTO: (
                "https://www.amazon.com/gp/help/customer/display.html?nodeId=GEE76GMYKN4HEYLK"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://www.amazon.com/gp/help/customer/display.html?nodeId=G9MX9LXNWXFKMJYU"
            ),
            _K.MARKETPLACE_SALES: "https://sell.amazon.com/",
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSKEYS: (
                "https://www.aboutamazon.com/news/retail/amazon-passwordless-sign-in-passkey"
            ),
            _K.PHONE_SUPPORT: (
                "https://www.amazon.com/gp/help/customer/display.html?nodeId=G9MX9LXNWXFKMJYU"
            ),
            _K.SUBSCRIPTION: (
                "https://www.aboutamazon.com/news/retail/prime-membership-cost-benefits"
            ),
            _K.TWO_STEP: (
                "https://www.amazon.com/gp/help/customer/display.html?nodeId=G9MX9LXNWXFKMJYU"
            ),
        },
        "target": {
            _K.ORDERS: OWN_BUSINESS,
            # read 2026-11-25: "Add a passkey to your account to sign in", and "call Target.com
            # Guest Services at 1-800-591-3869" to reset a locked account.
            _K.PASSKEYS: "https://www.target.com/help/article/000062263",
            _K.PHONE_SUPPORT: "https://www.target.com/help/article/000062263",
            _K.PASSWORD_SIGNIN: (
                "https://www.target.com/help/articles/target-account/reset-password"
            ),
            _K.SUBSCRIPTION: "https://www.target.com/help/article/000200047",
            # read 2026-11-27: "If your account is locked, call Target.com Guest Services".
            _K.LOCKED_ACCOUNT_CALL: "https://www.target.com/help/article/000062263",
        },
        "ebay": {
            _K.AUTHENTICATOR_APP: (
                "https://www.ebay.com/help/account/account-safety/protecting-account?id=4872"
            ),
            _K.MARKETPLACE_SALES: OWN_BUSINESS,
            _K.NEW_SIGNIN_EMAIL: (
                "https://www.ebay.com/help/account/account-safety/protecting-account?id=4872"
            ),
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSKEYS: (
                "https://www.ebay.com/help/account/account-safety/protecting-account?id=4872"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://www.ebay.com/help/account/account-safety/protecting-account?id=4872"
            ),
            _K.TWO_STEP: (
                "https://www.ebay.com/help/account/account-safety/protecting-account?id=4872"
            ),
        },
        "etsy": {
            _K.AUTHENTICATOR_APP: (
                "https://help.etsy.com/hc/en-us/articles/115015569567-How-to-Make-Your-Account-More-Secure"
            ),
            _K.MARKETPLACE_SALES: OWN_BUSINESS,
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: (
                "https://help.etsy.com/hc/en-us/articles/115015569567-How-to-Make-Your-Account-More-Secure"
            ),
            _K.SUPPORT_CALLBACK: (
                "https://help.etsy.com/hc/en-us/articles/115013375488-How-to-Contact-Etsy-Support"
            ),
            _K.SUPPORT_TICKETS: (
                "https://help.etsy.com/hc/en-us/articles/115013375488-How-to-Contact-Etsy-Support"
            ),
            _K.TWO_STEP: (
                "https://help.etsy.com/hc/en-us/articles/115015569567-How-to-Make-Your-Account-More-Secure"
            ),
        },
        "verizon": {
            _K.PASSWORD_SIGNIN: (
                "https://www.verizon.com/about/news/how-secure-your-my-verizon-account-and-device"
            ),
            _K.PHONE_SERVICE: OWN_BUSINESS,
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            # No RESET_*_EMAIL: its page says "follow the prompts in the email", not whether
            # they are a link or a code.
            _K.STATEMENTS: OWN_BUSINESS,
            _K.STORE_APPOINTMENTS: (
                "https://verizon.com/articles/make-your-in-store-appointments-with-my-verizon"
            ),
            _K.SUBSCRIPTION: OWN_BUSINESS,
            _K.TWO_STEP: "https://www.verizon.com/support/keeping-your-account-safe-faqs/",
        },
        "atandt": {
            # Sign-in codes go to the wireless number; email is offered only at setup.
            _K.EMAIL_VERIFICATION_CODES: (
                "https://www.att.com/support/article/my-account/KM1011822/"
            ),
            _K.PASSWORD_SIGNIN: "https://www.att.com/support/article/my-account/KM1008941/",
            _K.PHONE_SERVICE: OWN_BUSINESS,
            _K.PHONE_SUPPORT: OWN_BUSINESS,
            _K.STATEMENTS: OWN_BUSINESS,
            _K.STORE_APPOINTMENTS: (
                "https://www.att.com/support/article/internet/KM1046993?svc=internet"
            ),
            _K.SUBSCRIPTION: OWN_BUSINESS,
            _K.TWO_STEP: "https://www.att.com/support/article/my-account/KM1011822/",
        },
        "adp": {
            _K.PASSWORD_SIGNIN: (
                "https://www.adp.com/contact-us/support-for-employees/adp-login-help"
            ),
            _K.WORK_ACCOUNTS: OWN_BUSINESS,
        },
        "gusto": {
            _K.AUTHENTICATOR_APP: (
                "https://support.gusto.com/article/106622317100000/Set-up-and-manage-2-step-verification"
            ),
            _K.CHANGE_EMAIL: (
                "https://support.gusto.com/article/102018295100000/manage-your-notification-settings-for-us-employees-or-contractors"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://support.gusto.com/employees-contractors/employee-accounts/employee-account-settings/1000096421/Reset-your-password-or-recover-your-email-address.htm"
            ),
            # No RESET_*_EMAIL: its reset page refuses automated reading, so whether the email
            # holds a link or a code is unconfirmed.
            _K.SUPPORT_CALLBACK: (
                "https://support.gusto.com/article/115266364100000/contact-gusto-support"
            ),
            _K.SUPPORT_TICKETS: (
                "https://support.gusto.com/article/115266364100000/contact-gusto-support"
            ),
            _K.TWO_STEP: (
                "https://support.gusto.com/article/106622317100000/Set-up-and-manage-2-step-verification"
            ),
            _K.WORK_ACCOUNTS: OWN_BUSINESS,
        },
        "paychex": {
            _K.PASSWORD_SIGNIN: (
                "https://www.paychex.com/support/paychex-flex-reset-login-credentials"
            ),
            _K.TWO_STEP: "https://www.paychex.com/corporate/security",
            _K.WORK_ACCOUNTS: OWN_BUSINESS,
        },
        "intuit": {
            _K.AUTHENTICATOR_APP: (
                "https://quickbooks.intuit.com/learn-support/en-us/intuit-account-settings/turn-on-or-turn-off-two-step-verification/00/185808"
            ),
            _K.EMAIL_SIGNIN_CODES: (
                "https://quickbooks.intuit.com/learn-support/en-us/intuit-account-settings/turn-on-or-turn-off-two-step-verification/00/185808"
            ),
            _K.PASSWORD_SIGNIN: (
                "https://quickbooks.intuit.com/learn-support/en-us/intuit-account-settings/turn-on-or-turn-off-two-step-verification/00/185808"
            ),
            _K.SUPPORT_CALLBACK: (
                "https://quickbooks.intuit.com/learn-support/en-us/help-article/customer-relationship/help-quickbooks-products-services/L2f6qs6An_US_en_US"
            ),
            _K.TAX_SOFTWARE: OWN_BUSINESS,
            _K.TWO_STEP: (
                "https://quickbooks.intuit.com/learn-support/en-us/intuit-account-settings/turn-on-or-turn-off-two-step-verification/00/185808"
            ),
            # read 2026-11-27: "you'll see its status on the Tax Home screen of your account";
            # "We'll also send you emails letting you know when your e-file status changes."
            _K.EFILE_STATUS_PAGE: (
                "https://ttlc.intuit.com/turbotax-support/en-us/help-article/electronic-filing/check-e-file-status/L9XhHDPtD_US_en_US"
            ),
        },
        "steam": {
            _K.EMAIL_SIGNIN_CODES: "https://help.steampowered.com/en/faqs/view/06B0-26E6-2CF8-254C",
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: "https://help.steampowered.com/en/wizard/HelpWithLoginInfo",
            _K.REWARDS_POINTS: "https://help.steampowered.com/en/wizard/HelpWithPoints",
            _K.TWO_STEP: "https://help.steampowered.com/en/faqs/view/06B0-26E6-2CF8-254C",
        },
        "playstation": {
            _K.AUTHENTICATOR_APP: "https://www.playstation.com/en-us/support/account/2sv-login/",
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSKEYS: "https://www.playstation.com/en-us/support/account/2sv-login/",
            _K.PASSWORD_SIGNIN: "https://www.playstation.com/en-us/support/account/",
            _K.RESET_LINK_EMAIL: "https://www.playstation.com/en-us/support/account/",
            _K.SUBSCRIPTION: "https://www.playstation.com/en-us/ps-plus/",
            _K.TWO_STEP: "https://www.playstation.com/en-us/support/account/2sv-login/",
        },
        "roblox": {
            _K.AUTHENTICATOR_APP: _ROBLOX_2SV,
            _K.EMAIL_SIGNIN_CODES: _ROBLOX_2SV,
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSKEYS: _ROBLOX_2SV,
            _K.PASSWORD_SIGNIN: _ROBLOX_RESET,
            _K.RESET_LINK_EMAIL: _ROBLOX_RESET,
            _K.TWO_STEP: _ROBLOX_2SV,
        },
        "norton": {
            _K.AUTHENTICATOR_APP: (
                "https://support.norton.com/sp/en/us/uhd/all/solutions/v100023155"
            ),
            _K.PASSWORD_SIGNIN: "https://support.norton.com/sp/en/us/uhd/all/solutions/v100023155",
            # read 2026-11-25: a verbal passcode confirms "the identity of the person calling"
            # when "speaking with a Norton Member Service & Support agent by phone".
            _K.PHONE_SUPPORT: (
                "https://support.norton.com/sp/en/us/home/current/solutions/v126243196"
            ),
            _K.SUBSCRIPTION: OWN_BUSINESS,
            _K.TWO_STEP: "https://support.norton.com/sp/en/us/uhd/all/solutions/v100023155",
        },
        "mcafee": {
            _K.SUBSCRIPTION: OWN_BUSINESS,
            # Its support articles and contact page render only by script (read 2026-11-25:
            # "Loading..."), so no sign-in or phone fact is confirmed. Its scam page says "We'll
            # never call to ask you to pay for Customer Service" (www.mcafee.com/en-us/
            # cyber-scam/customer-scam-awareness.html), which does not say it never calls.
        },
        "uber": {
            _K.AUTHENTICATOR_APP: "https://help.uber.com/h/b8bb9152-8c91-4f49-83c4-35cf2e1dcf72",
            _K.BOOKINGS: "https://www.uber.com/us/en/ride/how-it-works/reserve/",
            _K.LOCAL_DELIVERY: OWN_BUSINESS,
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: (
                "https://help.uber.com/riders/article/i-forgot-my-password?nodeId=dab10e0a-37a8-41df-834f-30995d23a090"
            ),
            _K.SUBSCRIPTION: "https://www.uber.com/us/en/u/uber-one/",
            _K.TWO_STEP: "https://help.uber.com/h/b8bb9152-8c91-4f49-83c4-35cf2e1dcf72",
            _K.WORK_ACCOUNTS: "https://www.uber.com/us/en/business/",
        },
        "airbnb": {
            _K.BOOKINGS: OWN_BUSINESS,
            _K.EMAIL_SIGNIN_CODES: "https://www.airbnb.com/help/article/3530",
            _K.LIVE_CHAT: "https://www.airbnb.com/help/article/4237",
            _K.PASSWORD_SIGNIN: "https://www.airbnb.com/help/article/3530",
            _K.PHONE_SUPPORT: "https://www.airbnb.com/help/article/4237",
            _K.TWO_STEP: "https://www.airbnb.com/help/article/2842",
        },
        "doordash": {
            _K.EMAIL_VERIFICATION_CODES: (
                "https://help.doordash.com/en-us/consumers/article/how-do-i-verify-my-account"
            ),
            _K.LIVE_CHAT: (
                "https://help.doordash.com/consumers/s/article/How-do-I-contact-DoorDash-Support"
            ),
            _K.LOCAL_DELIVERY: OWN_BUSINESS,
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: (
                "https://help.doordash.com/en-us/consumers/article/received-a-password-reset-required-email-from-doordash"
            ),
            _K.PHONE_SUPPORT: (
                "https://help.doordash.com/consumers/s/article/How-do-I-contact-DoorDash-Support"
            ),
        },
        "instacart": {
            _K.LOCAL_DELIVERY: OWN_BUSINESS,
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: "https://www.instacart.com/forgot-password",
            _K.SUBSCRIPTION: "https://www.instacart.com/instacart-plus",
        },
        "ticketmaster": {
            _K.BOOKINGS: OWN_BUSINESS,
            _K.EMAIL_VERIFICATION_CODES: (
                "https://help.ticketmaster.com/hc/en-us/articles/9782182310545"
            ),
            _K.ORDERS: OWN_BUSINESS,
            _K.PASSWORD_SIGNIN: (
                "https://help.ticketmaster.com/hc/en-us/articles/9611941002641-How-do-I-reset-my-account-password"
            ),
            # a one-time code by text or email, entered on the site
            _K.RESET_CODE_EMAIL: (
                "https://help.ticketmaster.com/hc/en-us/articles/9611941002641-How-do-I-reset-my-account-password"
            ),
            # No TWO_STEP: its texted code is "for certain actions in your account"
            # (help.ticketmaster.com/hc/en-us/articles/29329747130641), not a step at sign-in.
        },
    }
)


def _check(facts: Mapping[str, Mapping[Capability, str]]) -> None:
    for org_id, sources in facts.items():
        for capability, source in sources.items():
            if source == OWN_BUSINESS:
                if capability not in OWN_BUSINESS_CAPABILITIES:
                    raise ValueError(f"{org_id}: {capability} needs the page that states it")
            elif not source.startswith("https://"):
                raise ValueError(f"{org_id}: {capability} names an https page")


_check(FACTS)
