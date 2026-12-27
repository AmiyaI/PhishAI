"""Which team an account is in, decided one way for everything that asks.

An account's pointer only says where to look. The team's own record decides: it must exist
and name this very membership. A deletion that was cut short leaves pointers behind, so
whatever trusted a pointer alone would go on adding to a team that is gone.
"""

from dataclasses import dataclass

from phishai.domain.teams.changes import find_member
from phishai.domain.teams.model import TeamMember, TeamState
from phishai.ports import TeamLookup, TeamPointer


@dataclass(frozen=True, slots=True)
class Membership:
    """The account's team as read, and them in it."""

    state: TeamState
    me: TeamMember


def find_membership(
    teams: TeamLookup, user_id: str
) -> tuple[Membership | None, TeamPointer | None]:
    """The account's team, or None, with its pointer as stored: one without a team is left
    over from a deletion."""
    pointer = teams.get_team_pointer(user_id)
    if pointer is None:
        return None, None
    state = teams.get_team(pointer.team_id)
    me = find_member(state, user_id) if state else None
    if state is None or me is None or me.id != pointer.member_id:
        return None, pointer
    return Membership(state, me), pointer
