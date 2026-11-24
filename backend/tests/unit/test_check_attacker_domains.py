"""The attacker domain DNS check. Nothing here sends a DNS query."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from phishai.domain.lookalikes import HOSTING_PLATFORMS

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_attacker_domains.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_attacker_domains", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("output", "status"),
    [
        (";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1", "registered"),
        (";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 2", "free"),
        (";; ->>HEADER<<- opcode: QUERY, status: SERVFAIL, id: 3", "unknown"),
        (";; connection timed out; no servers could be reached", "unknown"),
    ],
)
def test_dig_statuses_are_read_and_anything_unclear_is_unknown(
    script: ModuleType, output: str, status: str
) -> None:
    assert script.classify(output) == status


def test_the_sample_covers_every_technique_the_services_and_the_demo(
    script: ModuleType,
) -> None:
    sample = script.constructed(1, 0)
    assert {t for techniques in sample.values() for t in techniques} >= {
        t for t in script.Technique if t is not script.Technique.IP_ADDRESS
    }
    assert script.demo_hosts()
    assert not script.demo_hosts() & {"paypal.com", "apple.com"}


def test_a_registered_or_unknown_domain_fails_the_run_until_listed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    taken, flaky = HOSTING_PLATFORMS[0], HOSTING_PLATFORMS[1]

    def lookup(domain: str) -> str:
        return {taken: "registered", flaky: "unknown"}.get(domain, "free")

    monkeypatch.setattr(script, "constructed", lambda *_: {})
    monkeypatch.setattr(script, "demo_hosts", set)
    assert script.main([], lookup) == 1

    listed = tmp_path / "registered.txt"
    listed.write_text("# header\n")
    monkeypatch.setattr(script, "LIST_PATH", listed)
    assert script.main(["--write"], lookup) == 1  # the unknown one still fails
    assert listed.read_text().splitlines()[1:] == [taken]

    monkeypatch.setattr(script, "check", lambda names, _lookup: dict.fromkeys(names, "free"))
    assert script.main([], lookup) == 0
