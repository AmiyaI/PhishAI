"""Read pasted email headers: sender alignment and authentication results."""

import re
from email import policy
from email.message import Message
from email.parser import HeaderParser
from email.utils import getaddresses

from phishai.domain.analyzer.urls import registrable_domain
from phishai.domain.models import DomainModel

_AUTH_RESULT = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
# The domain DMARC was evaluated for (RFC 8601 "header.from"), within the dmarc result.
_DMARC_DOMAIN = re.compile(r"\bdmarc\s*=\s*[a-z]+\b[^;]*?\bheader\.from\s*=\s*([^\s;()]+)", re.I)
_ADDRESS_IN_TEXT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SENDER_HEADERS = ("From", "Reply-To", "Return-Path", "Authentication-Results")
FAILED_RESULTS = frozenset({"fail", "softfail", "permerror"})


class HeaderReport(DomainModel):
    headers_found: bool
    from_display_name: str | None = None
    from_address: str | None = None
    # Every From address, in order. Alignment is checked against each, so a From added
    # above or below the real one cannot hide a mismatch.
    from_addresses: tuple[str, ...] = ()
    reply_to_address: str | None = None
    return_path_address: str | None = None
    reply_to_mismatch: bool = False
    return_path_mismatch: bool = False
    display_name_address_mismatch: bool = False
    # The display name, in any From, that shows an address other than its own.
    spoofing_display_name: str | None = None
    # A message has exactly one From header (RFC 5322); more means added or pasted text.
    multiple_from: bool = False
    # The worst result each method has in any Authentication-Results header: a failure
    # anywhere is reported, so a pass written above or below it cannot hide it.
    spf: str | None = None
    dkim: str | None = None
    dmarc: str | None = None
    # The domain a DMARC result was evaluated for (header.from). DMARC is always evaluated
    # for the From domain, so a result naming another one was not written for this From.
    dmarc_domain: str | None = None
    misaligned_dmarc_domains: tuple[str, ...] = ()
    # Some method has different results in different Authentication-Results headers.
    results_disagree: bool = False


def _first_address(value: str | None) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    for name, address in getaddresses([value]):
        if "@" in address:
            return name or None, address.lower()
    return None, None


def _domain(address: str) -> str | None:
    return registrable_domain(address.rpartition("@")[2])


def _misaligned(address: str | None, senders: list[str]) -> bool:
    """True when the address's domain differs from any From address's domain."""
    return address is not None and any(_domain(address) != _domain(s) for s in senders)


def _from_headers(message: Message) -> list[tuple[str | None, str | None]]:
    """(display name, address) of every From header, in order."""
    return [_first_address(str(value)) for value in message.get_all("From") or []]


def _names_another_address(name: str | None, address: str | None) -> bool:
    """A display name that shows an address other than the one it is sent from."""
    return any(a.lower() != address for a in _ADDRESS_IN_TEXT.findall(name or ""))


def _worse(current: str | None, result: str) -> bool:
    return current is None or (result in FAILED_RESULTS and current not in FAILED_RESULTS)


def parse_email_headers(content: str) -> HeaderReport:
    """Header facts from pasted raw email text. Missing headers yield an empty report."""
    message = HeaderParser(policy=policy.compat32).parsestr(content.lstrip())
    if not any(message.get(h) is not None for h in _SENDER_HEADERS):
        return HeaderReport(headers_found=False)

    froms = _from_headers(message)
    display_name = froms[0][0] if froms else None
    senders = [address for _, address in froms if address]
    sender = froms[0][1] if froms else None
    spoofing = next((n for n, a in froms if _names_another_address(n, a)), None)
    _, reply_to = _first_address(message.get("Reply-To"))
    _, return_path = _first_address(message.get("Return-Path"))

    results: dict[str, str] = {}
    seen: dict[str, set[str]] = {}
    dmarc_domains: list[str] = []
    dmarc_domain: str | None = None
    for header in map(str, message.get_all("Authentication-Results") or []):
        evaluated = _DMARC_DOMAIN.search(header)
        domain = evaluated.group(1).lower().rstrip(".") if evaluated else None
        dmarc_domains += [domain] if domain else []
        for name, value in _AUTH_RESULT.findall(header):
            method, result = name.lower(), value.lower()
            seen.setdefault(method, set()).add(result)
            if _worse(results.get(method), result):
                results[method] = result
                if method == "dmarc":
                    dmarc_domain = domain

    return HeaderReport(
        headers_found=True,
        from_display_name=display_name,
        from_address=sender,
        reply_to_address=reply_to,
        return_path_address=return_path,
        from_addresses=tuple(senders),
        reply_to_mismatch=_misaligned(reply_to, senders),
        return_path_mismatch=_misaligned(return_path, senders),
        display_name_address_mismatch=spoofing is not None,
        spoofing_display_name=spoofing,
        multiple_from=len(message.get_all("From") or []) > 1,
        spf=results.get("spf"),
        dkim=results.get("dkim"),
        dmarc=results.get("dmarc"),
        dmarc_domain=dmarc_domain,
        misaligned_dmarc_domains=tuple(
            dict.fromkeys(
                d
                for d in dmarc_domains
                if any(_domain(f) != registrable_domain(d) for f in senders)
            )
        ),
        results_disagree=any(len(values) > 1 for values in seen.values()),
    )
