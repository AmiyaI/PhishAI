"""Refusals of the team operations. Each has one fixed answer, given by the API layer."""

from phishai.domain.errors import PhishAIError


class TeamError(PhishAIError):
    """Base class: a team operation was refused and nothing was changed."""


class NotInTeamError(TeamError):
    """The caller has no team, may not do this, or named something that is not in it. One
    error for all three, so no answer says which, nor that another team's id exists."""


class InvitationNotValidError(TeamError):
    """The link expired, was withdrawn, was used up or never existed: one answer for all."""


class AlreadyInTeamError(TeamError):
    """The caller is in a team already; a person is in at most one."""


class TeamFullError(TeamError):
    """Every seat is taken. The link was not used up."""


class OwnerMustStayError(TeamError):
    """The owner tried to leave: the team would have no owner."""


class NotAManagerError(TeamError):
    """Ownership goes to a manager only."""


class TooManyRenamesError(TeamError):
    """The person changed their name as often as they may in a day."""


class TooManyInvitationsError(TeamError):
    pass


class TooManyAssignmentsError(TeamError):
    pass


class DueDateError(TeamError):
    """The first due date is in the past or more than a year ahead."""


class TeamNameMismatchError(TeamError):
    """A deletion that did not repeat the team's name."""
