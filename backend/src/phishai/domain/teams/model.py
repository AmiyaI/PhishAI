"""What a team is, as stored (docs/architecture.md, Team mode).

One record, TeamState, is the truth about a team: who is in it, with which role, its
invitation links and its assignments. Every change replaces it under a version check, so
two changes never both succeed on one reading, and nobody is in a team its record does not
name, whatever any other item says. A person's own numbers are kept apart
(MemberProgress), so finishing a round never contends with the team's record.

A member is known by an id made for this membership alone: it is what the API returns, and
the account id behind it (`user_id`) never leaves the backend.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field

from phishai.domain.models import Text
from phishai.domain.progression.days import Instant
from phishai.domain.progression.items import Count
from phishai.domain.stored import StoredModel

Positive = Annotated[int, Field(ge=1)]


class TeamRole(StrEnum):
    OWNER = "owner"  # exactly one per team
    MANAGER = "manager"
    MEMBER = "member"


class TeamDisclosureVersion(StrEnum):
    """Which text about what managers see a person was shown before joining. The texts
    are the site's (frontend/src/features/team/disclosure.ts)."""

    V2026_12_27 = "2026-12-27"


class TeamRepeat(StrEnum):
    ONCE = "once"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class TeamActivityKind(StrEnum):
    TEAM_CREATED = "team_created"
    TEAM_RENAMED = "team_renamed"
    INVITATION_CREATED = "invitation_created"
    INVITATION_REVOKED = "invitation_revoked"
    MEMBER_JOINED = "member_joined"
    MEMBER_RENAMED = "member_renamed"
    MEMBER_LEFT = "member_left"
    MEMBER_REMOVED = "member_removed"
    ROLE_CHANGED = "role_changed"
    OWNERSHIP_TRANSFERRED = "ownership_transferred"
    ASSIGNMENT_CREATED = "assignment_created"
    ASSIGNMENT_ENDED = "assignment_ended"


class TeamMember(StoredModel):
    id: Text
    user_id: Text  # the account; never in a response, a log or the activity log
    name: Text  # as the person typed it
    role: TeamRole
    joined_at: Instant
    # Text, not the enum: a record of consent to a text a rolled back release does not
    # know must still read.
    disclosure_version: Text


class TeamInvitation(StoredModel):
    id: Text
    secret_hash: Text  # SHA-256 of the link's token; the token itself is stored nowhere
    label: Text | None = None
    created_at: Instant
    expires_at: Instant
    max_uses: Positive
    uses: Count = 0


class TeamAssignment(StoredModel):
    id: Text
    rounds: Positive
    first_due: date
    repeat: TeamRepeat
    created_on: date  # the first period starts here; every date is the team's own
    ended_on: date | None = None


class TeamAccuracyFigure(StoredModel):
    """A finished month's figure, kept when someone who practised in it leaves, so it
    never changes and no difference between two reports says anything about them."""

    month: Text  # yyyy-mm
    percent: Annotated[int, Field(ge=0, le=100)] | None = None  # None: too few people


class TeamState(StoredModel):
    id: Text
    version: Count
    name: Text
    time_zone: Text  # the creator's; fixed, so a due date never moves
    created_at: Instant
    members: tuple[TeamMember, ...]
    invitations: tuple[TeamInvitation, ...] = ()
    assignments: tuple[TeamAssignment, ...] = ()
    accuracy: tuple[TeamAccuracyFigure, ...] = ()
    activity_count: Count = 0


class TeamPointer(StoredModel):
    """Which team an account is in: an index only. It counts when the team's record names
    the member it points to; a team deleted halfway can leave one that does not."""

    team_id: Text
    member_id: Text
    joined_at: Instant
    time_zone: Text


class MonthTally(StoredModel):
    month: Text  # yyyy-mm
    answered: Count
    correct: Count


class MemberProgress(StoredModel):
    """What a member did for the team since joining: the day of every round that counts,
    oldest first, and per month how many first answers were right, which is only ever read
    as a sum over the team (phishai.domain.teams.accuracy)."""

    version: Count = 0
    round_days: tuple[date, ...] = ()
    months: tuple[MonthTally, ...] = ()


class TeamActivityEntry(StoredModel):
    """One change to the team. People by member id only: the name is looked up when the
    log is read, so someone who has left is not named by it."""

    kind: TeamActivityKind
    at: Instant
    actor: Text
    subject: Text | None = None
    role: TeamRole | None = None
    rounds: Positive | None = None
    due_on: date | None = None
    repeat: TeamRepeat | None = None
    max_uses: Positive | None = None
