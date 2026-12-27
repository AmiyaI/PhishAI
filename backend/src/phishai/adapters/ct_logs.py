"""Certificate transparency log client (crt.sh) using Python stdlib only.

Read-only HTTPS queries with strict timeout, size cap, no redirects, and no raw response
logging. Results are candidate hostnames for Brand Watch review (suspicion, not proof).
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, override

from phishai.domain.errors import UpstreamUnavailableError

CRT_SH_BASE = "https://crt.sh/"
CT_TIMEOUT_SECONDS = 8
MAX_CT_RESPONSE_BYTES = 1024 * 1024
MAX_CANDIDATE_HOSTS = 200
MIN_BRAND_CHARS = 3
MAX_HOST_CHARS = 253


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


class CrtShCtLogClient:
    """Queries public CT logs via crt.sh JSON API for brand keyword lookalikes."""

    def __init__(
        self,
        *,
        base_url: str = CRT_SH_BASE,
        timeout_seconds: int = CT_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("CT log base URL must use HTTPS.")
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def _decode_entries(self, raw: bytes) -> list[Any]:
        # For CT feeds larger than the cap, parse complete JSON objects from the bounded prefix.
        if len(raw) > MAX_CT_RESPONSE_BYTES:
            prefix = raw[:MAX_CT_RESPONSE_BYTES].decode("utf-8", errors="ignore")
            last_obj = prefix.rfind("}")
            if last_obj == -1 or not prefix.lstrip().startswith("["):
                raise UpstreamUnavailableError
            raw_text = prefix[: last_obj + 1].rstrip().rstrip(",") + "]"
        else:
            try:
                raw_text = raw.decode("utf-8")
            except UnicodeDecodeError as error:
                raise UpstreamUnavailableError from error
        try:
            entries: object = json.loads(raw_text)
        except ValueError as error:
            raise UpstreamUnavailableError from error
        if not isinstance(entries, list):
            raise UpstreamUnavailableError
        return entries

    def find_candidate_hosts(self, domain: str) -> tuple[str, ...]:
        brand = domain.split(".", 1)[0]
        if len(brand) < MIN_BRAND_CHARS:
            return ()
        query = urllib.parse.urlencode({"q": f"%{brand}%", "output": "json"})
        url = f"{self._base_url}/?{query}"
        request = urllib.request.Request(  # noqa: S310 - HTTPS base URL checked in __init__
            url,
            method="GET",
            headers={"Accept": "application/json", "User-Agent": "PhishAI-BrandWatch/1.0"},
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read(MAX_CT_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpstreamUnavailableError from error
        entries = self._decode_entries(raw)
        seen: dict[str, None] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            for field in ("common_name", "name_value"):
                value = entry.get(field)
                if not isinstance(value, str):
                    continue
                for line in value.splitlines():
                    host = line.strip().lower()
                    if host and len(host) <= MAX_HOST_CHARS:
                        seen[host] = None
                        if len(seen) >= MAX_CANDIDATE_HOSTS:
                            return tuple(seen)
        return tuple(seen)
