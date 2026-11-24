"""The attacker's hosts are built by code, and can never be the company's own domain."""

import hashlib
import ipaddress
import re
from random import Random

import pytest

from phishai.domain import lookalikes
from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.lookalikes import (
    ATTACKER_TLDS,
    BRAND_FREE_POOL_SIZE,
    BRAND_FREE_WORDS,
    CHANNEL_TECHNIQUES,
    COMBO_POOL_SIZE,
    DOCUMENTATION_IPV4,
    HOMOGLYPH_POOL_SIZE,
    HOMOGLYPHS,
    HOSTING_PLATFORMS,
    LURE_WORDS,
    NUMBER_DIGITS,
    TECHNIQUE_WEIGHTS,
    Imitation,
    Lookalike,
    Technique,
    attacker_registrables,
    brand_free_pool,
    check_attacker_host,
    combo_pool,
    draw_lookalike,
    homoglyph_pool,
    imitation,
    registered_domains,
    technique_weights,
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
    ["paypal-security-verify.com", "www.paypal.com.account-notice-verify42.net", "192.0.2.44"],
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


# A constructed domain is never a real third party's (lookalikes module docstring).

_BRAND_FREE = re.compile(r"^(?P<words>[a-z]+(?:-[a-z]+)+)(?P<number>\d+)\.(?P<tld>[a-z]+)$")
# Short dictionary pairs: the shape that was often registered (login-help.com).
_PAIR = re.compile(r"^[a-z]+-[a-z]+\.[a-z]+$")


def _assert_brand_free_shape(registrable: str) -> None:
    match = _BRAND_FREE.match(registrable)
    assert match, registrable
    words = match["words"].split("-")
    assert len(words) >= BRAND_FREE_WORDS >= 3, registrable
    assert len(set(words)) == len(words), registrable
    assert set(words) <= set(LURE_WORDS), registrable
    assert NUMBER_DIGITS[0] >= 2, registrable
    assert NUMBER_DIGITS[0] <= len(match["number"]) <= NUMBER_DIGITS[1], registrable
    assert match["tld"] in ATTACKER_TLDS, registrable
    assert len(registrable.split(".", maxsplit=1)[0]) >= 15, registrable
    assert not _PAIR.match(registrable), registrable


def test_brand_free_domains_have_three_words_and_a_number() -> None:
    pool = brand_free_pool()
    assert len(pool) == len(set(pool)) == BRAND_FREE_POOL_SIZE
    for registrable in pool:
        _assert_brand_free_shape(registrable)
    # The pool spreads over every word and ending, not a corner of the space.
    assert {r.rsplit(".", 1)[1] for r in pool} == set(ATTACKER_TLDS)
    assert {w for r in pool for w in re.split(r"[-\d.]", r)} >= set(LURE_WORDS)


def test_brand_names_come_from_each_companys_small_pools() -> None:
    for org in ORGANIZATIONS:
        combos, glyphs = combo_pool(org), homoglyph_pool(org)
        assert len(combos) == len(set(combos)) == COMBO_POOL_SIZE, org.id
        assert len(set(glyphs)) == len(glyphs) <= HOMOGLYPH_POOL_SIZE, org.id
        assert bool(glyphs) == any(ch in HOMOGLYPHS for ch in org.brand_token), org.id
        for name in combos:
            assert imitation(name) == (org, Imitation.COMBO), name
            assert name.rsplit(".", 1)[1] in ATTACKER_TLDS, name
        for name in glyphs:
            host = parse_url(name).host
            assert host is not None
            assert host.startswith("xn--"), name
            plain = name.translate({ord(c): latin for latin, c in HOMOGLYPHS.items()})
            assert plain != name, name
            assert plain.split(".")[0].startswith(f"{org.brand_token}-"), name
            found = imitation(host, name)
            assert found is not None, name
            assert found[1].is_lookalike, name


def test_every_registrable_a_plan_uses_is_in_the_checked_set() -> None:
    """The release check looks up attacker_registrables(); construction never leaves it."""
    checked = attacker_registrables()
    rng = Random(11)
    for org in ORGANIZATIONS:
        for channel, techniques in CHANNEL_TECHNIQUES.items():
            for technique in techniques:
                for _ in range(6):
                    built = draw_lookalike(org, channel, rng, technique=technique)
                    for host in built.hosts:
                        registrable = registrable_domain(host)
                        assert registrable is None or registrable in checked, host


# The set the release check last looked up (scripts/check_attacker_domains.py). A change to
# the words, endings, pool sizes, seed or companies changes it: run the check again, list
# what it finds, and only then update this fingerprint and the count.
CHECKED_SET_SIZE = 2936
CHECKED_SET_SHA256 = "3ecf630ad2d5285d4913c340015f5ce952288b9802efa6c1ef6a403b53e237df"


def test_the_constructible_set_is_the_one_last_checked() -> None:
    names = sorted(attacker_registrables())
    digest = hashlib.sha256("\n".join(names).encode()).hexdigest()
    assert (len(names), digest) == (CHECKED_SET_SIZE, CHECKED_SET_SHA256), (
        "the attacker domain set changed: run scripts/check_attacker_domains.py, then update "
        "CHECKED_SET_SIZE and CHECKED_SET_SHA256"
    )


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_every_brand_free_registrable_a_plan_uses_has_the_shape(channel: ScenarioType) -> None:
    for org in ORGANIZATIONS[::5]:
        for technique in CHANNEL_TECHNIQUES[channel]:
            if technique.carries_brand:
                continue
            for seed in range(15):
                built = draw_lookalike(org, channel, Random(seed), technique=technique)
                for host in built.hosts:
                    registrable = registrable_domain(host)
                    if registrable is None or registrable in HOSTING_PLATFORMS:
                        continue
                    _assert_brand_free_shape(registrable)


def test_hosting_services_are_coined_names_not_dictionary_pairs() -> None:
    common = set(LURE_WORDS) | {"pages", "host", "site", "sites", "web", "free", "my", "share"}
    for platform in HOSTING_PLATFORMS:
        label = platform.split(".")[0]
        assert "-" in label, platform
        # At least one part is a coined word, not a common one.
        assert not set(label.split("-")) <= common, platform


def test_a_registered_domain_is_never_built_and_always_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org = ORGANIZATIONS_BY_ID["paypal"]
    first = draw_lookalike(org, ScenarioType.EMAIL, Random(3), technique=Technique.GENERIC)
    taken = registrable_domain(first.link_host)
    assert taken is not None
    monkeypatch.setattr(lookalikes, "registered_domains", lambda: frozenset({taken}))
    again = draw_lookalike(org, ScenarioType.EMAIL, Random(3), technique=Technique.GENERIC)
    assert registrable_domain(again.link_host) != taken
    with pytest.raises(ValueError, match="registered"):
        check_attacker_host(org, f"www.{taken}")


def test_the_registered_list_is_well_formed() -> None:
    for domain in registered_domains():
        assert domain == domain.strip().lower(), domain
        assert registrable_domain(domain) == domain, domain


def test_a_lookalike_target_favours_the_brand_templates_within_the_mix() -> None:
    for channel in ScenarioType:
        plain, favoured = technique_weights(channel), technique_weights(channel, favour_brand=True)

        def share(weights: dict[Technique, int]) -> float:
            return sum(w for t, w in weights.items() if t.carries_brand) / sum(weights.values())

        assert share(plain) < share(favoured) <= 0.5, channel
    org = ORGANIZATIONS_BY_ID["paypal"]
    drawn = [
        draw_lookalike(org, ScenarioType.EMAIL, Random(s), favour_brand=True).technique
        for s in range(600)
    ]
    assert 0.3 <= sum(t.carries_brand for t in drawn) / len(drawn) <= 0.55
