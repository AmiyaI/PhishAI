"""Interfaces the service depends on. Adapters implement them; tests can substitute them."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from phishai.domain.analysis import Analysis, MessageKind
from phishai.domain.analyzer.checks import CheckReport
from phishai.domain.b2b import (
    BillingEventRecord,
    CertificateRecord,
    OrganizationRecord,
    OrgInviteRecord,
    PaidPlanTier,
    UserB2BRecord,
)
from phishai.domain.generation import GenerationPlan
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
from phishai.domain.progression.pool import Reservation
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope
from phishai.domain.waitlist import WaitlistEntry


class AttemptAlreadyRecordedError(Exception):
    """An attempt for this scenario already exists; the first one wins."""


class ProfileVersionConflictError(Exception):
    """The profile changed since it was read, or the write met contention; re-read and retry."""


class ProgressionLogOutOfStepError(RuntimeError):
    """The learner's stored logs do not hold what their state counts: a log page has entries
    the state does not know of (its PROGRESSION item was deleted or restored alone, while its
    log pages stayed). Not retried: every later write would fail the same way. Resetting a
    learner means deleting every USER#<sub> item (backend/scripts/reset_learner.py)."""


@dataclass(frozen=True, slots=True)
class StoredScenario:
    """A learner's generated scenario and the moment it stops being available."""

    scenario: Scenario
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class QuotaCounts:
    """How many calls a day's counters have counted: the learner's and everyone's."""

    user: int
    global_: int


class QuotaCounters(Protocol):
    """The daily counters every quota check reads and increments (quota_gate.py). The
    caller is a learner, the scheduled filler, or for the waitlist a network."""

    def quota_counts(self, user_id: str, kind: QuotaKind, day: str) -> QuotaCounts:
        """The caller's and the global counter for the day, read strongly consistently
        (0 for a counter not written yet)."""
        ...

    def consume_quota(
        self, user_id: str, kind: QuotaKind, day: str, limits: QuotaLimits, expires_at: int
    ) -> QuotaScope | None:
        """Count one call against the caller's and the global counter, atomically.

        Returns None when both were incremented, or the scope whose limit is reached, in
        which case neither was. Contention that outlasts the retries raises
        ServiceBusyError and other storage errors raise too, so callers fail closed.
        """
        ...


@dataclass(frozen=True, slots=True)
class WaitlistAdmission:
    """Whether a join was admitted under the cap, and the count of admitted joins after.

    `count` is None when the count could not be read after the admission was decided: the
    admission stands, and only monitoring is affected."""

    admitted: bool
    count: int | None


class WaitlistStore(Protocol):
    def admit_waitlist_join(
        self, entry: WaitlistEntry, max_entries: int, *, store: bool
    ) -> WaitlistAdmission:
        """Count one join against max_entries and, when it is admitted and `store` is set,
        write the entry, both or neither. A listed address's entry keeps its first join
        (day, consent version, source, expiry) and gets a new revision.

        The cap counts admitted joins, not addresses: a new address, a listed one and a
        join that stores nothing (`store` False, the hidden field) each add one while the
        count is below max_entries and the owner has not closed the list, and the count
        never depends on what is listed, so neither does any answer (docs/architecture.md,
        Waitlist). Every call makes the same storage operations, with the same expressions,
        whatever is listed and whatever `store` says. Persistent contention raises
        ServiceBusyError, and any other storage error raises, only while the outcome is
        undecided: once the admission is decided, nothing raises, and a count that cannot
        be read afterwards is None."""
        ...


class Repository(QuotaCounters, Protocol):
    def get_scenario(self, user_id: str, scenario_id: str) -> StoredScenario | None: ...

    def put_scenario(self, user_id: str, scenario: Scenario, expires_at: datetime) -> None: ...

    def get_attempt(self, user_id: str, scenario_id: str) -> Attempt | None: ...

    def get_profile(self, user_id: str) -> LearnerProfile: ...

    def save_attempt(
        self, user_id: str, attempt: Attempt, profile: LearnerProfile, expected_version: int
    ) -> None: ...

    def claim_audio(
        self, user_id: str, scenario_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """Atomically claim the right to synthesize one scenario's audio until expires_at.

        True for exactly one of several concurrent callers; False while another live claim
        exists. A claim whose expiry has passed can be taken over, so a crashed synthesis
        never blocks forever. Storage errors raise, so callers fail closed.
        """
        ...

    def release_audio_claim(
        self, user_id: str, scenario_id: str, token: str, now: datetime
    ) -> None:
        """Free the claim at once if token still owns it; otherwise do nothing."""
        ...

    def claim_pool_audio(
        self, use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """claim_audio for a pool item: one claim per item, whoever asks, so one synthesis
        serves every learner."""
        ...

    def release_pool_audio_claim(
        self, use: ItemUse, item_id: str, token: str, now: datetime
    ) -> None:
        """release_audio_claim for a pool item."""
        ...


@dataclass(frozen=True, slots=True)
class ServedSets:
    """Every scenario and template a learner has been served, in practice, ever."""

    ids: frozenset[str]
    templates: frozenset[str]
    # The (template, UTC date) of every serving (templateDays): when each premise was met,
    # which spaced revisits read (docs/progression.md, Spaced revisits).
    days: frozenset[tuple[str, date]] = frozenset()


@dataclass(frozen=True, slots=True)
class PoolEntry:
    """A pool scenario, with its answer, and the descriptor rounds choose it by."""

    scenario: Scenario
    item: PoolItem


@dataclass(frozen=True, slots=True)
class PoolSnapshot:
    """The pool as one read saw it: its descriptors, the fills in progress (lapsed ones
    included; phishai.domain.progression.pool.live_reservations filters them) and the
    revision every pool write advances, so a reservation is made against what was read."""

    items: tuple[PoolItem, ...] = ()
    reserved: tuple[Reservation, ...] = ()
    revision: int = 0
    count: int = 0  # descriptors in the index; equals len(items) when they were read


class PoolAddOutcome(StrEnum):
    ADDED = "added"  # indexed: rounds can serve it now
    PARKED = "parked"  # stored but not indexed, because the index stayed busy; the
    # scheduled filler indexes it (adopt_parked), so the paid item is not lost
    DUPLICATE = "duplicate"  # its template was already published: discarded, never served


@dataclass(frozen=True, slots=True)
class LearnerWrite:
    """What one progression event writes, all in one transaction with the learner state.

    `served` are the items a new round serves, numbered from `served_from` (the state's
    served count before the round), so each lands in its page of the served sets. `closed`
    is the round the event closed, kept until `closed_expires_at` so a retried completion
    returns what it earned. `answers` and `events` are what the event appends to the
    learner's answer log and module event log, numbered from `answers_from` and
    `events_from` (the state's log counts before the event).
    """

    state: LearnerState
    expected_version: int
    served: tuple[PoolItem, ...] = ()
    served_from: int = 0
    # The UTC date the round served them, recorded per template (templateDays): when each
    # premise was last met, which spaced revisits read (ServedSets.days).
    served_on: date | None = None
    closed: ClosedRecord | None = None
    closed_expires_at: datetime | None = None
    answers: tuple[AnswerEntry, ...] = ()
    answers_from: int = 0
    events: tuple[ModuleEvent, ...] = ()
    events_from: int = 0

    def __post_init__(self) -> None:
        if self.served and self.served_on is None:
            raise ValueError("served items are recorded with the day they were served")
        if self.state.answer_log_count != self.answers_from + len(self.answers):
            raise ValueError("the state counts the answers this write appends")
        if self.state.module_event_count != self.events_from + len(self.events):
            raise ValueError("the state counts the module events this write appends")


class ProgressionStore(Protocol):
    """Per learner progression and the shared scenario pool. Every read is strongly
    consistent: exactly-once payment and fresh serving depend on reading what the
    previous event wrote."""

    def get_learner(self, user_id: str) -> LearnerState: ...

    def get_served(self, user_id: str, served_count: int) -> ServedSets: ...

    def save_learner(self, user_id: str, write: LearnerWrite) -> None:
        """Write the state if its stored version is still `expected_version`, with the
        served sets and the closed round, all or nothing. Raises
        ProfileVersionConflictError when the state changed or the write met contention
        (re-read and retry); ServiceBusyError when throttled past the SDK's retries."""
        ...

    def get_closed_round(self, user_id: str, round_id: str) -> ClosedRecord | None: ...

    def get_answer_log(self, user_id: str, start: int, stop: int) -> tuple[AnswerEntry, ...]:
        """Entries `start` to `stop` (exclusive) of the learner's answer log, in order; only
        the pages that hold them are read."""
        ...

    def get_module_events(self, user_id: str, start: int, stop: int) -> tuple[ModuleEvent, ...]:
        """Entries `start` to `stop` (exclusive) of the learner's module event log."""
        ...

    def get_pool(self, use: ItemUse) -> PoolSnapshot: ...

    def get_pool_entry(self, use: ItemUse, item_id: str) -> PoolEntry | None: ...

    def reserve_fill(
        self, use: ItemUse, reservation: Reservation, expected_revision: int, now: datetime
    ) -> bool:
        """Record a fill in progress if the pool is still at `expected_revision`, dropping
        lapsed reservations in the same write. False when the pool changed or the write met
        contention: re-read and plan again."""
        ...

    def release_fill(self, use: ItemUse, token: str, now: datetime) -> None:
        """Drop the reservation this token holds, best effort (it lapses anyway)."""
        ...

    def add_pool_item(
        self, use: ItemUse, scenario: Scenario, item: PoolItem, token: str | None = None
    ) -> PoolAddOutcome:
        """Publish a scenario and its descriptor, claim its template for good and drop the
        reservation `token` holds, all or nothing; retried on contention. A template that
        is already published is DUPLICATE (nothing added). When contention outlasts the
        retries the item is PARKED, never lost."""
        ...

    def adopt_parked(self, use: ItemUse) -> int:
        """Publish the parked items (no model call); returns how many were indexed."""
        ...

    def claim_pool_audio(
        self, use: ItemUse, item_id: str, token: str, now: datetime, expires_at: datetime
    ) -> bool:
        """Repository.claim_pool_audio: one claim per pool item, whoever renders it."""
        ...

    def release_pool_audio_claim(
        self, use: ItemUse, item_id: str, token: str, now: datetime
    ) -> None: ...


class ScenarioGenerator(Protocol):
    def generate(self, plan: GenerationPlan, scenario_id: str) -> Scenario:
        """A scenario for the plan that passed domain validation.

        Raises ModelOutputError when the model's output is unusable, after at most one
        corrected regeneration that the caller's single quota unit also covers.
        """
        ...


class MessageAnalyzer(Protocol):
    def analyze(self, kind: MessageKind, content: str, checks: CheckReport) -> Analysis: ...


def pool_audio_owner(use: ItemUse) -> str:
    """The AudioStore owner of a pool's audio: shared by every learner, and never a learner
    id (those never contain a slash)."""
    return f"pool/{use.value}"


class AudioStore(Protocol):
    """Audio per owner and scenario. The owner is a learner id for their own generated
    scenarios, or pool_audio_owner for the shared pool. The storage layout is the
    adapter's concern."""

    @property
    def url_ttl_seconds(self) -> int: ...

    def exists(self, owner: str, scenario_id: str) -> bool: ...

    def synthesize(self, owner: str, scenario_id: str, text: str) -> None: ...

    def presign(self, owner: str, scenario_id: str) -> str: ...


class B2BConflictError(Exception):
    """A conditional B2B write conflicted with a concurrent update or existing item."""


@dataclass(frozen=True, slots=True)
class StripeCheckoutResult:
    session_id: str
    url: str


@dataclass(frozen=True, slots=True)
class StripePortalResult:
    url: str


class StripeClient(Protocol):
    def create_checkout_session(
        self,
        *,
        plan: PaidPlanTier,
        price_id: str,
        user_id: str,
        org_id: str | None,
        success_url: str,
        cancel_url: str,
    ) -> StripeCheckoutResult: ...

    def create_portal_session(self, *, customer_id: str, return_url: str) -> StripePortalResult: ...


class CtLogClient(Protocol):
    def find_candidate_hosts(self, domain: str) -> tuple[str, ...]:
        """Return candidate hostnames observed in public CT logs for a monitored domain."""
        ...


class B2BStore(Protocol):
    def get_learner(self, user_id: str) -> LearnerState: ...

    def get_user_b2b(self, user_id: str) -> UserB2BRecord: ...

    def get_org(self, org_id: str) -> OrganizationRecord | None: ...

    def create_org(
        self,
        org: OrganizationRecord,
        creator_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None: ...

    def update_org(self, org: OrganizationRecord, expected_version: int) -> None: ...

    def get_org_invite(self, code_hash: str) -> OrgInviteRecord | None: ...

    def put_org_invite(self, invite: OrgInviteRecord) -> None: ...

    def redeem_org_invite(
        self,
        *,
        code_hash: str,
        expected_used_count: int,
        org: OrganizationRecord,
        expected_org_version: int,
        user_id: str,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None: ...

    def remove_org_member(
        self,
        *,
        org: OrganizationRecord,
        expected_org_version: int,
        user_id: str,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None: ...

    def get_certificate(self, certificate_id: str) -> CertificateRecord | None: ...

    def issue_certificate(
        self,
        cert: CertificateRecord,
        user_b2b: UserB2BRecord,
        expected_user_version: int,
    ) -> None: ...

    def record_billing_event(
        self,
        event: BillingEventRecord,
        org: OrganizationRecord | None = None,
        expected_org_version: int | None = None,
    ) -> bool:
        """Atomically record a billing event (False when already processed) and update org."""
        ...
