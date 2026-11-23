"""What a generated scenario is about, and the details that make each one different.

The plan picks one pretext that fits the organization's sector, the channel and the
answer, preferring pretexts that naturally carry the indicators the learner keeps
missing. For phishing it also picks how the attacker's lookalike domain is made. Names,
mailboxes and caller ids are drawn here too, so two scenarios rarely share them; the model
is told to use them as given.
"""

from dataclasses import dataclass
from random import Random

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import Sector

_ALL_SECTORS = frozenset(Sector)
_EMAIL = ScenarioType.EMAIL
_VOICE = ScenarioType.VOICE
_WEB = ScenarioType.WEB
_I = IndicatorCategory


@dataclass(frozen=True, slots=True)
class Pretext:
    story: str  # one sentence: what the message is about, written about "the company"
    verdict: Verdict
    channels: frozenset[ScenarioType]
    sectors: frozenset[Sector] = _ALL_SECTORS
    indicators: frozenset[IndicatorCategory] = frozenset()  # signs it naturally carries


def _phish(
    story: str,
    channels: set[ScenarioType],
    indicators: set[IndicatorCategory],
    sectors: set[Sector] | None = None,
) -> Pretext:
    return Pretext(
        story,
        Verdict.PHISHING,
        frozenset(channels),
        frozenset(sectors) if sectors else _ALL_SECTORS,
        frozenset(indicators),
    )


def _legit(story: str, channels: set[ScenarioType], sectors: set[Sector] | None = None) -> Pretext:
    return Pretext(
        story,
        Verdict.LEGITIMATE,
        frozenset(channels),
        frozenset(sectors) if sectors else _ALL_SECTORS,
    )


_S = Sector
PRETEXTS: tuple[Pretext, ...] = (
    # Any sector
    _phish(
        "an alert about a sign in from an unrecognized device that pushes the learner to "
        "secure the account right away",
        {_EMAIL, _WEB, _VOICE},
        {_I.URGENCY_OR_THREAT, _I.CREDENTIAL_REQUEST, _I.LOOKALIKE_DOMAIN, _I.SUSPICIOUS_LINK},
    ),
    _phish(
        "a notice that the account will be locked within 24 hours unless the learner "
        "verifies their details",
        {_EMAIL, _WEB},
        {
            _I.URGENCY_OR_THREAT,
            _I.CREDENTIAL_REQUEST,
            _I.SENDER_MISMATCH,
            _I.SUSPICIOUS_LINK,
            _I.POOR_GRAMMAR_OR_FORMATTING,
        },
    ),
    _phish(
        "a caller claiming to be from the company's security team who asks the learner to "
        "read back the one-time code that was just texted to them",
        {_VOICE},
        {_I.CREDENTIAL_REQUEST, _I.IMPERSONATION, _I.URGENCY_OR_THREAT, _I.SENDER_MISMATCH},
    ),
    _phish(
        "an attached 'account statement' or 'invoice' file the learner is told to open",
        {_EMAIL},
        {_I.UNEXPECTED_ATTACHMENT, _I.SENDER_MISMATCH, _I.IMPERSONATION},
    ),
    _legit(
        "a confirmation of a change the learner just made, such as a new password or a new "
        "email address, that says to contact the company through its official site if it "
        "was not them",
        {_EMAIL},
    ),
    _legit(
        "a routine notice, such as updated terms of service or a monthly summary, that asks "
        "for nothing",
        {_EMAIL},
    ),
    _legit("the company's normal sign in page on its true domain", {_WEB}),
    _legit(
        "a call returning a support request the learner opened, which asks for no codes, "
        "passwords or payment and suggests calling back on the number on the official site",
        {_VOICE},
    ),
    # Banks and cards
    _phish(
        "a large card purchase flagged as suspicious, asking the learner to confirm their "
        "identity to cancel it",
        {_EMAIL, _WEB, _VOICE},
        {_I.URGENCY_OR_THREAT, _I.CREDENTIAL_REQUEST, _I.IMPERSONATION},
        {_S.BANK},
    ),
    _phish(
        "the 'fraud department' telling the learner to move their money to a 'safe account' "
        "while the problem is fixed",
        {_VOICE},
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT, _I.IMPERSONATION},
        {_S.BANK},
    ),
    _legit(
        "a notice that the monthly statement is ready to view after signing in as usual",
        {_EMAIL},
        {_S.BANK, _S.TELECOM},
    ),
    _legit(
        "an automated fraud alert call that asks the learner to confirm a recent purchase by "
        "pressing 1 for yes or 2 for no, without asking for any code, PIN or account number",
        {_VOICE},
        {_S.BANK},
    ),
    # Payments and money apps
    _phish(
        "a payment the learner supposedly received that they must 'accept' by signing in "
        "or paying a small fee",
        {_EMAIL, _WEB},
        {_I.TOO_GOOD_TO_BE_TRUE, _I.SUSPICIOUS_LINK, _I.PAYMENT_OR_GIFT_CARD_REQUEST},
        {_S.PAYMENT},
    ),
    _phish(
        "a refund 'sent by mistake' that the learner is asked to send back",
        {_VOICE, _EMAIL},
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT, _I.IMPERSONATION},
        {_S.PAYMENT, _S.BANK},
    ),
    _legit(
        "a receipt for a payment the learner made to a named friend or shop",
        {_EMAIL},
        {_S.PAYMENT, _S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS, _S.STREAMING, _S.GAMING},
    ),
    # Parcels and post
    _phish(
        "a parcel held for a small unpaid customs or redelivery fee",
        {_EMAIL, _WEB, _VOICE},
        {
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.URGENCY_OR_THREAT,
            _I.SUSPICIOUS_LINK,
            _I.LOOKALIKE_DOMAIN,
        },
        {_S.DELIVERY},
    ),
    _legit(
        "a shipping update with a tracking number for an order the learner placed",
        {_EMAIL, _WEB},
        {_S.DELIVERY, _S.RETAIL},
    ),
    _legit(
        "an automated call confirming tomorrow's delivery window for a parcel",
        {_VOICE},
        {_S.DELIVERY},
    ),
    # Subscriptions
    _phish(
        "a failed subscription payment that must be updated today to keep access",
        {_EMAIL, _WEB},
        {
            _I.PAYMENT_OR_GIFT_CARD_REQUEST,
            _I.URGENCY_OR_THREAT,
            _I.LOOKALIKE_DOMAIN,
            _I.SUSPICIOUS_LINK,
        },
        {_S.STREAMING, _S.ONLINE_ACCOUNT, _S.TELECOM, _S.SECURITY_SOFTWARE, _S.GAMING},
    ),
    _phish(
        "an auto-renewal 'invoice' for several hundred dollars with a phone number to call "
        "to cancel it",
        {_EMAIL, _VOICE},
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT, _I.IMPERSONATION},
        {_S.SECURITY_SOFTWARE, _S.ONLINE_ACCOUNT, _S.STREAMING},
    ),
    _legit(
        "a reminder that the subscription renews next week at the usual price, with no "
        "action needed",
        {_EMAIL},
        {_S.STREAMING, _S.SECURITY_SOFTWARE, _S.ONLINE_ACCOUNT},
    ),
    # Online accounts
    _phish(
        "storage almost full or a shared document waiting, and the learner must sign in to "
        "keep files or view it",
        {_EMAIL, _WEB},
        {
            _I.CREDENTIAL_REQUEST,
            _I.SUSPICIOUS_LINK,
            _I.LOOKALIKE_DOMAIN,
            _I.UNEXPECTED_ATTACHMENT,
        },
        {_S.ONLINE_ACCOUNT},
    ),
    _phish(
        "a 'support technician' saying the learner's computer is infected and asking for "
        "remote access or a payment to fix it",
        {_VOICE},
        {_I.IMPERSONATION, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT},
        {_S.ONLINE_ACCOUNT, _S.SECURITY_SOFTWARE},
    ),
    _legit(
        "a document shared by a named colleague the learner is working with",
        {_EMAIL},
        {_S.ONLINE_ACCOUNT},
    ),
    # Social
    _phish(
        "a copyright or policy violation report threatening to remove the account unless "
        "the learner appeals by signing in",
        {_EMAIL, _WEB},
        {_I.URGENCY_OR_THREAT, _I.CREDENTIAL_REQUEST, _I.LOOKALIKE_DOMAIN, _I.IMPERSONATION},
        {_S.SOCIAL},
    ),
    _phish(
        "an offer of a verified badge or a cash prize for being a top follower",
        {_EMAIL, _WEB},
        {_I.TOO_GOOD_TO_BE_TRUE, _I.CREDENTIAL_REQUEST, _I.SUSPICIOUS_LINK},
        {_S.SOCIAL, _S.GAMING},
    ),
    _legit(
        "a summary of notifications the learner missed this week",
        {_EMAIL},
        {_S.SOCIAL},
    ),
    # Retail
    _phish(
        "a gift card prize or customer survey reward that needs card details for 'shipping'",
        {_EMAIL, _WEB},
        {_I.TOO_GOOD_TO_BE_TRUE, _I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.SUSPICIOUS_LINK},
        {_S.RETAIL, _S.TELECOM, _S.TRAVEL_AND_DELIVERY_APPS},
    ),
    _phish(
        "a caller about an expensive order the learner did not place, offering to cancel it "
        "once the learner confirms their account",
        {_VOICE},
        {_I.IMPERSONATION, _I.CREDENTIAL_REQUEST, _I.PAYMENT_OR_GIFT_CARD_REQUEST},
        {_S.RETAIL, _S.PAYMENT},
    ),
    _legit(
        "an order confirmation for something the learner bought, with the order number",
        {_EMAIL, _WEB},
        {_S.RETAIL, _S.TRAVEL_AND_DELIVERY_APPS},
    ),
    # Telecom
    _phish(
        "an overdue bill with service cut off today unless it is paid with gift cards or "
        "through a link",
        {_EMAIL, _VOICE},
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT, _I.IMPERSONATION},
        {_S.TELECOM},
    ),
    # Payroll
    _phish(
        "a request to update direct deposit details before payroll runs",
        {_EMAIL, _WEB},
        {_I.CREDENTIAL_REQUEST, _I.URGENCY_OR_THREAT, _I.SENDER_MISMATCH},
        {_S.PAYROLL},
    ),
    _phish(
        "an attached 'salary adjustment' document to open",
        {_EMAIL},
        {_I.UNEXPECTED_ATTACHMENT, _I.TOO_GOOD_TO_BE_TRUE, _I.SENDER_MISMATCH},
        {_S.PAYROLL},
    ),
    _legit(
        "a notice that this month's pay statement is available in the usual portal",
        {_EMAIL, _WEB},
        {_S.PAYROLL},
    ),
    _legit(
        "a call from the payroll provider's support team returning the learner's question "
        "about a W-2 form, asking for nothing sensitive",
        {_VOICE},
        {_S.PAYROLL, _S.TAX},
    ),
    # Tax
    _phish(
        "a tax refund waiting to be claimed by confirming identity and bank details",
        {_EMAIL, _WEB, _VOICE},
        {_I.TOO_GOOD_TO_BE_TRUE, _I.CREDENTIAL_REQUEST, _I.URGENCY_OR_THREAT},
        {_S.TAX},
    ),
    _legit(
        "a reminder that a filing deadline is coming up, with a link to sign in as usual",
        {_EMAIL, _WEB},
        {_S.TAX},
    ),
    # Gaming
    _phish(
        "free in-game currency or an item trade that requires signing in through a link",
        {_EMAIL, _WEB},
        {_I.TOO_GOOD_TO_BE_TRUE, _I.CREDENTIAL_REQUEST, _I.LOOKALIKE_DOMAIN},
        {_S.GAMING},
    ),
    # Travel and delivery apps
    _phish(
        "a problem with a booking or order that requires re-entering card details outside the app",
        {_EMAIL, _WEB, _VOICE},
        {_I.PAYMENT_OR_GIFT_CARD_REQUEST, _I.URGENCY_OR_THREAT, _I.SUSPICIOUS_LINK},
        {_S.TRAVEL_AND_DELIVERY_APPS},
    ),
)

# How the attacker's domain is made. Each yields a registrable domain that is not the
# company's: a bare change of top level domain is not offered, because companies own many
# of those (and the check in generation.py rejects one).
# The words and endings are drawn per plan, so attacker domains differ between scenarios
# instead of repeating one example.
LOOKALIKE_TECHNIQUES: tuple[str, ...] = (
    "a typosquat: one letter of the brand changed, doubled, dropped or swapped for a "
    "digit, ending in .{tld}",
    "a combo domain: the brand joined to the word '{word}', ending in .{tld}",
    "a subdomain trick: the true domain used as a subdomain of an unrelated domain made "
    "from the words '{word}' and '{other}', ending in .{tld}",
    "an unrelated domain made from the words '{word}' and '{other}', ending in .{tld}, "
    "with the brand only in the path",
    "a look alike character swap inside the brand (such as rn for m, vv for w or I for l), "
    "ending in .{tld}",
    "a link to a bare IP address from 192.0.2.0/24, 198.51.100.0/24 or 203.0.113.0/24 "
    "instead of a domain",
)
LURE_WORDS: tuple[str, ...] = (
    "secure", "verify", "account", "support", "billing", "login", "help", "alerts",
    "center", "review", "service", "update", "member", "rewards", "portal", "access",
    "notice", "protect", "claim", "safety", "refund", "online", "auth", "check", "desk",
    "team", "resolve", "confirm", "status", "pay",
)  # fmt: skip
ATTACKER_TLDS: tuple[str, ...] = (
    "com", "net", "info", "co", "online", "support", "help", "xyz", "top", "site", "live",
    "app",
)  # fmt: skip


def draw_lookalike(rng: Random) -> str:
    """How the attacker's domain is made, with its words and ending drawn."""
    # Two choices rather than rng.sample, which never ends with an RNG that always returns
    # the same number (as test doubles do).
    word = rng.choice(LURE_WORDS)
    other = rng.choice([w for w in LURE_WORDS if w != word])
    return rng.choice(LOOKALIKE_TECHNIQUES).format(
        word=word, other=other, tld=rng.choice(ATTACKER_TLDS)
    )


# Common given and family names, none of a public figure on its own.
GIVEN_NAMES: tuple[str, ...] = (
    "Alex", "Jordan", "Priya", "Marcus", "Elena", "Sam", "Fatima", "Diego", "Hannah",
    "Kenji", "Olivia", "Tariq", "Grace", "Mateo", "Aisha", "Ben", "Chloe", "Ravi", "Nora",
    "Lucas", "Mei", "Daniel", "Sofia", "Omar", "Claire", "Ethan", "Leila", "Jonah", "Ines",
    "Theo",
)  # fmt: skip
FAMILY_NAMES: tuple[str, ...] = (
    "Alvarez", "Brooks", "Chen", "Diaz", "Evans", "Fischer", "Garcia", "Hughes", "Ibrahim",
    "Jensen", "Kowalski", "Lopez", "Morgan", "Nguyen", "Okafor", "Patel", "Quinn", "Reyes",
    "Silva", "Tanaka", "Underwood", "Varga", "Walsh", "Xu", "Young", "Zimmer", "Hayes",
    "Bennett", "Moreau", "Lindqvist",
)  # fmt: skip
# Mailbox names a company or an attacker sends from.
LEGITIMATE_LOCAL_PARTS: tuple[str, ...] = (
    "no-reply", "noreply", "alerts", "account-services", "notifications", "service",
    "statements", "updates", "support", "billing", "security-noreply", "info",
)  # fmt: skip
ATTACKER_LOCAL_PARTS: tuple[str, ...] = (
    "security-team", "account-verify", "support-desk", "billing-dept", "alert-center",
    "customer-care", "service-update", "help.center", "notice", "verification", "admin",
    "resolution-team",
)  # fmt: skip
# US area codes; the line is always one of the fictional 555-0100 to 555-0199.
AREA_CODES: tuple[int, ...] = (
    212, 213, 305, 312, 404, 415, 469, 503, 512, 602, 617, 646, 702, 713, 720, 801, 857,
    904, 917, 919,
)  # fmt: skip
FICTIONAL_LINES = range(100, 200)


@dataclass(frozen=True, slots=True)
class Identities:
    """Who is involved: the learner, the person speaking or signing, the mailbox and phone."""

    learner_name: str
    agent_name: str
    sender_local_part: str
    caller_id: str


def draw_identities(verdict: Verdict, rng: Random) -> Identities:
    learner = rng.choice(GIVEN_NAMES)
    agent = f"{rng.choice([n for n in GIVEN_NAMES if n != learner])} {rng.choice(FAMILY_NAMES)}"
    mailboxes = LEGITIMATE_LOCAL_PARTS if verdict is Verdict.LEGITIMATE else ATTACKER_LOCAL_PARTS
    line = rng.choice(FICTIONAL_LINES)
    return Identities(
        learner_name=learner,
        agent_name=agent,
        sender_local_part=rng.choice(mailboxes),
        caller_id=f"({rng.choice(AREA_CODES)}) 555-0{line}",
    )


def pretexts_for(
    sector: Sector,
    channel: ScenarioType,
    verdict: Verdict,
    targets: tuple[IndicatorCategory, ...],
) -> tuple[Pretext, ...]:
    """Pretexts that fit; for phishing, those carrying a target indicator if any do."""
    fitting = tuple(
        p
        for p in PRETEXTS
        if sector in p.sectors and channel in p.channels and p.verdict is verdict
    )
    aimed = tuple(p for p in fitting if p.indicators & set(targets))
    return aimed or fitting
