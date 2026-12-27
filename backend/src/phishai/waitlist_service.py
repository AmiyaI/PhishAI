"""The waitlist use case behind joinWaitlist (docs/architecture.md, Waitlist).

Every request that reaches this service takes the same path, so no answer, and no
sequence of answers, depends on whether an address is listed or whether the hidden field
was filled: the environment's sign up mode (for the waitlist; an interest's own list is
open in both), then the network's and the global daily quota, then one admission under the
list's cap, which counts admitted joins, not addresses. Only then does the hidden field
matter, and only to the store: a filled one stores nothing.
Logs carry the outcome and counts only: nothing the request sent (not the address, the
source or the hidden field) and not the network, as the privacy page says
(tests/api/test_logs_match_the_privacy_page.py).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from phishai.domain.errors import (
    QuotaExceededError,
    ServiceBusyError,
    SignupOpenError,
    WaitlistBusyError,
    WaitlistFullError,
)
from phishai.domain.quota import QuotaKind, QuotaScope
from phishai.domain.waitlist import (
    MIN_NETWORK_KEY_BYTES,
    ConsentVersion,
    Interest,
    JoinOutcome,
    SignupMode,
    WaitlistEntry,
    WaitlistSource,
    near_capacity,
    network_principal,
)
from phishai.observability import logger
from phishai.ports import WaitlistStore
from phishai.quota_gate import QuotaGate

# The records the stack's alarms count (infra/function-contract.json, logMetrics).
WAITLIST_NEAR_CAPACITY = "waitlist near capacity"
WAITLIST_DAILY_LIMIT_REACHED = "waitlist daily limit reached"
# A join's admission was decided, but the count could not be read after it: whether the
# list is near capacity is unknown, so the near capacity alarm counts this record too.
WAITLIST_COUNT_UNREADABLE = "waitlist count unreadable"


@dataclass(frozen=True, slots=True)
class JoinRequest:
    email: str  # normalised by the request model (domain.waitlist.normalise_email)
    consent_version: ConsentVersion
    source: WaitlistSource | None
    honeypot: str
    interest: Interest | None = None  # an interest's own list, or the waitlist


class WaitlistService:
    def __init__(
        self,
        *,
        store: WaitlistStore,
        quota: QuotaGate,
        clock: Callable[[], datetime],
        mode: SignupMode,
        max_entries: int,
        network_key: bytes,
    ) -> None:
        if max_entries < 1:
            raise ValueError("the waitlist needs a maximum size of at least 1")
        if len(network_key) < MIN_NETWORK_KEY_BYTES:
            raise ValueError(f"the network key must be at least {MIN_NETWORK_KEY_BYTES} bytes")
        self._store = store
        self._quota = quota
        self._clock = clock
        self._mode = mode
        self._max_entries = max_entries
        self._network_key = network_key

    def require_waitlist_mode(self, *, names_interest: bool = False) -> None:
        """Refuse a request for the waitlist while sign up is open: there is none then. An
        interest list is open in both modes. Checked before the request body is validated,
        so an open environment answers every request that names no interest alike."""
        if self._mode is not SignupMode.WAITLIST and not names_interest:
            raise SignupOpenError

    def join(self, request: JoinRequest, source_ip: str) -> JoinOutcome:
        self.require_waitlist_mode(names_interest=request.interest is not None)
        try:
            self._quota.consume(network_principal(source_ip, self._network_key), QuotaKind.WAITLIST)
        except QuotaExceededError as refused:
            if refused.scope is QuotaScope.GLOBAL:
                # Real visitors are being turned away until midnight UTC: the alarm says so.
                logger.warning(WAITLIST_DAILY_LIMIT_REACHED)
            raise
        entry = WaitlistEntry(
            email=request.email,
            joined_at=self._clock(),
            consent_version=request.consent_version.value,
            source=request.source.value if request.source else None,
            interest=request.interest,
        )
        caught = bool(request.honeypot)
        try:
            admission = self._store.admit_waitlist_join(entry, self._max_entries, store=not caught)
        except ServiceBusyError as busy:
            # The daily limits above already counted this join; its admission was not made.
            raise WaitlistBusyError(busy.retry_after_seconds) from busy
        # From here the outcome is decided and stored: nothing below may turn it into a
        # failure, so monitoring only logs.
        if not admission.admitted:
            outcome = JoinOutcome.FULL
        else:
            outcome = JoinOutcome.DISCARDED if caught else JoinOutcome.ADMITTED
        logger.info("waitlist request", extra={"waitlist_outcome": outcome.value})
        if admission.count is None:
            logger.warning(WAITLIST_COUNT_UNREADABLE)
        elif near_capacity(admission.count, self._max_entries):
            logger.warning(
                WAITLIST_NEAR_CAPACITY,
                extra={
                    "waitlist_count": admission.count,
                    "waitlist_max_entries": self._max_entries,
                },
            )
        if outcome is JoinOutcome.FULL:
            raise WaitlistFullError
        return outcome
