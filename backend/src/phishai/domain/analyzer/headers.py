"""Read pasted email headers: sender alignment and authentication results."""

import re
from email import policy
from email.parser import HeaderParser
from email.utils import getaddresses

from phishai.domain.analyzer.urls import registrable_domain
from phishai.domain.models import DomainModel

_AUTH_RESULT = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
_ADDRESS_IN_TEXT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SENDER_HEADERS = ("From", "Reply-To", "Return-Path", "Authentication-Results")


class HeaderReport(DomainModel):
    headers_found: bool
    from_display_name: str | None = None
    from_address: str | None = None
    reply_to_address: str | None = None
    return_path_address: str | None = None
    reply_to_mismatch: bool = False
    return_path_mismatch: bool = False
    display_name_address_mismatch: bool = False
    spf: str | None = None
    dkim: str | None = None
    dmarc: str | None = None


def _first_address(value: str | None) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    for name, address in getaddresses([value]):
        if "@" in address:
            return name or None, address.lower()
    return None, None


def _domain(address: str) -> str | None:
    return registrable_domain(address.rpartition("@")[2])


def _misaligned(address: str | None, sender: str | None) -> bool:
    return address is not None and sender is not None and _domain(address) != _domain(sender)


def parse_email_headers(content: str) -> HeaderReport:
    """Header facts from pasted raw email text. Missing headers yield an empty report."""
    message = HeaderParser(policy=policy.compat32).parsestr(content.lstrip())
    if not any(message.get(h) is not None for h in _SENDER_HEADERS):
        return HeaderReport(headers_found=False)

    display_name, sender = _first_address(message.get("From"))
    _, reply_to = _first_address(message.get("Reply-To"))
    _, return_path = _first_address(message.get("Return-Path"))
    named = [a.lower() for a in _ADDRESS_IN_TEXT.findall(display_name or "")]

    results: dict[str, str] = {}
    for header in message.get_all("Authentication-Results") or []:
        for method, result in _AUTH_RESULT.findall(str(header)):
            results.setdefault(method.lower(), result.lower())

    return HeaderReport(
        headers_found=True,
        from_display_name=display_name,
        from_address=sender,
        reply_to_address=reply_to,
        return_path_address=return_path,
        reply_to_mismatch=_misaligned(reply_to, sender),
        return_path_mismatch=_misaligned(return_path, sender),
        display_name_address_mismatch=any(a != sender for a in named),
        spf=results.get("spf"),
        dkim=results.get("dkim"),
        dmarc=results.get("dmarc"),
    )
