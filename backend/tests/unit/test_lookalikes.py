"""The attacker's hosts are built by code, and can never be the company's own domain."""

import ipaddress
import re
from random import Random

import pytest

from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.lookalikes import (
    CHANNEL_TECHNIQUES,
    DOCUMENTATION_IPV4,
    HOMOGLYPHS,
    HOSTING_PLATFORMS,
    TECHNIQUE_WEIGHTS,
    Lookalike,
    Technique,
    check_attacker_host,
    draw_lookalike,
)
from phishai.domain.models import ScenarioType
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID, Organization

TRUE_DOMAINS = {d for org in ORGANIZATIONS for d in org.domains}
DRAWS = 40


def _draws(org: Organization, channel: ScenarioType) -> list[Lookalike]:
    return [draw_lookalike(org, channel, Random(seed)) for seed in range(DRAWS)]


def _distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (ca != cb))
    return row[-1]


@pytest.mark.parametrize("org", ORGANIZATIONS, ids=lambda o: o.id)
@pytest.mark.parametrize("channel", list(ScenarioType))
def test_attacker_hosts_never_belong_to_a_real_company(
    org: Organization, channel: ScenarioType
) -> None:
    for lookalike in _draws(org, channel):
        assert lookalike.technique in CHANNEL_TECHNIQUES[channel]
        for host in lookalike.hosts:
            registrable = registrable_domain(host)
            if registrable is None:  # the IP address technique
                assert lookalike.technique is Technique.IP_ADDRESS
                continue
            label, _, ending = registrable.partition(".")
            assert registrable not in TRUE_DOMAINS
            assert "-" in label  # always an added word, never a bare brand
            # Never a one character typo of a true domain, nor the brand under another
            # ending: companies register exactly those (paypa1.com belongs to PayPal).
            for domain in org.domains:
                assert _distance(registrable, domain) > 1, (registrable, domain)
                assert registrable != f"{domain.split('.')[0]}.{ending}"


@pytest.mark.parametrize("org", ORGANIZATIONS, ids=lambda o: o.id)
def test_only_the_brand_techniques_put_the_brand_in_a_host(org: Organization) -> None:
    for lookalike in [draw_lookalike(org, ScenarioType.EMAIL, Random(s)) for s in range(80)]:
        hosts = f"{lookalike.sender_domain} {lookalike.link_host}"
        for latin, cyrillic in HOMOGLYPHS.items():
            hosts = hosts.replace(cyrillic, latin)
        labels = set(re.split(r"[.\s-]", hosts))
        if lookalike.technique.carries_brand:
            assert org.brand_token in labels or org.primary_domain in hosts
        else:
            assert org.brand_token not in labels, hosts


def test_the_technique_mix_follows_the_research() -> None:
    for channel, weights in TECHNIQUE_WEIGHTS.items():
        assert sum(weights.values()) == 100, channel
        brand = sum(w for t, w in weights.items() if t.carries_brand)
        # Interisle 2025: 8.9 percent of phishing domains carry the brand. The mix keeps a
        # minority share so the lookalike lesson stays without dominating.
        assert 10 <= brand <= 25, channel
        assert weights[Technique.GENERIC] == max(weights.values()), channel
        assert weights[Technique.HOSTED] >= 10, channel


def test_every_technique_is_drawn_and_hosts_vary() -> None:
    org = ORGANIZATIONS_BY_ID["paypal"]
    draws = [draw_lookalike(org, ScenarioType.WEB, Random(seed)) for seed in range(200)]
    assert {d.technique for d in draws} == set(Technique)
    assert len({d.link_host for d in draws}) >= 150


def test_calls_only_use_techniques_a_person_can_say() -> None:
    assert Technique.IP_ADDRESS not in CHANNEL_TECHNIQUES[ScenarioType.VOICE]
    assert Technique.HOMOGLYPH not in CHANNEL_TECHNIQUES[ScenarioType.VOICE]


@pytest.mark.parametrize("seed", range(40))
def test_each_technique_builds_its_documented_shape(seed: int) -> None:
    org = ORGANIZATIONS_BY_ID["paypal"]
    lookalike = draw_lookalike(org, ScenarioType.EMAIL, Random(seed))
    sender, link = parse_url(lookalike.sender_domain), parse_url(lookalike.link_host)
    match lookalike.technique:
        case Technique.COMBO:
            assert lookalike.link_host == lookalike.sender_domain
            assert lookalike.link_host.startswith("paypal-")
        case Technique.SUBDOMAIN:
            assert lookalike.link_host.startswith("paypal.com.")
            assert link.registrable_domain not in TRUE_DOMAINS
        case Technique.PATH:
            assert "paypal" not in lookalike.link_host
            assert "/paypal/" in lookalike.description
        case Technique.IP_ADDRESS:
            assert link.is_ip_literal
            assert link.host is not None
            assert any(ipaddress.ip_address(link.host) in n for n in DOCUMENTATION_IPV4)
            assert sender.registrable_domain is not None
            assert "paypal" not in lookalike.sender_domain
        case Technique.GENERIC:
            assert "paypal" not in lookalike.link_host
            assert "paypal" not in lookalike.description.split(",")[0]
            assert lookalike.link_host == lookalike.sender_domain
        case Technique.HOSTED:
            assert link.registrable_domain in HOSTING_PLATFORMS
            assert "paypal" not in lookalike.link_host
            assert "paypal" not in lookalike.sender_domain
            assert sender.registrable_domain not in HOSTING_PLATFORMS
        case Technique.HOMOGLYPH:
            assert link.non_ascii
            assert link.host is not None
            assert link.host.startswith("xn--")
            assert lookalike.link_host == lookalike.sender_domain


def test_a_brand_without_a_swappable_letter_falls_back_to_a_combo_domain() -> None:
    org = Organization("zz", "Zz", ORGANIZATIONS[0].sector, ("zz.example",), None, "000000")
    for seed in range(60):
        lookalike = draw_lookalike(org, ScenarioType.EMAIL, Random(seed))
        assert lookalike.technique is not Technique.HOMOGLYPH


@pytest.mark.parametrize(
    "host",
    ["paypal-security-verify.com", "www.paypal.com.secure-login.net", "192.0.2.44"],
)
def test_attacker_hosts_in_the_built_forms_pass_the_shared_check(host: str) -> None:
    check_attacker_host(ORGANIZATIONS_BY_ID["paypal"], host)  # the demo pool's rule too


@pytest.mark.parametrize(
    ("host", "problem"),
    [
        ("paypal.net", "could belong"),  # another ending, often the company's own
        ("paypa1.com", "could belong"),  # a typo, often registered defensively
        ("gmail.com", "could belong"),  # a free mailbox, anyone's
        ("venmo.com", "could belong"),  # another company's true domain
        ("secure.venmo.com", "could belong"),
        ("8.8.8.8", "not a documentation address"),
    ],
)
def test_attacker_hosts_that_could_be_someone_elses_are_refused(host: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        check_attacker_host(ORGANIZATIONS_BY_ID["paypal"], host)
