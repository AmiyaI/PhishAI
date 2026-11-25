"""The waitlist use case behind joinWaitlist (docs/architecture.md, Waitlist).

Order of checks: the environment's sign up mode, then the hidden field (a filled one is
answered like any other request and stored nowhere, before anything is counted), then the
network's and the global daily quota, then the list itself, whose maximum size refuses a
new and a listed address alike. Logs carry the outcome, the coarse source and counts,
never the address or the network.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from phishai.domain.errors import SignupOpenError, WaitlistFullError
from phishai.domain.quota import QuotaKind
from phishai.domain.waitlist import (
    ConsentVersion,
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

# The record the stack's alarm counts (infra/function-contract.json, logMetrics).
WAITLIST_NEAR_CAPACITY = "waitlist near capacity"


@dataclass(frozen=True, slots=True)
class JoinRequest:
    email: str  # normalised by the request model (domain.waitlist.normalise_email)
    consent_version: ConsentVersion
    source: WaitlistSource | None
    honeypot: str


class WaitlistService:
    def __init__(
        self,
        *,
        store: WaitlistStore,
        quota: QuotaGate,
        clock: Callable[[], datetime],
        mode: SignupMode,
        max_entries: int,
    ) -> None:
        if max_entries < 1:
            raise ValueError("the waitlist needs a maximum size of at least 1")
        self._store = store
        self._quota = quota
        self._clock = clock
        self._mode = mode
        self._max_entries = max_entries

    def require_waitlist_mode(self) -> None:
        """Refuse while sign up is open: there is no waitlist then. Checked before the
        request body is read, so an open environment answers every request alike."""
        if self._mode is not SignupMode.WAITLIST:
            raise SignupOpenError

    def join(self, request: JoinRequest, source_ip: str) -> JoinOutcome:
        self.require_waitlist_mode()
        if request.honeypot:
            self._log(JoinOutcome.DISCARDED, request.source)
            return JoinOutcome.DISCARDED
        self._quota.consume(network_principal(source_ip), QuotaKind.WAITLIST)
        entry = WaitlistEntry(
            email=request.email,
            joined_at=self._clock(),
            consent_version=request.consent_version.value,
            source=request.source.value if request.source else None,
        )
        result = self._store.add_waitlist_entry(entry, self._max_entries, entry.joined_at)
        self._log(result.outcome, request.source)
        if near_capacity(result.count, self._max_entries):
            logger.warning(
                WAITLIST_NEAR_CAPACITY,
                extra={"waitlist_count": result.count, "waitlist_max_entries": self._max_entries},
            )
        if result.outcome is JoinOutcome.FULL:
            raise WaitlistFullError
        return result.outcome

    @staticmethod
    def _log(outcome: JoinOutcome, source: WaitlistSource | None) -> None:
        logger.info(
            "waitlist request",
            extra={"waitlist_outcome": outcome.value, "waitlist_source": source or "unknown"},
        )
