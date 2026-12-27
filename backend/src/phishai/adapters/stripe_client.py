"""Stripe Checkout and Billing Portal HTTP client using Python stdlib only.

Never logs secret keys, request bodies, or upstream error bodies. Only accepts HTTPS
endpoints (explicitly guarding against scheme downgrades or redirects).
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, override

from phishai.domain.b2b import PaidPlanTier
from phishai.domain.errors import UpstreamUnavailableError
from phishai.ports import StripeCheckoutResult, StripePortalResult

STRIPE_API_BASE = "https://api.stripe.com/v1"
STRIPE_TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 256 * 1024


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    @override
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


class StripeHttpClient:
    """Minimal Stripe REST client using urllib.request and form-encoded POST requests."""

    def __init__(
        self,
        secret_key: str,
        *,
        base_url: str = STRIPE_API_BASE,
        timeout_seconds: int = STRIPE_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("Stripe base URL must use HTTPS.")
        self._secret_key = secret_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def _post_form(self, path: str, fields: dict[str, str]) -> dict[str, Any]:
        if not self._secret_key:
            raise UpstreamUnavailableError
        url = f"{self._base_url}{path}"
        body = urllib.parse.urlencode(fields).encode("utf-8")
        request = urllib.request.Request(  # noqa: S310 - HTTPS base URL checked in __init__
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._secret_key}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpstreamUnavailableError from error
        if len(raw) > MAX_RESPONSE_BYTES:
            raise UpstreamUnavailableError
        try:
            parsed: object = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise UpstreamUnavailableError from error
        if not isinstance(parsed, dict):
            raise UpstreamUnavailableError
        return parsed

    def create_checkout_session(
        self,
        *,
        plan: PaidPlanTier,
        price_id: str,
        user_id: str,
        org_id: str | None,
        success_url: str,
        cancel_url: str,
    ) -> StripeCheckoutResult:
        fields: dict[str, str] = {
            "mode": "subscription",
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": org_id or user_id,
            "metadata[plan]": plan.value,
            "metadata[user_id]": user_id,
            "subscription_data[metadata][plan]": plan.value,
            "subscription_data[metadata][user_id]": user_id,
        }
        if org_id is not None:
            fields["metadata[org_id]"] = org_id
            fields["subscription_data[metadata][org_id]"] = org_id
        payload = self._post_form("/checkout/sessions", fields)
        session_id = payload.get("id")
        url = payload.get("url")
        if (
            not isinstance(session_id, str)
            or not session_id
            or not isinstance(url, str)
            or not url.startswith("https://")
        ):
            raise UpstreamUnavailableError
        return StripeCheckoutResult(session_id=session_id, url=url)

    def create_portal_session(self, *, customer_id: str, return_url: str) -> StripePortalResult:
        payload = self._post_form(
            "/billing_portal/sessions",
            {"customer": customer_id, "return_url": return_url},
        )
        url = payload.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise UpstreamUnavailableError
        return StripePortalResult(url=url)
