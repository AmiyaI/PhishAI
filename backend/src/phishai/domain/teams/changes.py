"""Every change to a team: who may make it, what it does, and the entry it logs.

Pure functions from the stored team to the next one. The caller is always the account that
sent the request (`user_id`, from its verified token), and each function first finds that
account among the team's members and checks its role, so no path reaches a change without
the check. A person who is not in the team, may not do this, or names something that is
not in the team gets the same NotInTeamError.
"""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from phishai.domain.progression.days import local_date, utc
from phishai.domain.stored import revised
from phishai.domain.teams.errors import (
    InvitationNotValidError,
    NotAManagerError,
    NotInTeamError,
    OwnerMustStayError,
    TeamFullError,
    TooManyAssignmentsError,
    TooManyInvitationsError,
    TooManyRenamesError,
)
from phishai.domain.teams.model import (
    TeamActivityEntry,
    TeamActivityKind,
    TeamAssignment,
    TeamDisclosureVersion,
    TeamInvitation,
    TeamMember,
    TeamRepeat,
    TeamRole,
    TeamState,
)
from phishai.domain.teams.schedule import check_first_due, periods, running

# What bounds the team's record, with the seat limit (settings, TEAM_SEAT_LIMIT).
MAX_INVITATIONS = 20  # links that work at the same time
MAX_ASSIGNMENTS = 10  # running at the same time
# With the finished ones. The report goes back two years, which is 106 of them for a team
# that assigns every week. Past this the oldest finished one makes room for the new one.
MAX_STORED_ASSIGNMENTS = 120
# Each change of a name is an entry in the managers' log, and anyone may change theirs:
# without a limit one person could push everything else out of sight.
MAX_RENAMES_A_DAY = 3


@dataclass(frozen=True, slots=True)
class TeamChange:
    """The next state, and what is written with it: the log entry, and the person who came
    or went, if any."""

    state: TeamState
    entry: TeamActivityEntry
    joined: TeamMember | None = None
    gone: TeamMember | None = None


def secret_hash(token: str) -> str:
    """What is stored of a link's token. The token holds 256 random bits, so a plain hash
    cannot be reversed by guessing."""
    return hashlib.sha256(token.encode()).hexdigest()


def today_in(state: TeamState, now: datetime) -> date:
    return local_date(now, ZoneInfo(state.time_zone))


def _next(
    state: TeamState,
    entry: TeamActivityEntry,
    *,
    joined: TeamMember | None = None,
    gone: TeamMember | None = None,
    **updates: object,
) -> TeamChange:
    after = revised(
        state, version=state.version + 1, activity_count=state.activity_count + 1, **updates
    )
    return TeamChange(after, entry, joined, gone)


# Who is asking


def find_member(state: TeamState, user_id: str) -> TeamMember | None:
    return next((m for m in state.members if m.user_id == user_id), None)


def require_member(state: TeamState, user_id: str) -> TeamMember:
    found = find_member(state, user_id)
    if found is None:
        raise NotInTeamError
    return found


def require_manager(state: TeamState, user_id: str) -> TeamMember:
    """The caller, when they may see the report: a manager or the owner."""
    found = require_member(state, user_id)
    if found.role is TeamRole.MEMBER:
        raise NotInTeamError
    return found


def require_owner(state: TeamState, user_id: str) -> TeamMember:
    found = require_member(state, user_id)
    if found.role is not TeamRole.OWNER:
        raise NotInTeamError
    return found


def _target(state: TeamState, member_id: str) -> TeamMember:
    found = next((m for m in state.members if m.id == member_id), None)
    if found is None:
        raise NotInTeamError
    return found


def _with(state: TeamState, *changed: TeamMember) -> tuple[TeamMember, ...]:
    by_id = {m.id: m for m in changed}
    return tuple(by_id.get(m.id, m) for m in state.members)


# The team


def create(
    *,
    team_id: str,
    member_id: str,
    user_id: str,
    name: str,
    display_name: str,
    time_zone: str,
    disclosure: TeamDisclosureVersion,
    now: datetime,
) -> TeamChange:
    owner = TeamMember(
        id=member_id,
        user_id=user_id,
        name=display_name,
        role=TeamRole.OWNER,
        joined_at=now,
        disclosure_version=disclosure.value,
    )
    state = TeamState(
        id=team_id,
        version=1,
        name=name,
        time_zone=time_zone,
        created_at=now,
        members=(owner,),
        activity_count=1,
    )
    entry = TeamActivityEntry(kind=TeamActivityKind.TEAM_CREATED, at=now, actor=member_id)
    return TeamChange(state, entry, joined=owner)


def rename(state: TeamState, user_id: str, name: str, now: datetime) -> TeamChange | None:
    actor = require_owner(state, user_id)
    if name == state.name:
        return None
    entry = TeamActivityEntry(kind=TeamActivityKind.TEAM_RENAMED, at=now, actor=actor.id)
    return _next(state, entry, name=name)


# Links


def _live(invitation: TeamInvitation, now: datetime) -> bool:
    return utc(now) < invitation.expires_at and invitation.uses < invitation.max_uses


def listed_invitations(state: TeamState, now: datetime) -> tuple[TeamInvitation, ...]:
    """The links to show: those not expired, used up ones included."""
    return tuple(i for i in state.invitations if utc(now) < i.expires_at)


def valid_invitation(state: TeamState, token: str, now: datetime) -> TeamInvitation:
    """The link this token opens. Every hash is compared, each in constant time, so how
    long the answer takes says nothing about the stored ones."""
    offered = secret_hash(token)
    matching = [i for i in state.invitations if hmac.compare_digest(i.secret_hash, offered)]
    if not matching or not _live(matching[0], now):
        raise InvitationNotValidError
    return matching[0]


def invite(
    state: TeamState,
    user_id: str,
    *,
    invitation_id: str,
    secret_hash: str,
    label: str | None,
    expires_in_days: int,
    max_uses: int,
    now: datetime,
) -> TeamChange:
    actor = require_manager(state, user_id)
    kept = tuple(i for i in state.invitations if _live(i, now))
    if len(kept) >= MAX_INVITATIONS:
        raise TooManyInvitationsError
    invitation = TeamInvitation(
        id=invitation_id,
        secret_hash=secret_hash,
        label=label,
        created_at=now,
        expires_at=now + timedelta(days=expires_in_days),
        max_uses=max_uses,
    )
    entry = TeamActivityEntry(
        kind=TeamActivityKind.INVITATION_CREATED, at=now, actor=actor.id, max_uses=max_uses
    )
    return _next(state, entry, invitations=(*kept, invitation))


def revoke(state: TeamState, user_id: str, invitation_id: str, now: datetime) -> TeamChange:
    actor = require_manager(state, user_id)
    kept = tuple(i for i in state.invitations if i.id != invitation_id)
    if len(kept) == len(state.invitations):
        raise NotInTeamError
    entry = TeamActivityEntry(kind=TeamActivityKind.INVITATION_REVOKED, at=now, actor=actor.id)
    return _next(state, entry, invitations=kept)


# People


def join(
    state: TeamState,
    token: str,
    *,
    member_id: str,
    user_id: str,
    display_name: str,
    disclosure: TeamDisclosureVersion,
    seat_limit: int,
    now: datetime,
) -> TeamChange:
    """The team with one more member and one use of the link gone. The caller is not in the
    team (the service answers a repeat before this)."""
    invitation = valid_invitation(state, token, now)
    if len(state.members) >= seat_limit:
        raise TeamFullError
    new = TeamMember(
        id=member_id,
        user_id=user_id,
        name=display_name,
        role=TeamRole.MEMBER,
        joined_at=now,
        disclosure_version=disclosure.value,
    )
    used = revised(invitation, uses=invitation.uses + 1)
    invitations = tuple(used if i.id == used.id else i for i in state.invitations)
    entry = TeamActivityEntry(kind=TeamActivityKind.MEMBER_JOINED, at=now, actor=member_id)
    return _next(state, entry, joined=new, members=(*state.members, new), invitations=invitations)


def _without(state: TeamState, gone: TeamMember, entry: TeamActivityEntry) -> TeamChange:
    members = tuple(m for m in state.members if m.id != gone.id)
    return _next(state, entry, gone=gone, members=members)


def leave(state: TeamState, user_id: str, now: datetime) -> TeamChange:
    member = require_member(state, user_id)
    if member.role is TeamRole.OWNER:
        raise OwnerMustStayError
    entry = TeamActivityEntry(kind=TeamActivityKind.MEMBER_LEFT, at=now, actor=member.id)
    return _without(state, member, entry)


def remove(state: TeamState, user_id: str, member_id: str, now: datetime) -> TeamChange:
    """A manager removes members, the owner managers too; nobody the owner or themselves."""
    actor = require_manager(state, user_id)
    target = _target(state, member_id)
    below = target.role is TeamRole.MEMBER or (
        target.role is TeamRole.MANAGER and actor.role is TeamRole.OWNER
    )
    if not below:
        raise NotInTeamError
    entry = TeamActivityEntry(
        kind=TeamActivityKind.MEMBER_REMOVED, at=now, actor=actor.id, subject=target.id
    )
    return _without(state, target, entry)


def rename_member(state: TeamState, user_id: str, name: str, now: datetime) -> TeamChange | None:
    member = require_member(state, user_id)
    if name == member.name:
        return None
    today = today_in(state, now)
    renames = member.renames if member.renamed_on == today else 0
    if renames >= MAX_RENAMES_A_DAY:
        raise TooManyRenamesError
    entry = TeamActivityEntry(kind=TeamActivityKind.MEMBER_RENAMED, at=now, actor=member.id)
    renamed = revised(member, name=name, renamed_on=today, renames=renames + 1)
    return _next(state, entry, members=_with(state, renamed))


def set_role(
    state: TeamState, user_id: str, member_id: str, role: TeamRole, now: datetime
) -> TeamChange | None:
    actor = require_owner(state, user_id)
    if role is TeamRole.OWNER:
        raise ValueError("a team is handed over by a transfer")
    target = _target(state, member_id)
    if target.role is TeamRole.OWNER:
        raise NotInTeamError
    if target.role is role:
        return None
    entry = TeamActivityEntry(
        kind=TeamActivityKind.ROLE_CHANGED, at=now, actor=actor.id, subject=target.id, role=role
    )
    return _next(state, entry, members=_with(state, revised(target, role=role)))


def transfer(state: TeamState, user_id: str, member_id: str, now: datetime) -> TeamChange:
    owner = require_owner(state, user_id)
    target = _target(state, member_id)
    if target.id == owner.id:
        raise NotInTeamError
    if target.role is not TeamRole.MANAGER:
        raise NotAManagerError
    entry = TeamActivityEntry(
        kind=TeamActivityKind.OWNERSHIP_TRANSFERRED, at=now, actor=owner.id, subject=target.id
    )
    members = _with(
        state, revised(owner, role=TeamRole.MANAGER), revised(target, role=TeamRole.OWNER)
    )
    return _next(state, entry, members=members)


# Training


def _reported(assignments: tuple[TeamAssignment, ...], today: date) -> tuple[TeamAssignment, ...]:
    """The assignments still running or still in the report."""
    return tuple(a for a in assignments if running(a, today) or periods(a, today))


def _with_room(kept: tuple[TeamAssignment, ...], today: date) -> tuple[TeamAssignment, ...]:
    """The assignments without the finished ones that were due longest ago, as many as leave
    a place for one more. Refusing instead would lock a team out for most of a year, since
    nobody can take a finished one off the list. The running ones are fewer than the limit,
    so there is always one to give up."""
    excess = len(kept) + 1 - MAX_STORED_ASSIGNMENTS
    if excess <= 0:
        return kept
    finished = [a for a in kept if not running(a, today)]
    finished.sort(key=lambda a: periods(a, today)[-1].due_on)
    given_up = {a.id for a in finished[:excess]}
    return tuple(a for a in kept if a.id not in given_up)


def assign(
    state: TeamState,
    user_id: str,
    *,
    assignment_id: str,
    rounds: int,
    first_due: date,
    repeat: TeamRepeat,
    now: datetime,
) -> TeamChange:
    actor = require_manager(state, user_id)
    today = today_in(state, now)
    check_first_due(first_due, today)
    kept = _reported(state.assignments, today)
    if sum(running(a, today) for a in kept) >= MAX_ASSIGNMENTS:
        raise TooManyAssignmentsError
    assignment = TeamAssignment(
        id=assignment_id, rounds=rounds, first_due=first_due, repeat=repeat, created_on=today
    )
    entry = TeamActivityEntry(
        kind=TeamActivityKind.ASSIGNMENT_CREATED,
        at=now,
        actor=actor.id,
        rounds=rounds,
        due_on=first_due,
        repeat=repeat,
    )
    return _next(state, entry, assignments=(*_with_room(kept, today), assignment))


def end_assignment(
    state: TeamState, user_id: str, assignment_id: str, now: datetime
) -> TeamChange | None:
    actor = require_manager(state, user_id)
    found = next((a for a in state.assignments if a.id == assignment_id), None)
    if found is None:
        raise NotInTeamError
    if found.ended_on is not None:
        return None
    today = today_in(state, now)
    ended = revised(found, ended_on=today)
    kept = _reported(tuple(ended if a.id == ended.id else a for a in state.assignments), today)
    entry = TeamActivityEntry(
        kind=TeamActivityKind.ASSIGNMENT_ENDED,
        at=now,
        actor=actor.id,
        rounds=found.rounds,
        due_on=found.first_due,
        repeat=found.repeat,
    )
    return _next(state, entry, assignments=kept)
