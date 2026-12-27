"""The waitlist use case with fakes: the mode gate, the quota, the cap of admitted joins,
the hidden field (counted like any join, stored nowhere), the alarms' records, and what is
logged (never the address)."""

from datetime import UTC, datetime

import pytest

from phishai.domain.errors import (
    QuotaExceededError,
    ServiceBusyError,
    SignupOpenError,
    WaitlistBusyError,
    WaitlistFullError,
)
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaPolicy, QuotaScope
from phishai.domain.waitlist import (
    ConsentVersion,
    JoinOutcome,
    SignupMode,
    WaitlistEntry,
    WaitlistSource,
    network_principal,
)
from phishai.ports import QuotaCounts, TeamQuota, WaitlistAdmission
from phishai.quota_gate import QuotaGate
from phishai.waitlist_service import WAITLIST_COUNT_UNREADABLE, JoinRequest, WaitlistService
from tests.conftest import NETWORK_KEY

NOW = datetime(2026, 11, 25, 15, 30, tzinfo=UTC)
ADDRESS = "secret-address-7314@example.com"
IP = "198.51.100.23"
POLICY = QuotaPolicy(
    {
        QuotaKind.MODEL: QuotaLimits(1, 1),
        QuotaKind.AUDIO: QuotaLimits(1, 1),
        QuotaKind.POOL: QuotaLimits(1, 1),
        QuotaKind.WAITLIST: QuotaLimits(per_user=2, global_=3),
    }
)


class FakeStore:
    """The list and the day's counters, in memory, with the adapter's semantics."""

    def __init__(self) -> None:
        self.entries: dict[str, WaitlistEntry] = {}
        self.admitted = 0
        self.counted: list[tuple[str, QuotaKind]] = []
        self.usage: dict[tuple[str, QuotaKind], int] = {}
        self.global_usage: dict[QuotaKind, int] = {}

    def admit_waitlist_join(
        self, entry: WaitlistEntry, max_entries: int, *, store: bool
    ) -> WaitlistAdmission:
        assert entry.joined_at == NOW
        if self.admitted >= max_entries:
            return WaitlistAdmission(admitted=False, count=self.admitted)
        self.admitted += 1
        if store:
            self.entries[entry.email] = entry
        return WaitlistAdmission(admitted=True, count=self.admitted)

    def quota_counts(
        self, user_id: str, kind: QuotaKind, day: str, team_id: str | None = None
    ) -> QuotaCounts:
        return QuotaCounts(self.usage.get((user_id, kind), 0), self.global_usage.get(kind, 0))

    def consume_quota(
        self,
        user_id: str,
        kind: QuotaKind,
        day: str,
        limits: QuotaLimits,
        expires_at: int,
        *,
        team: TeamQuota | None = None,
    ) -> QuotaScope | None:
        assert team is None  # team mode is off here
        if self.usage.get((user_id, kind), 0) >= limits.per_user:
            return QuotaScope.USER
        if self.global_usage.get(kind, 0) >= limits.global_:
            return QuotaScope.GLOBAL
        self.usage[(user_id, kind)] = self.usage.get((user_id, kind), 0) + 1
        self.global_usage[kind] = self.global_usage.get(kind, 0) + 1
        self.counted.append((user_id, kind))
        return None


ROOMY = QuotaPolicy({**POLICY.limits, QuotaKind.WAITLIST: QuotaLimits(per_user=5, global_=50)})


def _service(
    store: FakeStore,
    mode: SignupMode = SignupMode.WAITLIST,
    max_entries: int = 10,
    policy: QuotaPolicy = POLICY,
) -> WaitlistService:
    return WaitlistService(
        store=store,
        quota=QuotaGate(store, policy, lambda: NOW),
        clock=lambda: NOW,
        mode=mode,
        max_entries=max_entries,
        network_key=NETWORK_KEY,
    )


def _request(email: str = ADDRESS, **changes: object) -> JoinRequest:
    values: dict[str, object] = {
        "email": email,
        "consent_version": ConsentVersion.V2026_11_25,
        "source": WaitlistSource.ADS,
        "honeypot": "",
    }
    values.update(changes)
    return JoinRequest(**values)  # type: ignore[arg-type]


def test_a_join_stores_the_minimum_and_counts_the_network() -> None:
    store = FakeStore()
    assert _service(store).join(_request(), IP) is JoinOutcome.ADMITTED
    assert store.entries == {
        ADDRESS: WaitlistEntry(
            email=ADDRESS, joined_at=NOW, consent_version="2026-11-25", source="ads"
        )
    }
    assert store.counted == [(network_principal(IP, NETWORK_KEY), QuotaKind.WAITLIST)]
    assert store.admitted == 1


def test_joining_again_rewrites_the_entry_and_counts_like_a_new_address() -> None:
    store = FakeStore()
    service = _service(store, policy=ROOMY)
    service.join(_request(), IP)
    assert service.join(_request(source=None), IP) is JoinOutcome.ADMITTED
    assert store.entries[ADDRESS].source is None
    assert store.admitted == 2


def test_in_open_mode_nothing_is_counted_or_stored() -> None:
    store = FakeStore()
    service = _service(store, SignupMode.OPEN)
    with pytest.raises(SignupOpenError):
        service.require_waitlist_mode()
    with pytest.raises(SignupOpenError):
        service.join(_request(), IP)
    assert store.entries == {}
    assert store.counted == []


def test_a_filled_hidden_field_is_counted_like_any_join_and_stored_nowhere() -> None:
    store = FakeStore()
    assert _service(store).join(_request(honeypot="https://spam.example"), IP) is (
        JoinOutcome.DISCARDED
    )
    assert store.entries == {}
    assert store.counted == [(network_principal(IP, NETWORK_KEY), QuotaKind.WAITLIST)]
    assert store.admitted == 1


def test_a_filled_hidden_field_meets_the_limits_and_the_cap_like_any_join() -> None:
    store = FakeStore()
    service = _service(store)
    service.join(_request(honeypot="x"), IP)
    service.join(_request(honeypot="x"), IP)
    with pytest.raises(QuotaExceededError):
        service.join(_request(honeypot="x"), IP)
    full = _service(FakeStore(), max_entries=1, policy=ROOMY)
    full.join(_request(), IP)
    with pytest.raises(WaitlistFullError):
        full.join(_request(honeypot="x"), IP)


def test_the_network_limit_refuses_before_anything_is_stored() -> None:
    store = FakeStore()
    service = _service(store)
    service.join(_request("a@example.com"), IP)
    service.join(_request("b@example.com"), IP)
    with pytest.raises(QuotaExceededError) as refused:
        service.join(_request("c@example.com"), IP)
    assert (refused.value.kind, refused.value.scope) == (QuotaKind.WAITLIST, QuotaScope.USER)
    assert set(store.entries) == {"a@example.com", "b@example.com"}


def test_the_global_limit_refuses_every_network() -> None:
    store = FakeStore()
    service = _service(store)
    service.join(_request("a@example.com"), "198.51.100.1")
    service.join(_request("b@example.com"), "198.51.100.2")
    service.join(_request("c@example.com"), "198.51.100.3")
    with pytest.raises(QuotaExceededError) as refused:
        service.join(_request("d@example.com"), "198.51.100.4")
    assert refused.value.scope is QuotaScope.GLOBAL


def test_the_global_limit_is_logged_for_the_alarm(log_records: list[str]) -> None:
    store = FakeStore()
    service = _service(store)
    for n in range(3):
        service.join(_request(f"{n}@example.com"), f"198.51.100.{n + 1}")
    assert not any(r.startswith("waitlist daily limit reached") for r in log_records)
    with pytest.raises(QuotaExceededError):
        service.join(_request("d@example.com"), "198.51.100.9")
    assert len([r for r in log_records if r.startswith("waitlist daily limit reached")]) == 1
    # A network's own limit is not everyone's: no alarm record.
    store.global_usage.clear()
    service.join(_request("e@example.com"), IP)
    service.join(_request("f@example.com"), IP)
    with pytest.raises(QuotaExceededError):
        service.join(_request("g@example.com"), IP)
    assert len([r for r in log_records if r.startswith("waitlist daily limit reached")]) == 1


def test_a_short_network_key_refuses_to_build() -> None:
    with pytest.raises(ValueError, match="network key"):
        WaitlistService(
            store=FakeStore(),
            quota=QuotaGate(FakeStore(), POLICY, lambda: NOW),
            clock=lambda: NOW,
            mode=SignupMode.WAITLIST,
            max_entries=1,
            network_key=b"short",
        )


def test_a_full_list_refuses_new_and_listed_addresses_alike() -> None:
    store = FakeStore()
    service = _service(store, max_entries=1, policy=ROOMY)
    service.join(_request(), IP)
    with pytest.raises(WaitlistFullError):
        service.join(_request(), "198.51.100.99")
    with pytest.raises(WaitlistFullError):
        service.join(_request("new@example.com"), "198.51.100.98")


def test_near_capacity_is_logged_for_the_alarm_without_the_address(
    log_records: list[str],
) -> None:
    store = FakeStore()
    service = _service(store, max_entries=3, policy=ROOMY)
    service.join(_request("a@example.com"), "198.51.100.1")
    service.join(_request("b@example.com"), "198.51.100.2")
    assert not any("waitlist near capacity" in r for r in log_records)
    service.join(_request(ADDRESS), "198.51.100.3")
    near = [r for r in log_records if r.startswith("waitlist near capacity")]
    assert len(near) == 1
    assert "'waitlist_count': 3" in near[0]
    assert "'waitlist_max_entries': 3" in near[0]
    with pytest.raises(WaitlistFullError):
        service.join(_request("d@example.com"), "198.51.100.4")
    assert len([r for r in log_records if r.startswith("waitlist near capacity")]) == 2


def test_no_log_record_ever_carries_the_address_or_the_network(
    log_records: list[str],
) -> None:
    store = FakeStore()
    service = _service(store, max_entries=4, policy=ROOMY)
    service.join(_request(), IP)
    service.join(_request(), IP)
    service.join(_request(honeypot="x"), IP)
    service.join(_request("second@example.com"), IP)
    with pytest.raises(WaitlistFullError):
        service.join(_request("other@example.com"), "198.51.100.200")
    assert log_records
    joined = "\n".join(log_records)
    assert "secret-address-7314" not in joined
    assert "example.com" not in joined
    assert IP not in joined
    assert network_principal(IP, NETWORK_KEY) not in joined


class UnreadCountStore(FakeStore):
    """The admission is decided, but the count could not be read afterwards."""

    def admit_waitlist_join(
        self, entry: WaitlistEntry, max_entries: int, *, store: bool
    ) -> WaitlistAdmission:
        decided = super().admit_waitlist_join(entry, max_entries, store=store)
        return WaitlistAdmission(admitted=decided.admitted, count=None)


def test_an_unread_count_never_changes_the_answer_and_is_logged_for_the_alarm(
    log_records: list[str],
) -> None:
    store = UnreadCountStore()
    service = _service(store, max_entries=1, policy=ROOMY)
    assert service.join(_request(), IP) is JoinOutcome.ADMITTED
    assert ADDRESS in store.entries
    with pytest.raises(WaitlistFullError):
        service.join(_request("b@example.com"), "198.51.100.2")
    unread = [r for r in log_records if r.startswith(WAITLIST_COUNT_UNREADABLE)]
    assert len(unread) == 2
    assert not any(r.startswith("waitlist near capacity") for r in log_records)
    assert not any(ADDRESS in r for r in log_records)


def test_a_busy_admission_is_reported_as_counted_but_not_stored() -> None:
    class BusyStore(FakeStore):
        def admit_waitlist_join(
            self, entry: WaitlistEntry, max_entries: int, *, store: bool
        ) -> WaitlistAdmission:
            raise ServiceBusyError(7)

    store = BusyStore()
    with pytest.raises(WaitlistBusyError) as raised:
        _service(store).join(_request(), IP)
    assert raised.value.retry_after_seconds == 7
    assert store.counted == [(network_principal(IP, NETWORK_KEY), QuotaKind.WAITLIST)]
    assert store.entries == {}
