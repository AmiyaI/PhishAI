"""The waitlist: which addresses it accepts, what an entry keeps and for how long.

While an environment's sign up mode is `waitlist`, account sign up is closed at the user
pool and visitors can leave an address instead (docs/architecture.md, Waitlist). An entry
keeps the minimum: the address, when it was added, the consent text version the visitor
agreed to and an optional coarse source. Pure: no AWS SDK, no clock.
"""

import hashlib
import ipaddress
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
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

    V2026_11_25 = "2026-11-25"


# The contract's limits on WaitlistRequest.
MAX_EMAIL_CHARS = 254
MIN_EMAIL_CHARS = 3
MAX_LOCAL_PART_CHARS = 64
MAX_HONEYPOT_CHARS = 200

# An entry is deleted by DynamoDB TTL this long after it was added (the owner may delete
# sooner, infra/README.md, Waitlist).
RETENTION = timedelta(days=365)

# The share of the maximum size at which every join logs "waitlist near capacity", the
# record the stack's alarm counts (infra/function-contract.json, logMetrics).
NEAR_CAPACITY_SHARE = 0.9

# Quota principals of a network start with this; Cognito subjects are UUIDs, so no
# learner's counter can share a key with one.
NETWORK_PRINCIPAL_PREFIX = "waitlist:"
# IPv6 subscribers are usually given a whole /64, so a /64 counts as one network.
_IPV6_NETWORK_BITS = 64
_PRINCIPAL_HEX_CHARS = 32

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


def network_principal(source_ip: str) -> str:
    """The quota principal of the network a request came from: a hash of the IPv4 address
    or of the IPv6 /64, never the address itself. The hash is not keyed, so it is
    pseudonymous rather than anonymous; it lives only in a daily counter that DynamoDB TTL
    removes a day after its UTC day (domain/quota.py). Raises ValueError for anything that
    is not an IP address."""
    try:
        address = ipaddress.ip_address(source_ip)
    except TypeError, ValueError:
        raise ValueError("the source address is not an IP address") from None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv6Address):
        network = str(ipaddress.IPv6Network((address, _IPV6_NETWORK_BITS), strict=False))
    else:
        network = str(address)
    digest = hashlib.sha256(f"phishai-waitlist:{network}".encode()).hexdigest()
    return f"{NETWORK_PRINCIPAL_PREFIX}{digest[:_PRINCIPAL_HEX_CHARS]}"


def near_capacity(count: int, max_entries: int) -> bool:
    """Whether a list of `count` entries is at or past NEAR_CAPACITY_SHARE of its size."""
    return count >= math.ceil(max_entries * NEAR_CAPACITY_SHARE)


@dataclass(frozen=True, slots=True)
class WaitlistEntry:
    """One address on the list: everything that is stored about it."""

    email: str  # normalised (normalise_email)
    joined_at: datetime
    consent_version: str
    source: str | None = None

    def __post_init__(self) -> None:
        if self.joined_at.tzinfo is None:
            raise ValueError("a waitlist entry needs a timezone aware time")

    @property
    def expires_at(self) -> int:
        """Epoch seconds at which DynamoDB TTL may delete the entry."""
        return int((self.joined_at + RETENTION).timestamp())


class JoinOutcome(StrEnum):
    """What a join did. Only logs and tests see it: every outcome but FULL answers alike."""

    ADDED = "added"
    ALREADY_LISTED = "already_listed"
    DISCARDED = "discarded"  # the hidden field was filled: stored nowhere
    FULL = "full"
