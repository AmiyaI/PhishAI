"""What the team operations answer (api/openapi.yaml). Built field by field from the
stored record, so an account id or a person's answers cannot reach a response by being
added to a stored model."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import Field

from phishai.domain.models import DomainModel, Text
from phishai.domain.progression.days import Instant, local_date, utc
from phishai.domain.progression.items import Count
from phishai.domain.teams.accuracy import MIN_PEOPLE, figures
from phishai.domain.teams.changes import find_member, listed_invitations, today_in
from phishai.domain.teams.model import (
    MemberProgress,
    Positive,
    TeamActivityEntry,
    TeamActivityKind,
    TeamInvitation,
    TeamMember,
    TeamRepeat,
    TeamRole,
    TeamState,
)
from phishai.domain.teams.progress import reported_days
from phishai.domain.teams.schedule import (
    Period,
    TrainingStatus,
    outcome,
    periods,
    report_since,
    running,
)


class TeamManagerView(DomainModel):
    name: Text
    role: TeamRole


class TeamMeView(DomainModel):
    id: Text
    name: Text
    role: TeamRole
    joined_on: date
    rounds: Count
    last_active_on: date | None = None
    disclosure_version: Text


class MyTrainingView(DomainModel):
    period_id: Text
    rounds: Positive
    rounds_done: Count
    repeat: TeamRepeat
    starts_on: date
    due_on: date
    status: TrainingStatus
    completed_on: date | None = None


class TeamMembershipView(DomainModel):
    name: Text
    time_zone: Text
    created_on: date
    managers: tuple[TeamManagerView, ...]
    me: TeamMeView
    training: tuple[MyTrainingView, ...]


class MyTeamView(DomainModel):
    team: TeamMembershipView | None = None


class TeamTrainingRecordView(DomainModel):
    period_id: Text
    status: TrainingStatus
    completed_on: date | None = None


class TeamMemberRecordView(DomainModel):
    """Everything a manager can see about one person. A new field here needs a new
    disclosure version (the contract says why)."""

    id: Text
    name: Text
    role: TeamRole
    joined_on: date
    rounds: Count
    last_active_on: date | None = None
    training: tuple[TeamTrainingRecordView, ...]


class TeamTrainingPeriodView(DomainModel):
    id: Text
    assignment_id: Text
    rounds: Positive
    repeat: TeamRepeat
    starts_on: date
    due_on: date
    ended: bool
    expected: Count
    done: Count


class TeamAccuracyMonthView(DomainModel):
    month: Text
    percent: Annotated[int, Field(ge=0, le=100)] | None = None


class TeamAccuracyView(DomainModel):
    minimum_people: Positive
    months: tuple[TeamAccuracyMonthView, ...]


class TeamReportView(DomainModel):
    name: Text
    time_zone: Text
    generated_at: Instant
    today: date
    since: date
    members: tuple[TeamMemberRecordView, ...]
    training: tuple[TeamTrainingPeriodView, ...]
    accuracy: TeamAccuracyView


class TeamSeatsView(DomainModel):
    used: Positive
    limit: Positive


class TeamInvitationView(DomainModel):
    id: Text
    label: Text | None = None
    created_on: date
    expires_at: Instant
    max_uses: Positive
    uses: Count


class TeamInvitationsView(DomainModel):
    seats: TeamSeatsView
    invitations: tuple[TeamInvitationView, ...]


class TeamInvitationCreatedView(DomainModel):
    token: Text
    invitation: TeamInvitationView


class TeamInvitationPreviewView(DomainModel):
    name: Text
    owner: Text
    membership: Text  # none, this_team or other_team


class TeamActivityEntryView(DomainModel):
    number: Positive
    kind: TeamActivityKind
    at: Instant
    actor: Text | None = None
    subject: Text | None = None
    role: TeamRole | None = None
    rounds: Positive | None = None
    due_on: date | None = None
    repeat: TeamRepeat | None = None
    max_uses: Positive | None = None


class TeamActivityView(DomainModel):
    entries: tuple[TeamActivityEntryView, ...]
    next_before: Text | None = None


_RANK = {TeamRole.OWNER: 0, TeamRole.MANAGER: 1, TeamRole.MEMBER: 2}


def _in_order(members: Sequence[TeamMember]) -> list[TeamMember]:
    return sorted(members, key=lambda m: (_RANK[m.role], m.name.casefold(), m.id))


def _periods(state: TeamState, today: date) -> list[Period]:
    """Every period the report shows, the latest due first."""
    found = [p for a in state.assignments for p in periods(a, today)]
    return sorted(found, key=lambda p: (p.due_on, p.starts_on, p.id), reverse=True)


def _day(state: TeamState, instant: datetime) -> date:
    return local_date(instant, ZoneInfo(state.time_zone))


def membership_view(
    state: TeamState, me: TeamMember, progress: MemberProgress, now: datetime
) -> TeamMembershipView:
    today = today_in(state, now)
    joined_on = _day(state, me.joined_at)
    days = reported_days(progress, today)
    training = []
    for period in _periods(state, today):
        found = outcome(period, progress.round_days, joined_on, today)
        if found.status is TrainingStatus.NOT_EXPECTED:
            continue
        training.append(
            MyTrainingView(
                period_id=period.id,
                rounds=period.assignment.rounds,
                rounds_done=found.rounds_done,
                repeat=period.assignment.repeat,
                starts_on=period.starts_on,
                due_on=period.due_on,
                status=found.status,
                completed_on=found.completed_on,
            )
        )
    return TeamMembershipView(
        name=state.name,
        time_zone=state.time_zone,
        created_on=_day(state, state.created_at),
        managers=tuple(
            TeamManagerView(name=m.name, role=m.role)
            for m in _in_order(state.members)
            if m.role is not TeamRole.MEMBER
        ),
        me=TeamMeView(
            id=me.id,
            name=me.name,
            role=me.role,
            joined_on=joined_on,
            rounds=len(days),
            last_active_on=days[-1] if days else None,
            disclosure_version=me.disclosure_version,
        ),
        training=tuple(training),
    )


def report_view(
    state: TeamState, progress: Mapping[str, MemberProgress], now: datetime
) -> TeamReportView:
    """`progress` is the members' own, by member id; one without any has done nothing yet."""
    today = today_in(state, now)
    shown = _periods(state, today)
    members = []
    for member in _in_order(state.members):
        own = progress.get(member.id) or MemberProgress()
        joined_on, days = _day(state, member.joined_at), reported_days(own, today)
        found = [(p, outcome(p, own.round_days, joined_on, today)) for p in shown]
        members.append(
            TeamMemberRecordView(
                id=member.id,
                name=member.name,
                role=member.role,
                joined_on=joined_on,
                rounds=len(days),
                last_active_on=days[-1] if days else None,
                training=tuple(
                    TeamTrainingRecordView(
                        period_id=p.id, status=o.status, completed_on=o.completed_on
                    )
                    for p, o in found
                ),
            )
        )
    done = {TrainingStatus.DONE, TrainingStatus.DONE_LATE}
    statuses = [[m.training[n].status for m in members] for n in range(len(shown))]
    return TeamReportView(
        name=state.name,
        time_zone=state.time_zone,
        generated_at=now,
        today=today,
        since=max(report_since(today), _day(state, state.created_at)),
        members=tuple(members),
        training=tuple(
            TeamTrainingPeriodView(
                id=p.id,
                assignment_id=p.assignment.id,
                rounds=p.assignment.rounds,
                repeat=p.assignment.repeat,
                starts_on=p.starts_on,
                due_on=p.due_on,
                ended=not running(p.assignment, today),
                expected=sum(s is not TrainingStatus.NOT_EXPECTED for s in of_period),
                done=sum(s in done for s in of_period),
            )
            for p, of_period in zip(shown, statuses, strict=True)
        ),
        accuracy=TeamAccuracyView(
            minimum_people=MIN_PEOPLE,
            months=tuple(
                TeamAccuracyMonthView(month=f.month, percent=f.percent)
                for f in figures(state, progress, today)
            ),
        ),
    )


def invitation_view(state: TeamState, invitation: TeamInvitation) -> TeamInvitationView:
    return TeamInvitationView(
        id=invitation.id,
        label=invitation.label,
        created_on=_day(state, invitation.created_at),
        expires_at=invitation.expires_at,
        max_uses=invitation.max_uses,
        uses=invitation.uses,
    )


def invitations_view(state: TeamState, seat_limit: int, now: datetime) -> TeamInvitationsView:
    newest_first = reversed(listed_invitations(state, utc(now)))
    return TeamInvitationsView(
        seats=TeamSeatsView(used=len(state.members), limit=seat_limit),
        invitations=tuple(invitation_view(state, i) for i in newest_first),
    )


def preview_view(state: TeamState, user_id: str, *, elsewhere: bool) -> TeamInvitationPreviewView:
    owner = next(m for m in state.members if m.role is TeamRole.OWNER)
    here = find_member(state, user_id) is not None
    return TeamInvitationPreviewView(
        name=state.name,
        owner=owner.name,
        membership="this_team" if here else "other_team" if elsewhere else "none",
    )


def activity_view(
    state: TeamState, entries: Sequence[TeamActivityEntry], *, start: int, more: bool
) -> TeamActivityView:
    """Entries `start` onwards of the log (from 0, oldest first), shown newest first.
    `more`: whether older ones can still be read."""
    names = {m.id: m.name for m in state.members}
    shown = [
        TeamActivityEntryView(
            number=start + offset + 1,
            kind=e.kind,
            at=e.at,
            actor=names.get(e.actor),
            subject=names.get(e.subject) if e.subject else None,
            role=e.role,
            rounds=e.rounds,
            due_on=e.due_on,
            repeat=e.repeat,
            max_uses=e.max_uses,
        )
        for offset, e in enumerate(entries)
    ]
    return TeamActivityView(
        entries=tuple(reversed(shown)), next_before=str(start + 1) if more else None
    )
