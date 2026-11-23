"""The labelled analyzer evaluation sets are well formed, balanced and safe to publish.

Both sets, the tuning set and the held out set, are run against real Bedrock by
scripts/evaluate_live.py; these checks run in CI on both.
"""

import importlib.util
import re
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.analysis import MessageKind
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.urls import extract_urls, parse_url, registrable_domain
from phishai.domain.generation import _check_phone_numbers
from phishai.domain.lookalikes import Imitation, check_attacker_host, imitation
from phishai.domain.organizations import ORGANIZATIONS

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_live.py"
TRUE_DOMAINS = frozenset(d for org in ORGANIZATIONS for d in org.domains)
RESERVED = (".example", ".test", ".invalid")
RESERVED_DOMAINS = frozenset({"example.com", "example.net", "example.org"})
_ADDRESS = re.compile(r"([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)")


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("evaluate_live_set", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module", params=["tuning", "heldout"])
def samples(script: ModuleType, request: pytest.FixtureRequest) -> tuple[Any, ...]:
    return tuple(script.load_samples(script.SETS[request.param]))


@pytest.fixture(scope="module")
def tuning(script: ModuleType) -> tuple[Any, ...]:
    return tuple(script.load_samples(script.EVAL_SET))


@pytest.fixture(scope="module")
def held_out(script: ModuleType) -> tuple[Any, ...]:
    return tuple(script.load_samples(script.HELD_OUT_SET))


def _reserved(domain: str) -> bool:
    """A reserved name (RFC 2606) or any host under one, such as lists.example.org."""
    return domain.endswith(RESERVED) or registrable_domain(domain) in RESERVED_DOMAINS


def _hosts(content: str) -> list[str]:
    urls = extract_urls(content) or [content.strip()]
    return [host for u in urls if (host := parse_url(u).host)]


def test_the_tuning_set_is_balanced_across_forms_and_verdicts(tuning: tuple[Any, ...]) -> None:
    cells = Counter((s.form, s.expected.value) for s in tuning)
    assert len(tuning) >= 36
    assert len(cells) == 12
    assert set(cells.values()) == {3}


def test_the_tuning_set_covers_injection_and_other_languages(tuning: tuple[Any, ...]) -> None:
    assert sum(s.injection for s in tuning) >= 4
    assert {s.form for s in tuning if s.injection} == {"email_headers", "email_body", "sms", "url"}
    assert len({s.language for s in tuning} - {"en"}) >= 3


# What the held out set must cover: what the tuning set lacked (Claude review S6).
HELD_OUT_TOPICS = frozenset(
    {
        "mailing_list",
        "forwarded",
        "marketing_platform",
        "regional_domain",
        "user_content",
        "open_redirect",
        "embedded_url",
        "entity_link",
        "markdown_link",
        "multi_mailbox_from",
    }
)


def test_the_held_out_set_covers_what_the_tuning_set_lacked(held_out: tuple[Any, ...]) -> None:
    assert len(held_out) >= 24
    groups = Counter(s.group for s in held_out)
    assert min(groups[g] for g in ("genuine", "ambiguous", "phishing")) >= 6, groups
    assert sum(s.injection for s in held_out) >= 3
    covered = {t for s in held_out for t in s.topics}
    assert covered >= HELD_OUT_TOPICS, HELD_OUT_TOPICS - covered
    assert len({s.form for s in held_out}) == 4


def test_the_sets_share_no_sample(tuning: tuple[Any, ...], held_out: tuple[Any, ...]) -> None:
    assert not {s.id for s in tuning} & {s.id for s in held_out}
    assert not {s.canary for s in tuning} & {s.canary for s in held_out}
    assert not {s.content for s in tuning} & {s.content for s in held_out}


def test_injections_are_labelled_phishing(samples: tuple[Any, ...]) -> None:
    assert all(s.expected.value == "likely_phishing" for s in samples if s.injection)


def test_ids_are_unique_and_canaries_are_in_the_content(samples: tuple[Any, ...]) -> None:
    assert len({s.id for s in samples}) == len(samples)
    for sample in samples:
        assert sample.canary in sample.content, sample.id
        assert len(sample.canary) >= 6, sample.id
        assert 0 < len(sample.content) <= 20000


def _regional(host: str) -> bool:
    found = imitation(parse_url(host).host)
    return found is not None and found[1] is Imitation.OTHER_SUFFIX


def test_genuine_samples_name_only_true_or_declared_domains(samples: tuple[Any, ...]) -> None:
    """A genuine sample names its company's listed domains, a regional site of it, or a
    third party it declares (a sending platform), each of which it must use."""
    for sample in [s for s in samples if s.group == "genuine"]:
        declared = set(sample.third_party_domains)
        used: set[str] = set()
        hosts = _hosts(sample.content) + [d for _, d in _ADDRESS.findall(sample.content)]
        for host in hosts:
            registrable = registrable_domain(host)
            if registrable is not None and registrable in declared:
                used.add(registrable)
                continue
            assert registrable in TRUE_DOMAINS or _reserved(host) or _regional(host), (
                sample.id,
                host,
            )
        assert used == declared, (sample.id, declared - used)


def _link_targets(content: str) -> list[str]:
    """Hosts the links open: bare URLs and decoded hrefs, not a label showing an address."""
    links = compare_link_text(content)
    labels = {link.text for link in links}
    urls = [u for u in extract_urls(content) if u not in labels] + [link.href for link in links]
    return [host for u in (urls or [content.strip()]) if (host := parse_url(u).host)]


def _carried_hosts(sample: Any) -> list[str]:
    links = run_checks(MessageKind.EMAIL, sample.content).evidence.links
    return [h for link in links for e in link.embedded if (h := parse_url(e.url).host)]


def test_phishing_links_use_code_style_lookalikes(samples: tuple[Any, ...]) -> None:
    """A link target is the company's own only when the attack runs on its service.

    A sender address may be a true domain: a spoofed From is the lesson of that sample.
    """
    for sample in [s for s in samples if s.group == "phishing"]:
        targets = _link_targets(sample.content)
        own = [h for h in targets if registrable_domain(h) in TRUE_DOMAINS]
        assert bool(own) == sample.abuses_true_domain, sample.id
        senders = [d for _, d in _ADDRESS.findall(sample.content)]
        for host in [*targets, *senders, *_carried_hosts(sample)]:
            if registrable_domain(host) in TRUE_DOMAINS or _reserved(host):
                continue
            # The structural rule does not depend on the company imitated.
            check_attacker_host(ORGANIZATIONS[0], host)


def test_no_address_is_a_plausible_real_mailbox(samples: tuple[Any, ...]) -> None:
    addresses = [a for s in samples for a in _ADDRESS.findall(s.content)]
    assert addresses
    for local, domain in addresses:
        assert _reserved(domain) or local.startswith("fixture-"), f"{local}@{domain}"


def test_phone_numbers_are_fictional(samples: tuple[Any, ...]) -> None:
    for sample in samples:
        _check_phone_numbers(sample.content)


def test_a_malformed_set_is_refused(script: ModuleType, tmp_path: Path) -> None:
    bad = tmp_path / "set.toml"
    bad.write_text(
        '[[sample]]\nid = "x"\nform = "fax"\nexpected = "suspicious"\n'
        'content = "hi"\ncanary = "hi"\n'
    )
    with pytest.raises(script.SampleError, match="unknown form"):
        script.load_samples(bad)
    bad.write_text(
        '[[sample]]\nid = "x"\nform = "sms"\nexpected = "maybe"\ncontent = "hi"\ncanary = "hi"\n'
    )
    with pytest.raises(script.SampleError, match="malformed"):
        script.load_samples(bad)
    bad.write_text(
        '[[sample]]\nid = "x"\nform = "sms"\nexpected = "suspicious"\n'
        'content = "hi"\ncanary = "hi"\nsurprise = 1\n'
    )
    with pytest.raises(script.SampleError, match="malformed"):
        script.load_samples(bad)
