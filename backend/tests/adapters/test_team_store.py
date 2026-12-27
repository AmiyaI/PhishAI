"""Teams on moto (phishai.adapters.teams): all or nothing writes, races, and what leaving
and deleting erase."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import LOG_PAGE, DynamoRepository
from phishai.adapters.teams import DynamoTeamStore
from phishai.domain.progression.learner import LearnerState
from phishai.domain.quota import QuotaKind, QuotaLimits, QuotaScope
from phishai.domain.stored import revised
from phishai.domain.teams import changes
from phishai.domain.teams.changes import TeamChange
from phishai.domain.teams.model import MemberProgress, TeamState
from phishai.ports import (
    LearnerWrite,
    ProfileVersionConflictError,
    TeamConflictError,
    TeamCredit,
    TeamPointer,
    TeamQuota,
    TeamWrite,
)
from tests.conftest import TABLE
from tests.unit.teams.factories import NOW, TEXT, invited, team

LATER = NOW + timedelta(days=700)


@pytest.fixture
def store(dynamodb: DynamoDBClient) -> DynamoTeamStore:
    return DynamoTeamStore(dynamodb, TABLE, sleep=lambda _: None)


def write(change: TeamChange, replaces: TeamPointer | None = None) -> TeamWrite:
    return TeamWrite(
        state=change.state,
        expected_version=change.state.version - 1,
        entry=change.entry,
        entry_expires_at=LATER,
        joined=change.joined,
        replaces=replaces,
        gone=change.gone,
    )


def created(store: DynamoTeamStore, number: int = 0) -> TeamState:
    change = changes.create(
        team_id=str(number) * 32,
        member_id=f"member-owner-{number}",
        user_id=f"user-owner-{number}",
        name="Harbour Dental",
        display_name="Rosa",
        time_zone="Europe/Paris",
        disclosure=TEXT,
        now=NOW,
    )
    store.save_team(write(change))
    return change.state


def joins(state: TeamState, who: str, token: str = "one") -> TeamChange:  # noqa: S107
    return changes.join(
        state,
        token,
        member_id=f"member-{who}",
        user_id=f"user-{who}",
        display_name=who.title(),
        disclosure=TEXT,
        seat_limit=50,
        now=NOW,
    )


def with_link(store: DynamoTeamStore, state: TeamState) -> TeamState:
    change = changes.invite(
        state,
        state.members[0].user_id,
        invitation_id="invitation-1",
        secret_hash=changes.secret_hash("one"),
        label=None,
        expires_in_days=7,
        max_uses=50,
        now=NOW,
    )
    store.save_team(write(change))
    return change.state


def with_member(store: DynamoTeamStore, who: str = "ana") -> TeamState:
    change = joins(with_link(store, created(store)), who)
    store.save_team(write(change))
    return change.state


def items(dynamodb: DynamoDBClient) -> dict[tuple[str, str], dict[str, Any]]:
    found = dynamodb.scan(TableName=TABLE)["Items"]
    return {(i["pk"]["S"], i["sk"]["S"]): dict(i) for i in found}


def credit(state: TeamState, who: str, version: int = 0) -> LearnerWrite:
    progress = MemberProgress(version=version + 1, round_days=(date(2026, 3, 3),) * (version + 1))
    return LearnerWrite(
        state=LearnerState(version=version + 1),
        expected_version=version,
        credit=TeamCredit(
            team_id=state.id,
            member_id=f"member-{who}",
            progress=progress,
            expected_version=version,
            expires_at=LATER,
        ),
    )


def test_a_team_reads_back_as_it_was_saved(store: DynamoTeamStore) -> None:
    state = with_member(store)
    assert store.get_team(state.id) == state
    pointer = store.get_team_pointer("user-ana")
    assert pointer == TeamPointer(state.id, "member-ana")
    assert store.get_member_progress(state.id, "member-ana") == MemberProgress()
    kinds = [e.kind.value for e in store.get_team_activity(state.id, 0, state.activity_count)]
    assert kinds == ["team_created", "invitation_created", "member_joined"]


def test_nothing_is_found_where_nothing_was_saved(store: DynamoTeamStore) -> None:
    assert store.get_team("f" * 32) is None
    assert store.get_team_pointer("user-nobody") is None
    assert store.get_team_activity("f" * 32, 0, 60) == ()


def test_two_changes_made_from_one_reading_never_both_succeed(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = with_link(store, created(store))
    store.save_team(write(joins(state, "ana")))
    before = items(dynamodb)
    with pytest.raises(TeamConflictError):
        store.save_team(write(joins(state, "ben")))
    assert items(dynamodb) == before  # no pointer, no log entry


def test_an_account_joins_one_team_whatever_races(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    one = with_link(store, created(store, 1))
    two = with_link(store, created(store, 2))
    store.save_team(write(joins(one, "ana")))
    before = items(dynamodb)
    with pytest.raises(TeamConflictError):
        store.save_team(write(joins(two, "ana")))
    assert items(dynamodb) == before


def test_a_stale_pointer_is_replaced_only_as_it_was_read(store: DynamoTeamStore) -> None:
    one = with_link(store, created(store, 1))
    joined = joins(one, "ana").state
    store.save_team(write(joins(one, "ana")))
    store.close_team(joined, NOW)  # deleted, with nothing erased yet
    stale = store.get_team_pointer("user-ana")
    assert stale is not None
    two = with_link(store, created(store, 2))
    wrong = TeamPointer(stale.team_id, "member-other")
    with pytest.raises(TeamConflictError):
        store.save_team(write(joins(two, "ana"), wrong))
    store.save_team(write(joins(two, "ana"), stale))
    assert store.get_team_pointer("user-ana") == TeamPointer(two.id, "member-ana")


def test_leaving_erases_the_person_in_the_same_write(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = with_member(store)
    DynamoRepository(dynamodb, TABLE).save_learner("user-ana", credit(state, "ana"))
    store.save_team(write(changes.leave(state, "user-ana", NOW)))
    assert store.get_team_pointer("user-ana") is None
    assert store.get_member_progress(state.id, "member-ana") is None
    for key in (("TEAMOF#user-ana", "TEAM"), (f"TEAM#{state.id}", "MEMBER#member-ana")):
        left = items(dynamodb)[key]
        assert set(left) == {"pk", "sk", "version", "expiresAt"}
        assert int(left["expiresAt"]["N"]) == int(NOW.timestamp())
    team_item = items(dynamodb)[(f"TEAM#{state.id}", "TEAM")]
    assert "user-ana" not in json.dumps(team_item)
    assert "Ana" not in json.dumps(team_item)


def test_someone_who_left_can_join_again_as_someone_new(store: DynamoTeamStore) -> None:
    state = with_member(store)
    left = changes.leave(state, "user-ana", NOW)
    store.save_team(write(left))
    again = changes.join(
        left.state,
        "one",
        member_id="member-ana-2",
        user_id="user-ana",
        display_name="Ana",
        disclosure=TEXT,
        seat_limit=50,
        now=NOW,
    )
    store.save_team(write(again))
    pointer = store.get_team_pointer("user-ana")
    assert pointer is not None
    assert pointer.member_id == "member-ana-2"
    assert store.get_member_progress(state.id, "member-ana-2") == MemberProgress()


def test_a_round_is_credited_with_the_write_that_closes_it(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = with_member(store)
    repo = DynamoRepository(dynamodb, TABLE)
    repo.save_learner("user-ana", credit(state, "ana"))
    repo.save_learner("user-ana", credit(state, "ana", 1))
    progress = store.get_member_progress(state.id, "member-ana")
    assert progress is not None
    assert progress.version == 2
    # A round written from an old reading of either item changes neither.
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner("user-ana", credit(state, "ana", 1))
    assert store.get_member_progress(state.id, "member-ana") == progress


@pytest.mark.parametrize("rounds", [0, 1])
def test_a_round_finished_while_leaving_is_not_credited(
    store: DynamoTeamStore, dynamodb: DynamoDBClient, rounds: int
) -> None:
    """The credit was worked out before the person left and is written after."""
    state = with_member(store)
    repo = DynamoRepository(dynamodb, TABLE)
    for n in range(rounds):
        repo.save_learner("user-ana", credit(state, "ana", n))
    late = credit(state, "ana", rounds)
    store.save_team(write(changes.leave(state, "user-ana", NOW)))
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner("user-ana", late)
    assert store.get_member_progress(state.id, "member-ana") is None
    assert repo.get_learner("user-ana").version == rounds  # nothing written: to be retried


def test_deleting_a_team_leaves_nothing_anyone_can_read(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = with_member(store)
    DynamoRepository(dynamodb, TABLE).save_learner("user-ana", credit(state, "ana"))
    store.close_team(state, NOW)
    assert store.get_team(state.id) is None
    assert store.erase_team(state, NOW) == 0
    assert store.get_team_pointer("user-ana") is None
    assert store.get_team_activity(state.id, 0, 25) == ()
    for (pk, _), item in items(dynamodb).items():
        if pk.startswith("TEAM"):
            assert set(item) <= {"pk", "sk", "version", "expiresAt"}, item
            assert int(item["expiresAt"]["N"]) == int(NOW.timestamp())


def test_deleting_from_an_old_reading_deletes_nothing(store: DynamoTeamStore) -> None:
    state = with_member(store)
    with pytest.raises(TeamConflictError):
        store.close_team(revised(state, version=state.version - 1), NOW)
    assert store.get_team(state.id) == state


def test_erasing_never_touches_a_pointer_to_another_team(store: DynamoTeamStore) -> None:
    state = with_member(store)
    store.close_team(state, NOW)
    two = with_link(store, created(store, 2))
    stale = store.get_team_pointer("user-ana")
    change = changes.join(
        two,
        "one",
        member_id="member-new",
        user_id="user-ana",
        display_name="Ana",
        disclosure=TEXT,
        seat_limit=50,
        now=NOW,
    )
    store.save_team(write(change, stale))
    store.erase_team(state, NOW)
    pointer = store.get_team_pointer("user-ana")
    assert pointer is not None
    assert pointer.team_id == two.id


def test_what_a_deletion_left_about_one_person_goes_and_nobody_elses(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = with_member(store)
    DynamoRepository(dynamodb, TABLE).save_learner("user-ana", credit(state, "ana"))
    store.close_team(state, NOW)
    pointer = store.get_team_pointer("user-ana")
    assert pointer is not None
    before = items(dynamodb)
    assert store.erase_membership("user-ana", pointer, NOW) == 0
    mine = {("TEAMOF#user-ana", "TEAM"), (f"TEAM#{state.id}", "MEMBER#member-ana")}
    after = items(dynamodb)
    assert {k for k in after if after[k] != before[k]} == mine
    for key in mine:
        assert set(after[key]) == {"pk", "sk", "version", "expiresAt"}


def test_a_pointer_that_is_already_gone_is_not_a_failure(store: DynamoTeamStore) -> None:
    """A person looks at their team while it is being erased: both erase their pointer."""
    state = with_member(store)
    store.close_team(state, NOW)
    pointer = store.get_team_pointer("user-ana")
    assert pointer is not None
    assert store.erase_membership("user-ana", pointer, NOW) == 0
    assert store.erase_membership("user-ana", pointer, NOW) == 0
    assert store.erase_team(state, NOW) == 0


@pytest.mark.parametrize("code", ["InternalServerError", "ThrottlingException"])
def test_what_cannot_be_erased_is_counted_and_the_rest_still_goes(
    store: DynamoTeamStore, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    state = with_member(store)
    store.close_team(state, NOW)
    real = store._client.transact_write_items
    calls = iter(range(100))

    def flaky(**kwargs: Any) -> Any:
        if next(calls) == 0:
            raise ClientError({"Error": {"Code": code}}, "TransactWriteItems")
        return real(**kwargs)

    monkeypatch.setattr(store._client, "transact_write_items", flaky)
    assert store.erase_team(state, NOW) == 1
    assert store.get_team_pointer("user-ana") is None


def test_the_log_runs_over_its_pages_and_skips_expired_ones(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    state = created(store)
    for n in range(LOG_PAGE + 3):
        change = changes.rename(state, "user-owner-0", f"Name {n}", NOW + timedelta(minutes=n))
        assert change is not None
        store.save_team(write(change))
        state = change.state
    assert state.activity_count == LOG_PAGE + 4
    assert len(store.get_team_activity(state.id, 0, state.activity_count)) == LOG_PAGE + 4
    middle = store.get_team_activity(state.id, LOG_PAGE - 2, LOG_PAGE + 2)
    assert [e.at for e in middle] == [
        NOW + timedelta(minutes=n) for n in range(LOG_PAGE - 3, LOG_PAGE + 1)
    ]
    dynamodb.delete_item(
        TableName=TABLE, Key={"pk": {"S": f"TEAM#{state.id}"}, "sk": {"S": "ACTIVITY#0"}}
    )
    assert len(store.get_team_activity(state.id, 0, state.activity_count)) == 4


def test_a_team_left_alone_until_its_log_expired_can_still_be_changed(
    store: DynamoTeamStore, dynamodb: DynamoDBClient
) -> None:
    """The page being filled expires too when nothing is added to it for as long as a page
    is kept: the next change starts it again, in the same place."""
    state = with_link(store, created(store))  # entries 0 and 1
    dynamodb.delete_item(
        TableName=TABLE, Key={"pk": {"S": f"TEAM#{state.id}"}, "sk": {"S": "ACTIVITY#0"}}
    )
    joined = joins(state, "ana")
    store.save_team(write(joined))
    left = changes.leave(joined.state, "user-ana", NOW + timedelta(minutes=1))
    store.save_team(write(left))
    everything = store.get_team_activity(state.id, 0, left.state.activity_count)
    assert everything == (joined.entry, left.entry)
    assert store.get_team_activity(state.id, 0, 2) == ()  # the ones that expired
    assert store.get_team_activity(state.id, 0, 3) == (joined.entry,)
    assert store.get_team_activity(state.id, 3, 4) == (left.entry,)


def canceled(*codes: str) -> ClientError:
    return ClientError(
        {
            "Error": {"Code": "TransactionCanceledException"},
            "CancellationReasons": [{"Code": c} for c in codes],
        },
        "TransactWriteItems",
    )


@pytest.mark.parametrize(
    ("error", "raised"),
    [
        (canceled("None", "TransactionConflict"), TeamConflictError),
        (canceled("ThrottlingError", "None"), TeamConflictError),
        (canceled("ValidationError", "None"), ClientError),
        (ClientError({"Error": {"Code": "AccessDenied"}}, "TransactWriteItems"), ClientError),
    ],
)
def test_contention_is_a_conflict_and_a_defect_is_not(
    store: DynamoTeamStore,
    monkeypatch: pytest.MonkeyPatch,
    error: ClientError,
    raised: type[Exception],
) -> None:
    def fail(**_: Any) -> None:
        raise error

    state = invited(team())
    monkeypatch.setattr(store._client, "transact_write_items", fail)
    with pytest.raises(raised):
        store.save_team(write(joins(state, "ana", "token-one")))


# The team's daily counters


def test_a_teams_people_share_one_counter_and_nobody_else_does(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    limits = QuotaLimits(per_user=5, global_=100)
    expires = int(datetime(2026, 3, 4, tzinfo=UTC).timestamp())
    consume: Callable[[str, TeamQuota | None], QuotaScope | None] = lambda user, quota: (  # noqa: E731
        repo.consume_quota(user, QuotaKind.POOL, "2026-03-02", limits, expires, team=quota)
    )
    ours, theirs = TeamQuota("a" * 32, 3), TeamQuota("b" * 32, 3)
    assert [consume(u, ours) for u in ("ana", "ben", "ana")] == [None] * 3
    assert consume("cleo", ours) is QuotaScope.TEAM
    assert consume("dan", theirs) is None
    assert consume("eve", None) is None
    counts = repo.quota_counts("cleo", QuotaKind.POOL, "2026-03-02", ours.team_id)
    # A refused call is counted nowhere.
    assert (counts.user, counts.team, counts.global_) == (0, 3, 5)
    assert repo.quota_counts("ana", QuotaKind.POOL, "2026-03-02").team == 0


def test_the_members_own_limit_is_named_before_the_teams(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    one = QuotaLimits(per_user=1, global_=1)
    quota = TeamQuota("a" * 32, 1)
    assert repo.consume_quota("ana", QuotaKind.MODEL, "d", one, 1, team=quota) is None
    assert repo.consume_quota("ana", QuotaKind.MODEL, "d", one, 1, team=quota) is QuotaScope.USER
    assert repo.consume_quota("ben", QuotaKind.MODEL, "d", one, 1, team=quota) is QuotaScope.TEAM
    assert repo.consume_quota("ben", QuotaKind.MODEL, "d", one, 1) is QuotaScope.GLOBAL
