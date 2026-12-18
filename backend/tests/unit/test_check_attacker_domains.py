"""The attacker domain registration check. Nothing here sends a request or a DNS query."""

import importlib.util
import json
import socket
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.lookalikes import ATTACKER_TLDS, HOSTING_PLATFORMS, attacker_registrables

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_attacker_domains.py"
SERVERS = {t: f"https://rdap.{t}.example/" for t in {*ATTACKER_TLDS, "app", "site", "online"}}
RDAP = "application/rdap+json"
NAME = "calm-one-two10.com"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_attacker_domains", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rdap(script: ModuleType, code: int, name: str) -> Any:
    """A genuine RDAP answer: the domain object for a 200, the error object otherwise."""
    if code == 200:
        body: dict[str, Any] = {"objectClassName": "domain", "ldhName": name.upper()}
    else:
        body = {"errorCode": code, "title": "Not Found"}
    return script.Answer(code, f"{RDAP}; charset=utf-8", json.dumps(body).encode())


def _checker(
    script: ModuleType,
    answers: Mapping[str, Any],
    *,
    servers: dict[str, str] = SERVERS,
    dig_out: str = "",
) -> tuple[Any, list[str], list[list[str]]]:
    """A checker whose servers answer each name as `answers` says: a status (sent as a
    genuine RDAP answer), an Answer as given, or None for a network failure; 404 otherwise."""
    requested: list[str] = []
    digs: list[list[str]] = []

    def get(url: str) -> Any:
        requested.append(url)
        name = url.rsplit("/", 1)[1]
        answer = answers.get(name, 404)
        return _rdap(script, answer, name) if isinstance(answer, int) else answer

    def run_dig(args: list[str]) -> str:
        digs.append(args)
        return "a.nic.test.\nb.nic.test.\n" if "+short" in args else dig_out

    checker = script.Checker(servers, get=get, run_dig=run_dig, sleep=lambda _s: None)
    return checker, requested, digs


def _answer(script: ModuleType, status: int, media: str, body: object) -> Any:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return script.Answer(status, media, raw)


@pytest.mark.parametrize(
    ("status", "media", "body", "result"),
    [
        (200, RDAP, {"objectClassName": "domain", "ldhName": NAME}, "registered"),
        (200, "application/json", {"objectClassName": "domain", "ldhName": f"{NAME}."},
         "registered"),
        (404, RDAP, {"errorCode": 404, "title": "Not Found"}, "free"),
        (404, "application/json; charset=utf-8", {"errorCode": 404}, "free"),
        # A 404 that is not an RDAP not-found answer says nothing about the name.
        (404, "text/html", b"<html><body>404 Not Found</body></html>", "unknown"),
        (404, RDAP, b"", "unknown"),
        (404, RDAP, b"{not json", "unknown"),
        (404, RDAP, {"title": "Not Found"}, "unknown"),
        (404, RDAP, {"errorCode": "404"}, "unknown"),
        (404, RDAP, {"errorCode": True}, "unknown"),
        (404, RDAP, {"errorCode": 500}, "unknown"),
        (404, RDAP, [{"errorCode": 404}], "unknown"),
        (404, "", {"errorCode": 404}, "unknown"),
        # A 200 is registered only with the domain object of that very name.
        (200, "text/html", b"<html>parked</html>", "unknown"),
        (200, RDAP, {"objectClassName": "entity", "ldhName": NAME}, "unknown"),
        (200, RDAP, {"objectClassName": "domain", "ldhName": "other-one-two10.com"}, "unknown"),
        (200, RDAP, {"objectClassName": "domain"}, "unknown"),
        (200, RDAP, {"errorCode": 404}, "unknown"),
        (400, RDAP, {"errorCode": 400}, "unknown"),
        (403, RDAP, {"errorCode": 403}, "unknown"),
        (0, "", b"", "unknown"),  # UNSAFE_DESTINATION
    ],
)  # fmt: skip
def test_only_a_genuine_rdap_answer_decides_and_anything_else_is_unknown(
    script: ModuleType, status: int, media: str, body: object, result: str
) -> None:
    assert script.classify_rdap(_answer(script, status, media, body), NAME) == result


def test_no_answer_and_an_oversized_one_are_unknown(script: ModuleType) -> None:
    assert script.classify_rdap(None, NAME) == "unknown"
    big = {"errorCode": 404, "pad": "x" * script._MAX_BODY}
    assert script.classify_rdap(_answer(script, 404, RDAP, big), NAME) == "unknown"


def test_bare_404s_for_every_name_fail_the_run(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Status-only 404s (a proxy's error page) once certified every name as free."""
    page = script.Answer(404, "text/html", b"<html>Not Found</html>")
    checker = script.Checker(SERVERS, get=lambda _url: page, sleep=lambda _s: None)
    monkeypatch.setattr(script, "demo_hosts", set)
    assert script.main([], checker) == 1
    assert {status for status, _ in checker.cache.values()} == {"unknown"}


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


def test_the_bootstrap_maps_each_ending_to_its_first_plain_https_server(
    script: ModuleType,
) -> None:
    data = {
        "services": [
            [["com", "NET"], ["http://rdap.v.test/x/", "https://rdap.v.test/x"]],
            [["insecure"], ["http://only.test/"]],
            [["odd"], ["https://user@rdap.odd.test/", "https://rdap.odd.test\\@evil.test/"]],
            [["mixed"], ["https://u:p@bad.test/", "https://rdap.mixed.test/"]],
        ]
    }
    servers = script.load_bootstrap(lambda _url: data)
    assert servers == {
        "com": "https://rdap.v.test/x/",
        "net": "https://rdap.v.test/x/",
        "mixed": "https://rdap.mixed.test/",
    }


class _Hops:
    """A fake network: each URL's answer and each host's addresses. Records what is sent."""

    def __init__(
        self,
        answers: dict[str, tuple[int, dict[str, str], str]],
        addresses: Mapping[str, list[str]] | None = None,
    ) -> None:
        self.answers = answers
        self.addresses = dict(addresses or {})
        self.sent: list[Any] = []

    def resolve(self, host: str, _port: int) -> list[str]:
        if host == "unresolvable.test":
            raise socket.gaierror("no such host")
        if host[0].isdigit() or ":" in host:
            return [host]
        return self.addresses.get(host, ["8.8.8.8"])

    def send(self, target: Any, headers: Mapping[str, str]) -> tuple[int, dict[str, str], bytes]:
        self.sent.append(target)
        assert headers["User-Agent"].startswith("phishai")
        status, answer_headers, body = self.answers.get(
            f"https://{target.host}{target.path}", (404, {}, "")
        )
        return status, answer_headers, body.encode()


START = "https://rdap.public.test/domain/x.com"


def test_the_bootstrap_file_is_read_only_from_a_public_https_server(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    bootstrap = json.dumps({"services": [[["com"], ["https://rdap.v.test/"]]]})
    hops = _Hops({script.BOOTSTRAP_URL: (200, {"content-type": "application/json"}, bootstrap)})
    monkeypatch.setattr(
        script.fetch, "__kwdefaults__", {"resolve_host": hops.resolve, "send": hops.send}
    )
    assert script.load_bootstrap(script.fetch_json) == {"com": "https://rdap.v.test/"}
    hops.answers[script.BOOTSTRAP_URL] = (302, {"location": "http://127.0.0.1/dns.json"}, "")
    with pytest.raises(SystemExit, match="public HTTPS"):
        script.fetch_json(script.BOOTSTRAP_URL)


@pytest.mark.parametrize(
    "destination",
    [
        "http://rdap.public.test/domain/x.com",  # not https
        "https://127.0.0.1/x",  # loopback
        "https://169.254.169.254/latest/meta-data/",  # link-local (instance metadata)
        "https://10.0.0.5/x",  # private
        "https://192.168.1.1/x",
        "https://224.0.0.1/x",  # multicast
        "https://240.0.0.1/x",  # reserved
        "https://0.0.0.0/x",  # unspecified
        "https://[::1]/x",
        "https://[fe80::1]/x",
        "https://[::ffff:127.0.0.1]/x",  # IPv4-mapped loopback
        "https://[fc00::1]/x",  # unique local
        "https://inside.test/x",  # a name that resolves to a private address
        "https://split.test/x",  # a name with a public and a private address
        "https://user@rdap.public.test/x",  # userinfo
        "ftp://rdap.public.test/x",
    ],
)
def test_a_redirect_to_anything_but_public_https_is_not_followed(
    script: ModuleType, destination: str
) -> None:
    hops = _Hops(
        {START: (302, {"location": destination}, "")},
        {"inside.test": ["10.1.2.3"], "split.test": ["8.8.4.4", "127.0.0.1"]},
    )
    answer = script.fetch(START, RDAP, resolve_host=hops.resolve, send=hops.send)
    assert answer == script.Answer(script.UNSAFE_DESTINATION)
    assert [t.host for t in hops.sent] == ["rdap.public.test"]  # the redirect is not followed
    assert script.classify_rdap(answer, "x.com") == "unknown"


@pytest.mark.parametrize(
    "url", ["http://rdap.public.test/", "https://127.0.0.1/", "https://inside.test/"]
)
def test_a_url_that_is_not_public_https_is_never_requested(script: ModuleType, url: str) -> None:
    hops = _Hops({}, {"inside.test": ["172.16.0.1"]})
    answer = script.fetch(url, RDAP, resolve_host=hops.resolve, send=hops.send)
    assert answer == script.Answer(script.UNSAFE_DESTINATION)
    assert hops.sent == []


def test_public_https_redirects_are_followed_up_to_the_limit(script: ModuleType) -> None:
    body = json.dumps({"errorCode": 404})
    hops = _Hops(
        {
            START: (301, {"location": "https://rdap.next.test/v1/domain/x.com"}, ""),
            "https://rdap.next.test/v1/domain/x.com": (307, {"location": "/v2/domain/x.com"}, ""),
            "https://rdap.next.test/v2/domain/x.com": (404, {"content-type": RDAP}, body),
        }
    )
    answer = script.fetch(START, RDAP, resolve_host=hops.resolve, send=hops.send)
    assert answer == script.Answer(404, RDAP, body.encode())
    assert [t.address for t in hops.sent] == ["8.8.8.8"] * 3  # each to its checked address
    assert script.classify_rdap(answer, "x.com") == "free"


def test_too_many_redirects_or_one_without_a_location_are_unknown(script: ModuleType) -> None:
    unsafe = script.Answer(script.UNSAFE_DESTINATION)
    loop = _Hops({START: (302, {"location": START}, "")})
    assert script.fetch(START, RDAP, resolve_host=loop.resolve, send=loop.send) == unsafe
    assert len(loop.sent) == script._MAX_REDIRECTS + 1
    nowhere = _Hops({START: (302, {}, "")})
    assert script.fetch(START, RDAP, resolve_host=nowhere.resolve, send=nowhere.send) == unsafe


def test_network_failures_are_none_and_refusals_carry_retry_after(script: ModuleType) -> None:
    hops = _Hops({START: (429, {"retry-after": "120"}, "")})
    answer = script.fetch(START, RDAP, resolve_host=hops.resolve, send=hops.send)
    assert (answer.status, answer.retry_after) == (429, 120.0)
    unresolvable = "https://unresolvable.test/x"
    assert script.fetch(unresolvable, RDAP, resolve_host=hops.resolve, send=hops.send) is None

    def broken(_target: Any, _headers: Mapping[str, str]) -> tuple[int, dict[str, str], bytes]:
        raise TimeoutError

    assert script.fetch(START, RDAP, resolve_host=hops.resolve, send=broken) is None


def test_an_unsafe_destination_is_never_retried(script: ModuleType) -> None:
    checker, requested, _ = _checker(script, {NAME: script.Answer(script.UNSAFE_DESTINATION)})
    assert checker.lookup(NAME) == ("unknown", "RDAP")
    assert len(requested) == 1


def test_the_connection_goes_to_the_checked_address_with_the_host_for_tls(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    connected: list[tuple[str, int]] = []
    wrapped: list[str | None] = []
    sentinel = object()

    def create_connection(address: tuple[str, int], _timeout: float) -> object:
        connected.append(address)
        return sentinel

    def wrap_socket(sock: object, server_hostname: str | None = None) -> object:
        assert sock is sentinel
        wrapped.append(server_hostname)
        return sock

    monkeypatch.setattr(script.socket, "create_connection", create_connection)
    target = script.Target("rdap.public.test", 443, "8.8.8.8", "/domain/x.com")
    connection = script._PinnedHTTPSConnection(target, timeout=5)
    monkeypatch.setattr(connection._tls, "wrap_socket", wrap_socket)
    connection.connect()
    assert connected == [("8.8.8.8", 443)]
    assert wrapped == ["rdap.public.test"]
    assert connection.sock is sentinel


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("8.8.8.8", True),
        ("2001:4860:4860::8888", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("100.64.0.1", False),  # shared address space
        ("169.254.169.254", False),
        ("224.0.0.251", False),
        ("::ffff:10.0.0.1", False),
        ("fe80::1%en0", False),
        ("not an address", False),
    ],
)
def test_only_public_addresses_are_public(script: ModuleType, address: str, public: bool) -> None:
    assert script.is_public(address) is public


def test_resolve_lists_each_address_once(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    infos = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:4860:4860::8888", 443, 0, 0)),
    ]
    monkeypatch.setattr(script.socket, "getaddrinfo", lambda *_a, **_k: infos)
    assert script.resolve("rdap.public.test", 443) == ["2001:4860:4860::8888", "8.8.8.8"]


def test_a_refusing_server_is_retried_then_unknown(script: ModuleType) -> None:
    refused = script.Answer(429)
    down = script.Answer(503)
    checker, requested, _ = _checker(
        script, {"busy-one-two10.com": refused, "down-one-two10.com": down}
    )
    assert checker.lookup("busy-one-two10.com") == ("unknown", "RDAP")
    assert checker.lookup("down-one-two10.com") == ("unknown", "RDAP")
    assert len(requested) == 2 * 4
    # A lookup is made once per run.
    checker.lookup("busy-one-two10.com")
    assert len(requested) == 2 * 4


def test_a_server_that_refuses_is_paced_slower_for_the_rest_of_the_run(
    script: ModuleType,
) -> None:
    checker, _, _ = _checker(script, {"busy-one-two10.com": script.Answer(429)})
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

    def get(url: str) -> Any:
        requested.append(url)
        if ".com.example" in url:
            return script.Answer(429, retry_after=86_400.0)
        return _rdap(script, 404, url.rsplit("/", 1)[1])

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
    assert checker.cache[glyph] == ("free", "RDAP")


def _run(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    answers: Mapping[str, Any],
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
    answers: dict[str, Any] = {taken: 200, flaky: None}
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
