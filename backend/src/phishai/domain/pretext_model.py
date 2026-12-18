"""The shape of a pretext: what a scenario is about, and the rules every entry follows.

A pretext is one researched pattern of a real phishing message, or of the genuine message
it imitates (phishai.domain.pretext_library holds them). It fixes the premise, the ask
(what the message wants the learner to do), who sends it, which companies it fits, how
hard the premise is to judge, and the warning signs that come from the premise itself. The
signs that come from the attacker's domain (a lookalike, a link, a sender that is not the
company's) are not part of it: code draws the domain for each plan
(phishai.domain.lookalikes) and adds them there (phishai.domain.generation).

Entries are checked when the library loads, so a broken entry fails the import and the
tests, never a learner's lesson.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import MISSING, dataclass, fields
from enum import StrEnum
from types import MappingProxyType

from phishai.domain.models import (
    REQUEST_CATEGORIES,
    RETIRED_CATEGORIES,
    IndicatorCategory,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import Capability, Organization, Purpose, Sector
from phishai.domain.pretext_sources import SOURCES

_I = IndicatorCategory


class Channel(StrEnum):
    """Where a message arrives. SMS is library data for a later channel: no plan uses it."""

    EMAIL = "email"
    VOICE = "voice"
    WEB = "web"
    SMS = "sms"

    @property
    def scenario_type(self) -> ScenarioType | None:
        """The scenario type that serves this channel, or None while it has none."""
        return _SCENARIO_TYPES.get(self)


_SCENARIO_TYPES: Mapping[Channel, ScenarioType] = MappingProxyType(
    {
        Channel.EMAIL: ScenarioType.EMAIL,
        Channel.VOICE: ScenarioType.VOICE,
        Channel.WEB: ScenarioType.WEB,
    }
)


class Family(StrEnum):
    """The kind of story. Most families hold phishing and genuine entries alike, so the
    premise alone does not give the answer away."""

    ACCOUNT_SECURITY = "account_security"
    ONE_TIME_CODE = "one_time_code"
    PAYMENT_METHOD = "payment_method"
    INVOICE_OR_RENEWAL = "invoice_or_renewal"
    REFUND_OR_OVERPAYMENT = "refund_or_overpayment"
    PARCEL_DELIVERY = "parcel_delivery"
    BANK_FRAUD_ALERT = "bank_fraud_alert"
    MONEY_APP_TRANSFER = "money_app_transfer"
    TECH_SUPPORT = "tech_support"
    DOCUMENT_SHARE = "document_share"
    POLICY_VIOLATION = "policy_violation"
    PRIZE_OR_REWARD = "prize_or_reward"
    PAYROLL_OR_HR = "payroll_or_hr"
    TAX_FILING = "tax_filing"
    ORDER_PROBLEM = "order_problem"
    SUBSCRIPTION = "subscription"
    ACCOUNT_RECOVERY = "account_recovery"
    JOB_OFFER = "job_offer"
    MARKETPLACE_TRADE = "marketplace_trade"
    CRYPTO_OR_INVESTMENT = "crypto_or_investment"
    TRAVEL_BOOKING = "travel_booking"
    GAMING_ITEM = "gaming_item"
    CUSTOMER_SUPPORT = "customer_support"
    STATEMENT_OR_NOTICE = "statement_or_notice"


class Ask(StrEnum):
    """What the message wants the learner to do."""

    # Phishing: each is the request-based red flag in ASK_CATEGORY.
    SIGN_IN = "sign_in"
    SHARE_CODE = "share_code"
    PAY = "pay"
    MOVE_MONEY = "move_money"
    REMOTE_ACCESS = "remote_access"
    SHARE_PERSONAL_INFO = "share_personal_info"
    CALL_BACK = "call_back"
    OPEN_ATTACHMENT = "open_attachment"
    # Genuine messages ask for nothing sensitive.
    NOTHING = "nothing"
    USE_OFFICIAL_APP = "use_official_app"
    CONFIRM_BY_KEYPRESS = "confirm_by_keypress"
    CALL_OFFICIAL_NUMBER = "call_official_number"


ASK_CATEGORY: Mapping[Ask, IndicatorCategory] = MappingProxyType(
    {
        Ask.SIGN_IN: _I.CREDENTIAL_REQUEST,
        Ask.SHARE_CODE: _I.CODE_REQUEST,
        Ask.PAY: _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        Ask.MOVE_MONEY: _I.MONEY_TRANSFER_REQUEST,
        Ask.REMOTE_ACCESS: _I.REMOTE_ACCESS_REQUEST,
        Ask.SHARE_PERSONAL_INFO: _I.PERSONAL_INFORMATION_REQUEST,
        Ask.CALL_BACK: _I.CALLBACK_REQUEST,
        Ask.OPEN_ATTACHMENT: _I.UNEXPECTED_ATTACHMENT,
    }
)

# How the prompt states the ask: "The ask: the message <text>."
ASK_TEXT: Mapping[Ask, str] = MappingProxyType(
    {
        Ask.SIGN_IN: "asks the learner to sign in or enter a password",
        Ask.SHARE_CODE: "asks the learner to share or enter a one-time code",
        Ask.PAY: "asks the learner to pay, by card, gift card, cryptocurrency or transfer",
        Ask.MOVE_MONEY: "asks the learner to move money or change where money is paid",
        Ask.REMOTE_ACCESS: "asks the learner to install something, run a command or allow "
        "remote access",
        Ask.SHARE_PERSONAL_INFO: "asks the learner for personal or financial details",
        Ask.CALL_BACK: "asks the learner to call a phone number it gives",
        Ask.OPEN_ATTACHMENT: "asks the learner to open an attached file",
        Ask.NOTHING: "asks the learner for nothing",
        Ask.USE_OFFICIAL_APP: "tells the learner to check in the app or on the site they "
        "already use, on their own",
        Ask.CONFIRM_BY_KEYPRESS: "asks the learner only to press a key to confirm or deny, "
        "and for nothing sensitive",
        Ask.CALL_OFFICIAL_NUMBER: "tells the learner to call the number on their card or on "
        "the official site",
    }
)

# Red flags that come from the attacker's domain, which code draws per plan, never from
# the premise.
DOMAIN_CATEGORIES: frozenset[IndicatorCategory] = frozenset(
    {_I.LOOKALIKE_DOMAIN, _I.SUSPICIOUS_LINK, _I.SENDER_MISMATCH}
)

# The stories and capabilities that are about signing in and account security (Purpose).
_ACCOUNT_FAMILIES: frozenset[Family] = frozenset(
    {Family.ACCOUNT_SECURITY, Family.ONE_TIME_CODE, Family.ACCOUNT_RECOVERY}
)
_ACCOUNT_CAPABILITIES: frozenset[Capability] = frozenset(
    {
        Capability.TWO_STEP,
        Capability.AUTHENTICATOR_APP,
        Capability.PASSKEYS,
        Capability.EMAIL_SIGNIN_CODES,
        Capability.EMAIL_VERIFICATION_CODES,
        Capability.NEW_SIGNIN_EMAIL,
        Capability.BLOCKED_SIGNIN_EMAIL,
        Capability.RESET_LINK_EMAIL,
        Capability.RESET_CODE_EMAIL,
        Capability.CHANGE_EMAIL,
        Capability.DEVICE_LIST,
        Capability.DEVICE_CODE_SIGNIN,
        Capability.ACCOUNT_RECOVERY,
    }
)

MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 5
_ALL_SECTORS = frozenset(Sector)


@dataclass(frozen=True, slots=True)
class Pretext:
    id: str  # stable, prefixed by the channel: "email-new-device-signin"
    channel: Channel
    verdict: Verdict
    family: Family
    ask: Ask
    sender_role: str  # who the message says it is from: "the company's fraud team"
    story: str  # one sentence written about "the company"
    sectors: frozenset[Sector]  # the companies it plausibly fits
    # How plausible and well targeted the premise is, never planted mistakes. For genuine
    # entries, how alarming the message looks.
    difficulty: tuple[int, int]
    red_flags: frozenset[IndicatorCategory]  # from the premise; phishing only
    has_link: bool  # a link or website the learner is pushed to (always for web)
    genuine_markers: tuple[str, ...]  # what makes a genuine message of this kind genuine
    basis: str  # the public source of the researched pattern, in words
    sources: tuple[str, ...]  # its keys in phishai.domain.pretext_sources.SOURCES
    # What the company must really offer or do for the premise to be about it (a booking
    # premise needs bookings; a genuine automated security call needs a company that
    # places such calls), and what it must not. A sector is broad, so these narrow it.
    requires: frozenset[Capability] = frozenset()
    forbids: frozenset[Capability] = frozenset()
    # A call the learner placed (to a number from a search ad, a pop-up or an invoice), not
    # one the company or the caller started. A company's own words about calls it never
    # makes (phishai.domain.call_statements) say nothing about such a call.
    learner_calls: bool = False
    # A genuine call the learner placed to the company's own number (on its site, app, card
    # or bill): the company's side answers it, which the prompt says
    # (phishai.domain.pretexts.learner_placed). It is declared here, not read from the story,
    # and it touches nothing else: selection and the company's words about calls read
    # learner_calls, which marks the phishing calls the learner placed to a planted number.
    placed_by_learner: bool = False
    # A genuine page that is the company's sign-in form, opened by the learner on their own
    # (typed or bookmarked). Only such a page asks for the account password; no genuine
    # email, call or other page does (phishai.domain.generation).
    sign_in_page: bool = False
    # A genuine page that asks for a secret the sender of a document set and shared with
    # the learner separately (an e-signature access code or document password), entered
    # before the document opens: not the learner's account password, so a field for it is
    # not a sign-in (phishai.domain.generation.asks_to_sign_in), as long as it does not
    # name the account or the company.
    document_secret: bool = False
    # A call that presents itself as the company answering the learner's own request (an
    # open ticket, a complaint, a case): not an unsolicited call, so a company's words about
    # unsolicited calls say nothing about it (phishai.domain.call_statements).
    follows_request: bool = False
    # An entry that is no longer served keeps its id valid, because learners may already
    # have been served it: alias_of names the live entry it duplicates, or retired says why
    # no real company fits its premise. Neither is ever newly served
    # (phishai.domain.pretexts), and a pooled item of either is withdrawn
    # (phishai.domain.progression.standing.withdrawn; an alias met counts as its entry). An id
    # names one story: a premise rewritten to tell a different story (who calls whom, what
    # is asked) gets a new id and the old entry is retired, naming its replacement; wording
    # that keeps the story keeps the id. These rules bind: template ids (tpl-<id>) are
    # stored in pool claims and learners' served sets (docs/progression.md, Templates), so
    # an id is never reused or deleted.
    alias_of: str | None = None
    retired: str | None = None

    def __post_init__(self) -> None:
        problems = _problems(self)
        if problems:
            raise ValueError(f"pretext {self.id}: {'; '.join(problems)}")

    @property
    def scenario_type(self) -> ScenarioType | None:
        return self.channel.scenario_type

    @property
    def purpose(self) -> Purpose | None:
        """Where a genuine scenario of this premise lives when a company keeps that
        purpose on another host (Organization.services): signing in, codes, security
        alerts and recovery live on its account host; shared files on its files host; jobs
        and applications on its careers host."""
        if self.family in _ACCOUNT_FAMILIES or self.requires & _ACCOUNT_CAPABILITIES:
            return Purpose.ACCOUNT
        if self.family is Family.DOCUMENT_SHARE and Capability.FILE_SHARING in self.requires:
            return Purpose.FILES
        if self.family is Family.JOB_OFFER:
            return Purpose.CAREERS
        return None

    @property
    def live(self) -> bool:
        """It may be newly served: not an alias and not retired."""
        return self.alias_of is None and self.retired is None

    def fits(self, organization: Organization) -> bool:
        """The premise can be about this company: its sector, what it really offers and
        does, and nothing the premise rules out. A genuine email whose purpose the company
        keeps on another host fits only when that host sends the company's email (a Google
        security alert is Google's, so no genuine YouTube security email is planned)."""
        if not (
            organization.sector in self.sectors
            and self.requires <= organization.capabilities
            and not self.forbids & organization.capabilities
        ):
            return False
        service = organization.service(self.purpose)
        return not (
            self.verdict is Verdict.LEGITIMATE
            and self.channel is Channel.EMAIL
            and service is not None
            and not service.sends_email
        )

    def distance(self, difficulty: int) -> int:
        """How far the difficulty is outside this pretext's range; 0 inside it."""
        low, high = self.difficulty
        return max(low - difficulty, 0, difficulty - high)


def _problems(p: Pretext) -> list[str]:  # noqa: PLR0912, PLR0915 (one flat list of entry rules)
    problems = []
    if not p.id.startswith(f"{p.channel.value}-"):
        problems.append(f"the id starts with {p.channel.value}-")
    if not (p.story and p.sender_role and p.basis):
        problems.append("story, sender role and basis are required")
    if not p.sources or any(key not in SOURCES for key in p.sources):
        problems.append("it names at least one source, each a key of SOURCES")
    if not p.sectors or not p.sectors <= _ALL_SECTORS:
        problems.append("it fits at least one sector")
    low, high = p.difficulty
    if not MIN_DIFFICULTY <= low <= high <= MAX_DIFFICULTY:
        problems.append(f"difficulty is a range within {MIN_DIFFICULTY} to {MAX_DIFFICULTY}")
    if p.channel is Channel.WEB and not p.has_link:
        problems.append("a page always has an address")
    if p.requires & p.forbids:
        problems.append("it cannot require and forbid the same capability")
    if p.learner_calls and p.channel is not Channel.VOICE:
        problems.append("only a call is one the learner placed")
    if p.placed_by_learner and (
        p.channel is not Channel.VOICE or p.verdict is Verdict.PHISHING or p.follows_request
    ):
        problems.append("only a genuine call the company did not place is placed by the learner")
    if p.sign_in_page and (p.channel is not Channel.WEB or p.verdict is Verdict.PHISHING):
        problems.append("only a genuine page is the company's sign-in form")
    # Password sign-in: the sign-in form is the account-security page of a company that signs
    # in with a password. The other way round is a behaviour, not a label: a genuine page
    # that asks for the account's password is that form, and validation enforces it on what
    # the page shows (generation.asks_to_sign_in refuses an account-password field on any
    # genuine page but the form). Pages beside it (the second step, recovery) need the
    # capability too, whatever their family, and never ask for the password. An attacker's
    # page asks for a password whatever the company does, so a phishing premise never
    # needs it.
    password = Capability.PASSWORD_SIGNIN in p.requires
    if p.sign_in_page and not (password and p.family is Family.ACCOUNT_SECURITY):
        problems.append("the sign-in form is an account-security page that needs password sign-in")
    if password and p.verdict is Verdict.PHISHING:
        problems.append("a phishing premise never needs the company's password sign-in")
    if p.document_secret and (
        p.channel is not Channel.WEB or p.verdict is Verdict.PHISHING or p.sign_in_page
    ):
        problems.append(
            "only a genuine page other than the sign-in form asks for a document's secret"
        )
    if p.follows_request and (p.channel is not Channel.VOICE or p.learner_calls):
        problems.append("only a call the company places follows the learner's request")
    if p.alias_of == p.id:
        problems.append("an alias names another entry")
    if p.alias_of is not None and p.retired is not None:
        problems.append("an entry is an alias or retired, not both")
    if p.retired is not None and not p.retired:
        problems.append("a retired entry says why")
    if p.red_flags & (DOMAIN_CATEGORIES | RETIRED_CATEGORIES):
        problems.append("domain signs come from the drawn domain, and appearance is no sign")
    if p.verdict is Verdict.PHISHING:
        category = ASK_CATEGORY.get(p.ask)
        if category is None:
            problems.append(f"{p.ask} is not a phishing ask")
        elif category not in p.red_flags:
            problems.append(f"its red flags include its ask, {category}")
        if not p.red_flags & REQUEST_CATEGORIES:
            problems.append("a phishing pretext has a request-based red flag")
        if p.genuine_markers:
            problems.append("only genuine pretexts have genuine markers")
    else:
        if p.ask in ASK_CATEGORY:
            problems.append(f"{p.ask} is a phishing ask")
        if p.red_flags:
            problems.append("a genuine pretext has no red flags")
        if not p.genuine_markers:
            problems.append("a genuine pretext says what makes it genuine")
    return problems


# The version of an entry a scenario was written from. A pooled item is served for months
# (phishai.domain.progression.pool), and an entry's premise may be corrected after its item
# was published: a validator checks a stored scenario's structure and hosts, never whether
# its text follows the corrected premise (a stored Netflix call about a yearly renewal
# passes every check after the premise says "regular renewal"). So every pool item records
# the fingerprint of the entry it was generated from, and an item whose entry's fingerprint
# has changed since is withdrawn and its template replaced: changed means regenerate, with
# no exemption for wording.
#
# PREMISE_ATTRIBUTES are what the plan (generation.plan_for, with the teaching point) and
# the prompt (generation.build_generation_prompt) read from an entry, by name: fields, and
# properties as their value (purpose, not the family and capabilities it derives from).
# tests/unit/test_premise.py records what those functions read for every pairing a plan
# can make and fails when this tuple differs. What selection reads (sectors, requires,
# forbids, the difficulty window) is not here: which company an item may be about is judged
# from the current facts (standing.template_companies), and an item's tier is the difficulty it
# was written at. An attribute at its default value is left out of the hash, so a new
# attribute the prompt starts reading moves only the entries that set it.
PREMISE_ATTRIBUTES: tuple[str, ...] = (
    "ask",
    "channel",
    "family",
    "follows_request",
    "genuine_markers",
    "has_link",
    "learner_calls",
    "placed_by_learner",
    "purpose",
    "red_flags",
    "sender_role",
    "sign_in_page",
    "story",
)
_PREMISE_DEFAULTS: Mapping[str, object] = MappingProxyType(
    {f.name: f.default for f in fields(Pretext) if f.default is not MISSING} | {"purpose": None}
)


def _canonical(value: object) -> object:
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, frozenset | set):
        return sorted(str(_canonical(v)) for v in value)
    if isinstance(value, tuple | list):
        return [_canonical(v) for v in value]
    if value is None or isinstance(value, str | bool | int):
        return value
    raise TypeError(f"{type(value).__name__} has no canonical form")


def premise_view(entry: object) -> dict[str, object]:
    """The attributes of an entry the prompt reads (PREMISE_ATTRIBUTES), in canonical form,
    leaving out those at their default. `entry` is a Pretext, or an object with the same
    attribute names (the library at an earlier commit, read for the pinned seed table)."""
    view: dict[str, object] = {}
    for name in PREMISE_ATTRIBUTES:
        value = getattr(entry, name)
        if name in _PREMISE_DEFAULTS and value == _PREMISE_DEFAULTS[name]:
            continue
        view[name] = _canonical(value)
    return view


def premise_fingerprint(entry: object) -> str:
    """A stable hash of premise_view: equal exactly when the prompt reads the same premise."""
    text = json.dumps(premise_view(entry), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]
