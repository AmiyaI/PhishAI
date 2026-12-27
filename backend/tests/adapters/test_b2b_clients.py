"""HTTP adapter unit tests for StripeHttpClient and CrtShCtLogClient with mocked urlopen."""

import io
import json
import urllib.error
from typing import Any

import pytest

from phishai.adapters.ct_logs import CrtShCtLogClient
from phishai.adapters.stripe_client import StripeHttpClient
from phishai.domain.b2b import PaidPlanTier
from phishai.domain.errors import UpstreamUnavailableError


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._stream = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_stripe_client_rejects_non_https_and_creates_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        StripeHttpClient("sk_test", base_url="http://api.stripe.com")

    client = StripeHttpClient("sk_test_123")
    captured: list[Any] = []

    def fake_open(req: Any, timeout: int = 10) -> _FakeResponse:
        captured.append(req)
        if req.full_url.endswith("/checkout/sessions"):
            return _FakeResponse(
                json.dumps(
                    {"id": "cs_123", "url": "https://checkout.stripe.example/pay/cs_123"}
                ).encode()
            )
        return _FakeResponse(
            json.dumps({"url": "https://billing.stripe.example/portal/123"}).encode()
        )

    monkeypatch_opener = fake_open
    monkeypatch.setattr(client._opener, "open", monkeypatch_opener)
    checkout = client.create_checkout_session(
        plan=PaidPlanTier.TEAM,
        price_id="price_team",
        user_id="user-1",
        org_id="org-12345678",
        success_url="https://phishai.example/app/teams?billing=success",
        cancel_url="https://phishai.example/app/teams?billing=cancel",
    )
    assert checkout.session_id == "cs_123"
    assert checkout.url.startswith("https://")
    assert captured[0].headers["Authorization"] == "Bearer sk_test_123"

    portal = client.create_portal_session(
        customer_id="cus_123",
        return_url="https://phishai.example/app/teams",
    )
    assert portal.url == "https://billing.stripe.example/portal/123"


def test_stripe_client_fails_closed_on_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = StripeHttpClient("")
    with pytest.raises(UpstreamUnavailableError):
        empty.create_portal_session(customer_id="cus_1", return_url="https://example.com")

    client = StripeHttpClient("sk_test")

    def raise_url(*_a: object, **_kw: object) -> _FakeResponse:
        raise urllib.error.URLError("down")

    monkeypatch.setattr(client._opener, "open", raise_url)
    with pytest.raises(UpstreamUnavailableError):
        client.create_portal_session(customer_id="cus_1", return_url="https://example.com")

    monkeypatch.setattr(client._opener, "open", lambda *_a, **_kw: _FakeResponse(b"not-json"))
    with pytest.raises(UpstreamUnavailableError):
        client.create_portal_session(customer_id="cus_1", return_url="https://example.com")

    monkeypatch.setattr(
        client._opener, "open", lambda *_a, **_kw: _FakeResponse(b'{"url":"http://insecure"}')
    )
    with pytest.raises(UpstreamUnavailableError):
        client.create_portal_session(customer_id="cus_1", return_url="https://example.com")


def test_ct_log_client_parses_hosts_and_handles_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        CrtShCtLogClient(base_url="http://crt.sh")

    client = CrtShCtLogClient()
    assert client.find_candidate_hosts("a.com") == ()

    payload = json.dumps(
        [
            {"common_name": "acme-login.com", "name_value": "acme-verify.net\n*.acme.example"},
            {"common_name": "acme-login.com"},
            "ignored",
        ]
    ).encode()
    monkeypatch.setattr(client._opener, "open", lambda *_a, **_kw: _FakeResponse(payload))
    hosts = client.find_candidate_hosts("acme.example")
    assert hosts == ("acme-login.com", "acme-verify.net", "*.acme.example")

    def raise_timeout(*_a: object, **_kw: object) -> _FakeResponse:
        raise TimeoutError

    monkeypatch.setattr(client._opener, "open", raise_timeout)
    with pytest.raises(UpstreamUnavailableError):
        client.find_candidate_hosts("acme.example")

    monkeypatch.setattr(client._opener, "open", lambda *_a, **_kw: _FakeResponse(b'{"not":"list"}'))
    with pytest.raises(UpstreamUnavailableError):
        client.find_candidate_hosts("acme.example")


def test_ct_log_client_handles_truncated_large_response(monkeypatch: pytest.MonkeyPatch) -> None:
    client = CrtShCtLogClient()
    first = json.dumps({"common_name": "acme-login.example", "name_value": "acme-login.example"})
    filler = json.dumps({"common_name": "padding.example", "name_value": "x" * 1024})
    big = "[" + first + "," + ",".join([filler] * 1100) + "]"
    assert len(big.encode("utf-8")) > 1024 * 1024
    monkeypatch.setattr(client._opener, "open", lambda *_a, **_kw: _FakeResponse(big.encode()))
    hosts = client.find_candidate_hosts("acme.example")
    assert "acme-login.example" in hosts
    assert "padding.example" in hosts

    garbage = b"x" * (1024 * 1024 + 10)
    monkeypatch.setattr(client._opener, "open", lambda *_a, **_kw: _FakeResponse(garbage))
    with pytest.raises(UpstreamUnavailableError):
        client.find_candidate_hosts("acme.example")
