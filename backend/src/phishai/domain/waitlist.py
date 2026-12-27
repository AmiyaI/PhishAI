"""The waitlist: which addresses it accepts, what an entry keeps and for how long.

While an environment's sign up mode is `waitlist`, account sign up is closed at the user
pool and visitors can leave an address instead (docs/architecture.md, Waitlist). In either
mode they can ask to hear about one offer, on a list of its own (Interest). An entry
keeps the minimum: the address, the UTC day of its first admitted join, the consent text
version agreed to then and the coarse source it came with (none if it named none). Pure:
no AWS SDK, no clock, no secrets of its own (the network key is passed in).
"""

import hashlib
import hmac
import ipaddress
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum


class SignupMode(StrEnum):
    """How an environment takes new accounts: Terraform's signup_mode, one per environment."""

    OPEN = "open"  # Cognito self sign up; the waitlist answers signup_open
    WAITLIST = "waitlist"  # self sign up disabled at the user pool; the waitlist is open


class WaitlistSource(StrEnum):
    """Where a visitor came from, coarsely (the contract's WaitlistSource)."""

    DIRECT = "direct"
    SEARCH = "search"
    SOCIAL = "social"
    ADS = "ads"
    EMAIL = "email"
    REFERRAL = "referral"
    OTHER = "other"


class ConsentVersion(StrEnum):
    """The consent texts the site has shown (the contract's WaitlistConsentVersion). The
    text of each is in frontend/src/features/waitlist/consent.ts."""

    V2026_11_25 = "2026-11-25"  # the waitlist: told once, when accounts open
    V2026_12_27 = "2026-12-27"  # an interest list: written to about that offer


class Interest(StrEnum):
    """What a visitor asked to hear about instead of accounts opening (the contract's
    WaitlistInterest). Each is a list of its own, open in both sign up modes: neither
    depends on whether anyone can create an account."""

    TEAMS = "teams"
    BRAND_WATCH = "brand_watch"


# Which words belong to which list: a visitor agreed to be written to about one thing, so
# an entry must never carry the text of the other.
_INTEREST_CONSENT = frozenset({ConsentVersion.V2026_12_27})


def consent_fits(interest: Interest | None, version: ConsentVersion) -> bool:
    """Whether this consent text is one the site shows for this list."""
    return (version in _INTEREST_CONSENT) is (interest is not None)


# The contract's limits on WaitlistRequest.
MAX_EMAIL_CHARS = 254
MIN_EMAIL_CHARS = 3
MAX_LOCAL_PART_CHARS = 64
MAX_HONEYPOT_CHARS = 200

# An entry expires this long after the start of the UTC day of its address's first
# admitted join: nothing reads it after that (the owner's export skips it), and DynamoDB
# TTL deletes it some time later, usually within a few days. Joining again never moves it
# (domain rule, docs/architecture.md, Waitlist): a repeat cannot keep someone else's
# address for longer. Only the day is stored, not the time, so an entry cannot be matched
# to the second of one request in the API's access log. The site states the period word
# for word (backend/tests/fixtures/waitlist_retention.json). The owner may delete sooner
# (infra/README.md, Waitlist).
RETENTION = timedelta(days=365)

# How long the owner keeps the mail that holds waitlist addresses outside the table
# (infra/README.md, Waitlist; the consent text and the privacy page state both word for
# word, backend/tests/fixtures/waitlist_retention.json). The launch email goes out once,
# from the public contact's mailbox, with every address hidden from the other recipients;
# the export file it was sent from and the sent messages (trash emptied too) are deleted
# within SENT_MAIL_RETENTION of sending. A removal request, and any reply to it, is deleted
# within REMOVAL_REQUEST_RETENTION of handling it (the `delete` command). The script prints
# each deadline when its command runs. The mail service may keep deleted mail for a time
# under its own terms; the texts say so.
SENT_MAIL_RETENTION = timedelta(days=7)
REMOVAL_REQUEST_RETENTION = timedelta(days=7)

# The share of the maximum size at which every join logs "waitlist near capacity", the
# record the stack's alarm counts (infra/function-contract.json, logMetrics).
NEAR_CAPACITY_SHARE = 0.9

# Quota principals of a network start with this; Cognito subjects are UUIDs, so no
# learner's counter can share a key with one.
NETWORK_PRINCIPAL_PREFIX = "waitlist:"
# How much of an IPv6 address names one network. A /64 is one link, but one customer is
# commonly given a /56 (RIPE-690's recommendation for homes) or a /48 (businesses, and
# free tunnel brokers), so counting per /64 let one person hold 256 or 65,536 networks
# and use up everyone's daily limit in minutes. A /48 is the largest block normally
# delegated to one customer. The cost is the same as for IPv4 carrier NAT: people who share
# a /48 (a carrier's customers, an office) share its daily allowance.
IPV6_NETWORK_BITS = 48
_PRINCIPAL_HEX_CHARS = 32
# The network key (WAITLIST_NETWORK_KEY) is at least this many random bytes.
MIN_NETWORK_KEY_BYTES = 32

# RFC 5322 dot-atom local part, ASCII only: no quoted strings, no comments.
_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LOCAL_PART = re.compile(rf"{_ATOM}(?:\.{_ATOM})*")
# A host name label: letters, digits and inner hyphens, at most 63 characters.
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
# The ending is letters, or an IDNA A-label (xn--...).
_ENDING = re.compile(r"[a-z]{2,63}|xn--[a-z0-9-]{1,59}")


class InvalidEmailError(ValueError):
    """Not an address the waitlist accepts. The message never repeats the input."""

    def __init__(self) -> None:
        super().__init__("is not a valid email address")


def normalise_email(raw: str) -> str:
    """The address as it is compared and stored: surrounding whitespace removed, lower case.

    Accepts an ASCII dot-atom local part of at most 64 characters on a domain of at least
    two labels whose ending is letters (or an IDNA A-label), at most 254 characters in
    all. Raises InvalidEmailError, without the input in its message, for anything else.
    """
    address = raw.strip()
    if not address.isascii() or not MIN_EMAIL_CHARS <= len(address) <= MAX_EMAIL_CHARS:
        raise InvalidEmailError
    local, at, domain = address.rpartition("@")
    if not at or len(local) > MAX_LOCAL_PART_CHARS or not _LOCAL_PART.fullmatch(local):
        raise InvalidEmailError
    labels = domain.lower().split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):  # noqa: PLR2004
        raise InvalidEmailError
    if not _ENDING.fullmatch(labels[-1]):
        raise InvalidEmailError
    return f"{local.lower()}@{'.'.join(labels)}"


def network_of(source_ip: str) -> str:
    """The network a request came from: the IPv4 address (an IPv4 address mapped into IPv6
    is that address) or the IPv6 /48. Raises ValueError for anything that is not an IP
    address."""
    try:
        address = ipaddress.ip_address(source_ip)
    except TypeError, ValueError:
        raise ValueError("the source address is not an IP address") from None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.IPv6Network((address, IPV6_NETWORK_BITS), strict=False))
    return str(address)


def network_principal(source_ip: str, key: bytes) -> str:
    """The quota principal of the network a request came from: an HMAC-SHA256 of the
    network under the environment's secret key, never the address. Unkeyed, a hash of an
    IPv4 address is reversed by trying all 2**32 of them; keyed, the stored counter says
    nothing about the address without the key, which lives in the function's
    configuration and the environment's Terraform state, apart from the table. A new key
    gives every network a new principal, so rotating it restarts today's per network
    counts (the global count is unaffected) and nothing else; each counter lives for its
    UTC day (domain/quota.py)."""
    if len(key) < MIN_NETWORK_KEY_BYTES:
        raise ValueError(f"the network key must be at least {MIN_NETWORK_KEY_BYTES} bytes")
    digest = hmac.new(key, network_of(source_ip).encode(), hashlib.sha256).hexdigest()
    return f"{NETWORK_PRINCIPAL_PREFIX}{digest[:_PRINCIPAL_HEX_CHARS]}"


def near_capacity(count: int, max_entries: int) -> bool:
    """Whether a list of `count` entries is at or past NEAR_CAPACITY_SHARE of its size."""
    return count >= math.ceil(max_entries * NEAR_CAPACITY_SHARE)


@dataclass(frozen=True, slots=True)
class WaitlistEntry:
    """One join of an address: what its entry keeps when it is the address's first."""

    email: str  # normalised (normalise_email)
    joined_at: datetime
    consent_version: str
    source: str | None = None
    # The list it is on: an interest's own, or the waitlist (None). Part of the entry's key,
    # not of what it stores.
    interest: Interest | None = None

    def __post_init__(self) -> None:
        if self.joined_at.tzinfo is None:
            raise ValueError("a waitlist entry needs a timezone aware time")

    @property
    def joined_on(self) -> str:
        """The UTC day of the join (YYYY-MM-DD): all of the time an entry keeps."""
        return self.joined_at.astimezone(UTC).date().isoformat()

    @property
    def expires_at(self) -> int:
        """Epoch seconds at which the entry stops being used and DynamoDB TTL may delete
        it: RETENTION after the start of the join's UTC day."""
        day = datetime.combine(self.joined_at.astimezone(UTC).date(), time(0), tzinfo=UTC)
        return int((day + RETENTION).timestamp())


class JoinOutcome(StrEnum):
    """What a join did. Only logs and tests see it: the answer depends only on whether the
    join was admitted, never on whether the address was listed or the hidden field filled."""

    ADMITTED = "admitted"  # counted against the cap and written (new or listed alike; a
    # listed address's entry keeps its first join and gets a new revision)
    DISCARDED = "discarded"  # counted against the cap like any join; the hidden field was
    # filled, so nothing was stored
    FULL = "full"  # the cap was reached: nothing counted or stored
