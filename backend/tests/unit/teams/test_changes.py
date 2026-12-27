"""Every change to a team, and who may make it (phishai.domain.teams.changes)."""

from collections.abc import Callable
from datetime import date, datetime, timedelta

import pytest

from phishai.domain.teams import changes
from phishai.domain.teams.changes import TeamChange
from phishai.domain.teams.errors import (
    InvitationNotValidError,
    NotAManagerError,
    NotInTeamError,
    OwnerMustStayError,
    TeamFullError,
    TooManyAssignmentsError,
    TooManyInvitationsError,
)
from phishai.domain.teams.model import TeamActivityKind, TeamRepeat, TeamRole, TeamState
from phishai.domain.teams.schedule import running
from tests.unit.teams.factories import NOW, TEXT, invited, joined, member, team

LINK = "token-one"


def _join(state: TeamState, token: str = LINK, *, seats: int = 9, at: int = 1) -> TeamChange:
    return changes.join(
        state,
        token,
        member_id="member-new",
        user_id="user-new",
        display_name="New",
        disclosure=TEXT,
        seat_limit=seats,
        now=NOW + timedelta(days=at),
    )


def _invite(state: TeamState, user: str, number: int = 2) -> TeamChange:
    return changes.invite(
        state,
        user,
        invitation_id=f"invitation-{number}",
        secret_hash=changes.secret_hash(f"token-{number}"),
        label="Reception",
        expires_in_days=7,
        max_uses=3,
        now=NOW,
    )


def _assign(
    state: TeamState,
    user: str,
    *,
    number: int = 1,
    due: date = date(2026, 3, 31),
    repeat: TeamRepeat = TeamRepeat.ONCE,
) -> TeamChange:
    return changes.assign(
        state,
        user,
        assignment_id=f"assignment-{number}",
        rounds=2,
        first_due=due,
        repeat=repeat,
        now=NOW,
    )


def full_team() -> TeamState:
    state = joined(joined(team(), "manager", role=TeamRole.MANAGER), "member")
    return joined(state, "other", role=TeamRole.MANAGER)


def test_whoever_creates_a_team_owns_it() -> None:
    change = changes.create(
        team_id="1" * 32,
        member_id="member-1",
        user_id="user-1",
        name="Clinic",
        display_name="Ana",
        time_zone="UTC",
        disclosure=TEXT,
        now=NOW,
    )
    assert change.state.version == change.state.activity_count == 1
    assert [(m.user_id, m.role) for m in change.state.members] == [("user-1", TeamRole.OWNER)]
    assert change.joined == change.state.members[0]
    assert change.entry is not None
    assert change.entry.kind is TeamActivityKind.TEAM_CREATED


# Who may do what: the whole table. Anyone not listed gets the one refusal.

ACTIONS: dict[str, tuple[set[str], Callable[[TeamState, str], object]]] = {
    "invite": ({"owner", "manager"}, _invite),
    "revoke": ({"owner", "manager"}, lambda s, u: changes.revoke(s, u, "invitation-1", NOW)),
    "assign": ({"owner", "manager"}, _assign),
    "end": (
        {"owner", "manager"},
        lambda s, u: changes.end_assignment(_assign(s, "user-owner").state, u, "assignment-1", NOW),
    ),
    "read the report": ({"owner", "manager"}, changes.require_manager),
    "remove a member": (
        {"owner", "manager"},
        lambda s, u: changes.remove(s, u, "member-member", NOW),
    ),
    "remove a manager": ({"owner"}, lambda s, u: changes.remove(s, u, "member-other", NOW)),
    "rename": ({"owner"}, lambda s, u: changes.rename(s, u, "New name", NOW)),
    "promote": (
        {"owner"},
        lambda s, u: changes.set_role(s, u, "member-member", TeamRole.MANAGER, NOW),
    ),
    "demote": (
        {"owner"},
        lambda s, u: changes.set_role(s, u, "member-other", TeamRole.MEMBER, NOW),
    ),
    "transfer": ({"owner"}, lambda s, u: changes.transfer(s, u, "member-other", NOW)),
    "delete": ({"owner"}, changes.require_owner),
    "leave": ({"manager", "member"}, lambda s, u: changes.leave(s, u, NOW)),
    "change their name": (
        {"owner", "manager", "member"},
        lambda s, u: changes.rename_member(s, u, "Someone", NOW),
    ),
}


@pytest.mark.parametrize("who", ["owner", "manager", "member", "stranger"])
@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_who_may_do_what(action: str, who: str) -> None:
    allowed, act = ACTIONS[action]
    state = full_team()
    if who in allowed:
        assert act(state, f"user-{who}") is not None
        return
    refusal = OwnerMustStayError if (action, who) == ("leave", "owner") else NotInTeamError
    with pytest.raises(refusal):
        act(state, f"user-{who}")


def test_every_change_moves_the_version_and_the_activity_count_by_one() -> None:
    state = full_team()
    for name, (allowed, act) in ACTIONS.items():
        change = act(state, f"user-{sorted(allowed)[0]}")
        if isinstance(change, TeamChange):
            before = _assign(state, "user-owner").state if name == "end" else state
            assert change.state.version == before.version + 1, name
            assert change.state.activity_count == before.activity_count + 1, name
            assert change.entry is not None, name


# Links


def test_a_link_admits_its_number_of_people_and_no_more() -> None:
    state = invited(team(), uses=1)
    once = _join(state)
    assert once.joined is not None
    assert once.joined.role is TeamRole.MEMBER
    assert once.state.invitations[0].uses == 1
    with pytest.raises(InvitationNotValidError):
        changes.join(
            once.state,
            "token-one",
            member_id="member-late",
            user_id="user-late",
            display_name="Late",
            disclosure=TEXT,
            seat_limit=9,
            now=NOW,
        )


@pytest.mark.parametrize("token", ["token-two", "", "token-on", "token-onee"])
def test_a_wrong_token_opens_nothing(token: str) -> None:
    with pytest.raises(InvitationNotValidError):
        _join(invited(team()), token)


def test_a_link_stops_working_when_it_expires_and_when_it_is_withdrawn() -> None:
    state = invited(team())
    assert _join(state, at=6).joined is not None
    with pytest.raises(InvitationNotValidError):
        _join(state, at=7)
    withdrawn = changes.revoke(state, "user-owner", "invitation-1", NOW)
    with pytest.raises(InvitationNotValidError):
        _join(withdrawn.state)


def test_only_the_hash_of_a_token_is_kept() -> None:
    assert "token-one" not in invited(team()).model_dump_json()


def test_a_full_team_takes_nobody_and_uses_up_no_link() -> None:
    state = invited(team())
    with pytest.raises(TeamFullError):
        _join(state, seats=1)
    assert state.invitations[0].uses == 0
    assert _join(state, seats=2).joined is not None


def test_a_link_that_is_not_valid_says_so_even_when_the_team_is_full() -> None:
    with pytest.raises(InvitationNotValidError):
        _join(invited(team()), "wrong", seats=1)


def test_a_team_has_a_limited_number_of_live_links_and_dead_ones_do_not_count() -> None:
    state = team()
    for n in range(changes.MAX_INVITATIONS):
        state = _invite(state, "user-owner", n).state
    with pytest.raises(TooManyInvitationsError):
        _invite(state, "user-owner", 99)
    later = changes.invite(
        state,
        "user-owner",
        invitation_id="invitation-later",
        secret_hash=changes.secret_hash("later"),
        label=None,
        expires_in_days=1,
        max_uses=1,
        now=NOW + timedelta(days=8),
    )
    assert [i.id for i in later.state.invitations] == ["invitation-later"]


def test_withdrawing_a_link_twice_finds_nothing_the_second_time() -> None:
    state = changes.revoke(invited(team()), "user-owner", "invitation-1", NOW).state
    with pytest.raises(NotInTeamError):
        changes.revoke(state, "user-owner", "invitation-1", NOW)


# Leaving and removing


def test_leaving_and_being_removed_take_the_person_out_of_the_record() -> None:
    state = full_team()
    left = changes.leave(state, "user-member", NOW)
    assert "user-member" not in left.state.model_dump_json()
    assert left.gone == member(state, "member")
    removed = changes.remove(state, "user-manager", "member-member", NOW)
    assert "user-member" not in removed.state.model_dump_json()
    assert removed.entry is not None
    assert removed.entry.actor == "member-manager"
    assert removed.entry.subject == "member-member"


@pytest.mark.parametrize("target", ["member-owner", "member-manager", "member-nobody"])
def test_nobody_removes_the_owner_themselves_or_someone_who_is_not_there(target: str) -> None:
    with pytest.raises(NotInTeamError):
        changes.remove(full_team(), "user-manager", target, NOW)
    with pytest.raises(NotInTeamError):
        changes.remove(full_team(), "user-owner", "member-owner", NOW)


# Roles


def test_a_transfer_leaves_exactly_one_owner() -> None:
    change = changes.transfer(full_team(), "user-owner", "member-other", NOW)
    roles = {m.user_id: m.role for m in change.state.members}
    assert roles["user-other"] is TeamRole.OWNER
    assert roles["user-owner"] is TeamRole.MANAGER
    assert list(roles.values()).count(TeamRole.OWNER) == 1


def test_only_a_manager_can_be_handed_the_team() -> None:
    with pytest.raises(NotAManagerError):
        changes.transfer(full_team(), "user-owner", "member-member", NOW)
    for unknown in ("member-nobody", "member-owner"):
        with pytest.raises(NotInTeamError):
            changes.transfer(full_team(), "user-owner", unknown, NOW)


def test_the_owners_role_cannot_be_changed_directly() -> None:
    with pytest.raises(NotInTeamError):
        changes.set_role(full_team(), "user-owner", "member-owner", TeamRole.MEMBER, NOW)


def test_setting_what_is_already_so_changes_nothing() -> None:
    state = full_team()
    assert changes.set_role(state, "user-owner", "member-other", TeamRole.MANAGER, NOW) is None
    assert changes.rename(state, "user-owner", state.name, NOW) is None
    assert changes.rename_member(state, "user-member", "Member", NOW) is None
    ended = changes.end_assignment(
        _assign(state, "user-owner", repeat=TeamRepeat.MONTHLY, due=date(2026, 3, 2)).state,
        "user-owner",
        "assignment-1",
        NOW + timedelta(days=40),
    )
    assert ended is not None
    assert changes.end_assignment(ended.state, "user-owner", "assignment-1", NOW) is None


# Assignments


def test_an_assignment_starts_on_the_teams_own_day() -> None:
    # 23:30 UTC on 2 March is already 3 March in Paris.
    late = NOW.replace(hour=23, minute=30)
    change = changes.assign(
        team(),
        "user-owner",
        assignment_id="assignment-1",
        rounds=1,
        first_due=date(2026, 3, 3),
        repeat=TeamRepeat.ONCE,
        now=late,
    )
    assert change.state.assignments[0].created_on == date(2026, 3, 3)


def test_a_team_has_a_limited_number_of_running_assignments() -> None:
    state = team()
    for n in range(changes.MAX_ASSIGNMENTS):
        state = _assign(state, "user-owner", number=n).state
    with pytest.raises(TooManyAssignmentsError):
        _assign(state, "user-owner", number=99)
    ended = changes.end_assignment(state, "user-owner", "assignment-0", NOW)
    assert ended is not None
    # Ended before anything was due: there is nothing to report, so it is not kept.
    assert "assignment-0" not in {a.id for a in ended.state.assignments}
    assert _assign(ended.state, "user-owner", number=99).state


def _assign_for_weeks(count: int) -> tuple[TeamState, datetime]:
    """One training a week, each due six days later and over before the next is assigned."""
    state, now = team(), NOW
    for n in range(count):
        state = changes.assign(
            state,
            "user-owner",
            assignment_id=f"assignment-{n}",
            rounds=1,
            first_due=now.date() + timedelta(days=6),
            repeat=TeamRepeat.ONCE,
            now=now,
        ).state
        now += timedelta(days=7)
    return state, now


def test_a_team_that_assigns_every_week_keeps_two_years_and_is_never_locked_out() -> None:
    state, now = _assign_for_weeks(210)
    # Two years of weeks, the newest included; what is older has left the report.
    assert len(state.assignments) == 106
    assert state.assignments[-1].id == "assignment-209"
    assert not any(running(a, now.date()) for a in state.assignments)


def test_the_finished_assignment_due_longest_ago_makes_room_past_the_limit() -> None:
    state, now = team(), NOW
    ongoing = changes.assign(
        state,
        "user-owner",
        assignment_id="ongoing",
        rounds=1,
        first_due=date(2026, 3, 31),
        repeat=TeamRepeat.MONTHLY,
        now=now,
    )
    state = ongoing.state
    # The first is due last of all, so the order they were made in does not decide.
    for n in range(changes.MAX_STORED_ASSIGNMENTS):
        state = changes.assign(
            state,
            "user-owner",
            assignment_id=f"assignment-{n}",
            rounds=1,
            first_due=now.date() + timedelta(days=3 if n == 0 else 0),
            repeat=TeamRepeat.ONCE,
            now=now,
        ).state
        now += timedelta(days=1)
    kept = [a.id for a in state.assignments]
    assert len(kept) == changes.MAX_STORED_ASSIGNMENTS
    assert "assignment-1" not in kept
    # Still running, or due later than the one given up.
    assert {"ongoing", "assignment-0", "assignment-2"} <= set(kept)
