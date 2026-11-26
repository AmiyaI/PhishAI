"""The waitlist's pure rules: which addresses are accepted, how they are compared, how a
caller's network is counted, and how long an entry is kept."""

import hashlib
import hmac
import string
from datetime import UTC, datetime, timedelta
from random import Random

import pytest

from phishai.domain.waitlist import (
    IPV6_NETWORK_BITS,
    MAX_EMAIL_CHARS,
    MAX_LOCAL_PART_CHARS,
    MIN_NETWORK_KEY_BYTES,
    NEAR_CAPACITY_SHARE,
    RETENTION,
    InvalidEmailError,
    WaitlistEntry,
    near_capacity,
    network_of,
    network_principal,
    normalise_email,
)
from tests.conftest import NETWORK_KEY as KEY


@pytest.mark.parametrize(
    ("raw", "normalised"),
    [
        ("ada@example.com", "ada@example.com"),
        ("  Ada.Lovelace@Example.COM \n", "ada.lovelace@example.com"),
        ("first+tag@mail.example.co.uk", "first+tag@mail.example.co.uk"),
        ("o'brien@example.ie", "o'brien@example.ie"),
        ("a@b-c.example", "a@b-c.example"),
        ("x@xn--bcher-kva.example", "x@xn--bcher-kva.example"),
        ("user@sub.domain.xn--p1ai", "user@sub.domain.xn--p1ai"),
    ],
)
def test_valid_addresses_are_trimmed_and_lower_cased(raw: str, normalised: str) -> None:
    assert normalise_email(raw) == normalised


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "plainaddress",
        "@example.com",
        "ada@",
        "ada@@example.com",
        "ada@example",  # one label
        "ada@example.c",  # a one letter ending
        "ada@example.123",  # a numeric ending
        "ada@-example.com",
        "ada@example-.com",
        "ada@exa_mple.com",
        "ada@example..com",
        "ada@.example.com",
        "ada@example.com.",
        ".ada@example.com",
        "ada.@example.com",
        "a..da@example.com",
        "ada lovelace@example.com",
        "ada@exam ple.com",
        '"ada"@example.com',  # quoted local parts are not accepted
        "ada@[192.0.2.1]",  # nor address literals
        "adä@example.com",  # ASCII only
        "ada@exämple.com",
        "ada@example.com\u200b",  # an invisible character after the address
        "ada\n@example.com",
        "ada@example.com,bob@example.com",
        "ada@example.com<script>",
        f"{'a' * (MAX_LOCAL_PART_CHARS + 1)}@example.com",
        f"ada@{'a' * 64}.com",  # a label over 63 characters
    ],
)
def test_invalid_addresses_are_refused(raw: str) -> None:
    with pytest.raises(InvalidEmailError):
        normalise_email(raw)


def test_the_longest_accepted_address_is_the_contract_maximum() -> None:
    local = "a" * MAX_LOCAL_PART_CHARS
    longest = f"{local}@{'b' * 63}.{'c' * 63}.{'d' * 57}.com"
    assert len(longest) == MAX_EMAIL_CHARS
    assert normalise_email(longest) == longest
    too_long = f"{local}@{'b' * 63}.{'c' * 63}.{'d' * 58}.com"
    assert len(too_long) == MAX_EMAIL_CHARS + 1
    with pytest.raises(InvalidEmailError):
        normalise_email(too_long)


def test_the_refusal_never_carries_the_address() -> None:
    marker = "SECRET-ADDRESS-5521"
    with pytest.raises(InvalidEmailError) as caught:
        normalise_email(f"{marker}@@example.com")
    assert marker not in str(caught.value)
    assert marker not in repr(caught.value)


def test_normalising_is_idempotent_and_case_insensitive_on_random_addresses() -> None:
    """Drawn from a seeded generator, so a failure reproduces."""
    rng = Random(20261125)
    local_chars = string.ascii_letters + string.digits + "!#$%&'*+/=?^_`{|}~-"
    for _ in range(500):
        local = ".".join(
            "".join(rng.choice(local_chars) for _ in range(rng.randint(1, 8)))
            for _ in range(rng.randint(1, 3))
        )
        labels = [
            "".join(
                rng.choice(string.ascii_letters + string.digits) for _ in range(rng.randint(1, 10))
            )
            for _ in range(rng.randint(1, 3))
        ]
        ending = "".join(rng.choice(string.ascii_letters) for _ in range(rng.randint(2, 6)))
        address = f"{local}@{'.'.join([*labels, ending])}"
        once = normalise_email(address)
        assert once == address.lower()
        assert normalise_email(once) == once
        assert normalise_email(address.swapcase()) == once


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("203.0.113.7", "203.0.113.7"),
        # One customer is commonly given a /56 or a /48 (RIPE-690; tunnel brokers hand
        # out a /48 free), so the whole /48 counts as one network.
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff:ffff:ffff:ffff"),
        ("2001:db8:1:2::1", "2001:DB8:1:2:0:0:0:1"),
        ("2001:db8:1:2::1", "2001:db8:1:ff00::1"),  # another /56 of the same /48
        ("2001:db8:1::1", "2001:db8:1:ffff:ffff:ffff:ffff:ffff"),
        # An IPv4 address mapped into IPv6 is that IPv4 address.
        ("::ffff:203.0.113.7", "203.0.113.7"),
    ],
)
def test_the_same_network_is_one_principal(first: str, second: str) -> None:
    assert network_principal(first, KEY) == network_principal(second, KEY)
    assert network_of(first) == network_of(second)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("203.0.113.7", "203.0.113.8"),
        ("2001:db8:1:2::1", "2001:db8:2:2::1"),
    ],
)
def test_different_networks_are_different_principals(first: str, second: str) -> None:
    assert network_principal(first, KEY) != network_principal(second, KEY)


def test_the_ipv6_network_is_the_48() -> None:
    assert IPV6_NETWORK_BITS == 48
    assert network_of("2001:db8:abcd:1234:5678::1") == "2001:db8:abcd::/48"
    assert network_of("203.0.113.7") == "203.0.113.7"


def test_the_principal_names_no_address_and_cannot_be_a_cognito_user() -> None:
    principal = network_principal("203.0.113.7", KEY)
    assert "203.0.113" not in principal
    # Cognito subjects are UUIDs; quota principals of the system use a "name:" prefix.
    assert principal.startswith("waitlist:")
    assert len(principal.removeprefix("waitlist:")) == 32


def test_the_principal_is_keyed_so_trying_every_address_finds_nothing() -> None:
    """The reviewer recovered 203.0.113.77 from its unkeyed hash by searching a /16 in
    0.04 s. Keyed, the same search without the key finds nothing: neither the old unkeyed
    form nor a guessed key reproduces the principal."""
    target = network_principal("203.0.113.77", KEY)
    digest = target.removeprefix("waitlist:")
    other_key = bytes(reversed(KEY))
    for host in range(256):
        candidate = f"203.0.113.{host}"
        unkeyed = hashlib.sha256(f"phishai-waitlist:{candidate}".encode()).hexdigest()[:32]
        assert unkeyed != digest
        assert network_principal(candidate, other_key) != target
    expected = hmac.new(KEY, b"203.0.113.77", hashlib.sha256).hexdigest()[:32]
    assert digest == expected


def test_a_new_key_gives_every_network_a_new_principal() -> None:
    assert network_principal("203.0.113.7", KEY) != network_principal("203.0.113.7", bytes(32))


def test_a_short_key_is_refused() -> None:
    with pytest.raises(ValueError, match="network key"):
        network_principal("203.0.113.7", KEY[: MIN_NETWORK_KEY_BYTES - 1])


@pytest.mark.parametrize("raw", ["", "not-an-ip", "203.0.113", "203.0.113.7:443", None])
def test_an_unreadable_source_address_is_an_error(raw: str | None) -> None:
    with pytest.raises(ValueError, match="source address"):
        network_principal(raw, KEY)  # type: ignore[arg-type]


def test_an_entry_is_kept_for_the_retention_period_only() -> None:
    joined = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    entry = WaitlistEntry(email="ada@example.com", joined_at=joined, consent_version="2026-11-25")
    assert timedelta(days=365) == RETENTION
    start_of_day = datetime(2026, 11, 25, tzinfo=UTC)
    assert entry.expires_at == int((start_of_day + RETENTION).timestamp())


def test_an_entry_needs_an_aware_time() -> None:
    with pytest.raises(ValueError, match="timezone"):
        WaitlistEntry(
            email="ada@example.com",
            joined_at=datetime(2026, 11, 25),  # noqa: DTZ001
            consent_version="2026-11-25",
        )


@pytest.mark.parametrize(
    ("count", "cap", "near"),
    [
        (0, 100, False),
        (89, 100, False),
        (90, 100, True),
        (100, 100, True),
        (1, 1, True),
        (8, 10, False),
        (9, 10, True),
    ],
)
def test_near_capacity_is_the_documented_share(count: int, cap: int, near: bool) -> None:
    assert NEAR_CAPACITY_SHARE == 0.9
    assert near_capacity(count, cap) is near
