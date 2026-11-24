"""The attacker domain registration check. Nothing here sends a request or a DNS query."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.lookalikes import ATTACKER_TLDS, HOSTING_PLATFORMS, attacker_registrables

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_attacker_domains.py"
SERVERS = {t: f"https://rdap.{t}.example/" for t in {*ATTACKER_TLDS, "app", "site", "online"}}


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_attacker_domains", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _checker(
    script: ModuleType,
    answers: dict[str, int | None],
    *,
    servers: dict[str, str] = SERVERS,
    dig_out: str = "",
) -> tuple[Any, list[str], list[list[str]]]:
    requested: list[str] = []
    digs: list[list[str]] = []

    def get(url: str) -> tuple[int, float | None] | None:
        requested.append(url)
        code = answers.get(url.rsplit("/", 1)[1], 404)
        return None if code is None else (code, None)

    def run_dig(args: list[str]) -> str:
        digs.append(args)
        return "a.nic.test.\nb.nic.test.\n" if "+short" in args else dig_out

    checker = script.Checker(servers, get=get, run_dig=run_dig, sleep=lambda _s: None)
    return checker, requested, digs


@pytest.mark.parametrize(
    ("code", "status"),
    [(200, "registered"), (404, "free"), (400, "unknown"), (403, "unknown"), (None, "unknown")],
)
def test_rdap_answers_are_read_and_anything_unclear_is_unknown(
    script: ModuleType, code: int | None, status: str
) -> None:
    assert script.classify_rdap(code) == status


@pytest.mark.parametrize(
    ("output", "status"),
    [
        (";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1", "registered"),
        (";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 2", "free"),
        (";; ->>HEADER<<- opcode: QUERY, status: REFUSED, id: 3", "unknown"),
        (";; connection timed out; no servers could be reached", "unknown"),
    ],
)
def test_dns_statuses_are_read_and_anything_unclear_is_unknown(
    script: ModuleType, output: str, status: str
) -> None:
    assert script.classify_dns(output) == status


def test_the_bootstrap_maps_each_ending_to_its_https_server(script: ModuleType) -> None:
    data = {
        "services": [
            [["com", "NET"], ["http://rdap.v.test/x/", "https://rdap.v.test/x"]],
            [["insecure"], ["http://only.test/"]],
        ]
    }
    servers = script.load_bootstrap(lambda _url: data)
    assert servers == {"com": "https://rdap.v.test/x/", "net": "https://rdap.v.test/x/"}


def test_a_refusing_server_is_retried_then_unknown(script: ModuleType) -> None:
    checker, requested, _ = _checker(script, {"busy-one-two10.com": 429, "down-one-two10.com": 503})
    assert checker.lookup("busy-one-two10.com") == ("unknown", "RDAP")
    assert checker.lookup("down-one-two10.com") == ("unknown", "RDAP")
    assert len(requested) == 2 * 4
    # A lookup is made once per run.
    checker.lookup("busy-one-two10.com")
    assert len(requested) == 2 * 4


def test_a_server_that_refuses_is_paced_slower_for_the_rest_of_the_run(
    script: ModuleType,
) -> None:
    checker, _, _ = _checker(script, {"busy-one-two10.com": 429})
    pauses: list[float] = []
    checker.sleep = pauses.append
    checker.lookup("busy-one-two10.com")
    server = "rdap.com.example"
    assert checker.pace[server] == min(1.0 * 2**4, script._MAX_INTERVAL)
    checker.lookup("calm-one-two10.com")
    assert pauses[-1] == checker.pace[server]  # later requests to it wait longer


def test_a_spent_quota_stops_asking_that_server_and_fails_the_run(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    requested: list[str] = []

    def get(url: str) -> tuple[int, float | None]:
        requested.append(url)
        return (429, 86_400.0) if ".com.example" in url else (404, None)

    checker = script.Checker(SERVERS, get=get, sleep=lambda _s: None)
    monkeypatch.setattr(script, "demo_hosts", set)
    assert script.main([], checker) == 1
    assert sum(".com.example" in url for url in requested) == 1
    out = capsys.readouterr().out
    assert "quota ran out, rerun later: rdap.com.example" in out


def test_an_ending_without_rdap_falls_back_to_its_own_servers(script: ModuleType) -> None:
    checker, requested, digs = _checker(
        script, {}, dig_out=";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 2"
    )
    assert checker.lookup("demo-host-name.co") == ("free", "DNS at the ending's servers")
    assert not requested
    asked = [d for d in digs if "+short" not in d]
    assert {d[-1] for d in asked} == {"@a.nic.test.", "@b.nic.test."}
    assert all("+norecurse" in d for d in asked)


def test_homoglyph_names_are_looked_up_in_ascii(script: ModuleType) -> None:
    checker, requested, _ = _checker(script, {})
    glyph = next(d for d, source in attacker_registrables().items() if source == "homoglyph")
    checker.check([glyph])
    assert requested[0].endswith(f"/domain/{glyph}")
    assert glyph.startswith("xn--")


def _run(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    answers: dict[str, int | None],
    argv: list[str],
    servers: dict[str, str] = SERVERS,
) -> tuple[int, list[str]]:
    checker, requested, _ = _checker(script, answers, servers=servers)
    monkeypatch.setattr(script, "demo_hosts", lambda: {"demo-only-host.com"})
    return script.main(argv, checker), requested


def test_every_constructible_name_and_the_demo_hosts_are_looked_up(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, requested = _run(script, monkeypatch, {}, [])
    assert code == 0
    names = {url.rsplit("/", 1)[1] for url in requested}
    assert names == set(attacker_registrables()) | {"demo-only-host.com"}
    assert len(requested) == len(names)  # each once
    out = capsys.readouterr().out
    assert "no sampling" in out
    assert "not that it stays free" in out


def test_a_registered_or_unknown_domain_fails_the_run_until_listed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    taken, flaky = HOSTING_PLATFORMS[0], HOSTING_PLATFORMS[1]
    answers: dict[str, int | None] = {taken: 200, flaky: None}
    assert _run(script, monkeypatch, answers, [])[0] == 1

    listed = tmp_path / "registered.txt"
    listed.write_text("# header\n")
    monkeypatch.setattr(script, "LIST_PATH", listed)
    assert _run(script, monkeypatch, answers, ["--write"])[0] == 1  # the unknown one still fails
    assert listed.read_text().splitlines()[1:] == [taken]
    assert _run(script, monkeypatch, {}, [])[0] == 0


def test_an_ending_construction_uses_without_rdap_fails_the_run(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    servers = {t: s for t, s in SERVERS.items() if t != "xyz"}
    checker, _, _ = _checker(
        script, {}, servers=servers, dig_out=";; ->>HEADER<<- status: NXDOMAIN, id: 2"
    )
    monkeypatch.setattr(script, "demo_hosts", set)
    assert script.main([], checker) == 1
    assert "without RDAP: xyz" in capsys.readouterr().out
