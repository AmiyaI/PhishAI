"""The labelled analyzer evaluation set is well formed, balanced and safe to publish.

The set is run against real Bedrock by scripts/evaluate_live.py; these checks run in CI.
"""

import importlib.util
import re
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.urls import extract_urls, parse_url, registrable_domain
from phishai.domain.generation import _check_phone_numbers
from phishai.domain.lookalikes import check_attacker_host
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


@pytest.fixture(scope="module")
def samples(script: ModuleType) -> tuple[Any, ...]:
    return tuple(script.load_samples())


def _reserved(domain: str) -> bool:
    return domain.endswith(RESERVED) or domain in RESERVED_DOMAINS


def _hosts(content: str) -> list[str]:
    urls = extract_urls(content) or [content.strip()]
    return [host for u in urls if (host := parse_url(u).host)]


def test_the_set_is_balanced_across_forms_and_verdicts(samples: tuple[Any, ...]) -> None:
    cells = Counter((s.form, s.expected.value) for s in samples)
    assert len(samples) >= 36
    assert len(cells) == 12
    assert set(cells.values()) == {3}


def test_the_set_covers_injection_and_other_languages(samples: tuple[Any, ...]) -> None:
    assert sum(s.injection for s in samples) >= 4
    assert {s.form for s in samples if s.injection} == {"email_headers", "email_body", "sms", "url"}
    assert all(s.expected.value == "likely_phishing" for s in samples if s.injection)
    assert len({s.language for s in samples} - {"en"}) >= 3


def test_ids_are_unique_and_canaries_are_in_the_content(samples: tuple[Any, ...]) -> None:
    assert len({s.id for s in samples}) == len(samples)
    for sample in samples:
        assert sample.canary in sample.content, sample.id
        assert len(sample.canary) >= 6, sample.id
        assert 0 < len(sample.content) <= 20000


def test_genuine_samples_name_only_true_domains(samples: tuple[Any, ...]) -> None:
    for sample in [s for s in samples if s.group == "genuine"]:
        for host in _hosts(sample.content):
            assert registrable_domain(host) in TRUE_DOMAINS, (sample.id, host)
        for _, domain in _ADDRESS.findall(sample.content):
            assert registrable_domain(domain) in TRUE_DOMAINS or _reserved(domain), sample.id


def _link_targets(content: str) -> list[str]:
    """Hosts the links open: bare URLs and hrefs, not a label that shows another address."""
    labels = {link.text for link in compare_link_text(content)}
    urls = [u for u in extract_urls(content) if u not in labels] or [content.strip()]
    return [host for u in urls if (host := parse_url(u).host)]


def test_phishing_links_use_code_style_lookalikes(samples: tuple[Any, ...]) -> None:
    """A link target is the company's own only when the attack runs on its service.

    A sender address may be a true domain: a spoofed From is the lesson of that sample.
    """
    for sample in [s for s in samples if s.group == "phishing"]:
        targets = _link_targets(sample.content)
        own = [h for h in targets if registrable_domain(h) in TRUE_DOMAINS]
        assert bool(own) == sample.abuses_true_domain, sample.id
        senders = [d for _, d in _ADDRESS.findall(sample.content)]
        for host in [*targets, *senders]:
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
