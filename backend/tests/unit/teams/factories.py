"""Teams for the tests: one owner, and people who join through a link."""

from datetime import UTC, datetime, timedelta

from phishai.domain.teams import changes
from phishai.domain.teams.model import TeamDisclosureVersion, TeamMember, TeamRole, TeamState

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
TEXT = TeamDisclosureVersion.V2026_12_27
ZONE = "Europe/Paris"


def team(*, now: datetime = NOW, zone: str = ZONE) -> TeamState:
    return changes.create(
        team_id="0" * 32,
        member_id="member-owner",
        user_id="user-owner",
        name="Harbour Dental",
        display_name="Rosa",
        time_zone=zone,
        disclosure=TEXT,
        now=now,
    ).state


def invited(state: TeamState, *, now: datetime = NOW, uses: int = 50) -> TeamState:
    return changes.invite(
        state,
        "user-owner",
        invitation_id="invitation-1",
        secret_hash=changes.secret_hash("token-one"),
        label=None,
        expires_in_days=7,
        max_uses=uses,
        now=now,
    ).state


def joined(
    state: TeamState, who: str, *, role: TeamRole = TeamRole.MEMBER, now: datetime = NOW
) -> TeamState:
    """`state` with `user-<who>` in it."""
    if not state.invitations:
        state = invited(state, now=now)
    state = changes.join(
        state,
        "token-one",
        member_id=f"member-{who}",
        user_id=f"user-{who}",
        display_name=who.title(),
        disclosure=TEXT,
        seat_limit=100,
        now=now + timedelta(minutes=1),
    ).state
    if role is TeamRole.MANAGER:
        change = changes.set_role(state, "user-owner", f"member-{who}", role, now)
        assert change is not None
        state = change.state
    return state


def member(state: TeamState, who: str) -> TeamMember:
    return next(m for m in state.members if m.user_id == f"user-{who}")
