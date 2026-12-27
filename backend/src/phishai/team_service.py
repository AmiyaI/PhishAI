"""Teams: the use cases behind the /v1/team operations (docs/architecture.md, Team mode).

Every operation starts from the caller's account, as the verified token names it, and
finds their team through the pointer that account has: no request names a team, so there is
no team id to guess or swap. The team's own record then decides whether they are in it and
with which role (phishai.domain.teams.changes). The pointer alone never does.

A change is made from one reading of the team and written only if the team is still as it
was read; otherwise everything is read and decided again. So two people taking the last
seat, or a manager acting while they lose the role, are settled by the order of the writes.

Nothing here is logged but a deletion's start and end, and what it left, as counts.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from random import Random

from phishai.backoff import full_jitter
from phishai.domain.errors import ServiceBusyError
from phishai.domain.teams import changes
from phishai.domain.teams.accuracy import freeze
from phishai.domain.teams.changes import TeamChange, today_in
from phishai.domain.teams.errors import (
    AlreadyInTeamError,
    InvitationNotValidError,
    NotInTeamError,
    TeamNameMismatchError,
)
from phishai.domain.teams.model import (
    MemberProgress,
    TeamDisclosureVersion,
    TeamRepeat,
    TeamRole,
    TeamState,
)
from phishai.domain.teams.schedule import REPORT_DAYS
from phishai.domain.teams.views import (
    MyTeamView,
    TeamActivityView,
    TeamInvitationCreatedView,
    TeamInvitationPreviewView,
    TeamInvitationsView,
    TeamReportView,
    activity_view,
    invitation_view,
    invitations_view,
    membership_view,
    preview_view,
    report_view,
)
from phishai.observability import logger
from phishai.ports import TeamConflictError, TeamPointer, TeamStore, TeamWrite
from phishai.team_membership import Membership, find_membership

# A firm that joins together (a link read out in a meeting) makes that many writes to one
# record at once, so a change is tried more often than a learner's own writes are.
MAX_WRITE_TRIES = 8
WRITE_CONFLICT_BACKOFF_SECONDS = 0.02  # times 2^retry, with full jitter
ACTIVITY_PAGE = 25
ACTIVITY_RETENTION = timedelta(days=REPORT_DAYS)
TEAM_ID_CHARS = 32
_SECRET_BYTES = 32
FALLBACK_ZONE = "UTC"  # a browser that cannot tell its zone (requests._known_zone)

# A deletion logs the first and then one of the others. The first alone is one that was cut
# short (infra/README.md, Team mode).
TEAM_ERASURE_STARTED = "team erasure started"
TEAM_ERASURE_FINISHED = "team erasure finished"
TEAM_ERASURE_INCOMPLETE = "team erasure incomplete"


@dataclass(frozen=True, slots=True)
class NewInvitation:
    label: str | None
    expires_in_days: int
    max_uses: int


@dataclass(frozen=True, slots=True)
class NewAssignment:
    rounds: int
    first_due: date
    repeat: TeamRepeat


def team_of(token: str) -> str:
    """The team a link's token names: its first characters. They only say which record to
    look in; the whole token's hash must be in it."""
    return token[:TEAM_ID_CHARS]


def new_secret() -> str:
    return secrets.token_urlsafe(_SECRET_BYTES)


class TeamService:
    def __init__(
        self,
        *,
        store: TeamStore,
        clock: Callable[[], datetime],
        rng: Random,
        new_id: Callable[[], str],
        new_secret: Callable[[], str],
        sleep: Callable[[float], None],
        seat_limit: int,
    ) -> None:
        if seat_limit < 1:
            raise ValueError("a team needs at least one seat")
        self._store = store
        self._clock = clock
        self._rng = rng
        self._new_id = new_id
        self._new_secret = new_secret
        self._sleep = sleep
        self._seat_limit = seat_limit

    # Reading

    def _require(self, user_id: str) -> Membership:
        mine, _ = find_membership(self._store, user_id)
        if mine is None:
            raise NotInTeamError
        return mine

    def _progress(self, state: TeamState) -> dict[str, MemberProgress]:
        """Everyone's part, one read each: the seat limit bounds how many."""
        found = {m.id: self._store.get_member_progress(state.id, m.id) for m in state.members}
        return {member_id: p for member_id, p in found.items() if p is not None}

    def _my_view(self, mine: Membership) -> MyTeamView:
        progress = self._store.get_member_progress(mine.state.id, mine.me.id)
        return MyTeamView(
            team=membership_view(mine.state, mine.me, progress or MemberProgress(), self._clock())
        )

    def mine(self, user_id: str) -> MyTeamView:
        mine, left_over = find_membership(self._store, user_id)
        if mine is not None:
            return self._my_view(mine)
        if left_over is not None:
            # A deletion was cut short before it came to this person. What it left about
            # them goes now, not when it would expire.
            self._erased(self._store.erase_membership(user_id, left_over, self._clock()))
        return MyTeamView()

    def _erased(self, left: int) -> None:
        if left:
            logger.error(TEAM_ERASURE_INCOMPLETE, extra={"team_items_left": left})

    def report(self, user_id: str) -> TeamReportView:
        """The team as it is and everyone's part, of one moment. Someone who goes while the
        parts are read has theirs erased, and a report of what is left would hold the team's
        accuracy without them: set against the report before, it is their own. So the team
        is read again after the parts, and if anyone has gone, everything is."""

        def attempt() -> TeamReportView:
            state = self._require(user_id).state
            changes.require_manager(state, user_id)
            progress = self._progress(state)
            after = self._store.get_team(state.id)
            if after is None or not {m.id for m in state.members} <= {m.id for m in after.members}:
                raise TeamConflictError
            return report_view(state, progress, self._clock())

        return self._retry(attempt)

    def invitations(self, user_id: str) -> TeamInvitationsView:
        state = self._require(user_id).state
        changes.require_manager(state, user_id)
        return invitations_view(state, self._seat_limit, self._clock())

    def activity(self, user_id: str, before: int | None) -> TeamActivityView:
        """The entries numbered below `before`, or the newest ones."""
        state = self._require(user_id).state
        changes.require_manager(state, user_id)
        count = state.activity_count
        stop = count if before is None else max(0, min(before - 1, count))
        start = max(0, stop - ACTIVITY_PAGE)
        entries = self._store.get_team_activity(state.id, start, stop)
        # The oldest entries expire first, so what is missing is before what was found.
        return activity_view(
            state,
            entries,
            start=stop - len(entries),
            more=start > 0 and len(entries) == stop - start,
        )

    def preview(self, user_id: str, token: str) -> TeamInvitationPreviewView:
        state = self._store.get_team(team_of(token))
        if state is None:
            raise InvitationNotValidError
        changes.valid_invitation(state, token, self._clock())
        mine, _ = find_membership(self._store, user_id)
        return preview_view(state, user_id, elsewhere=mine is not None)

    # Changing

    def _retry[R](self, attempt: Callable[[], R]) -> R:
        for retry in range(MAX_WRITE_TRIES):
            if retry:
                self._sleep(full_jitter(retry, WRITE_CONFLICT_BACKOFF_SECONDS, self._rng))
            try:
                return attempt()
            except TeamConflictError:
                continue
        raise ServiceBusyError

    def _save(self, change: TeamChange, replaces: TeamPointer | None = None) -> TeamState:
        self._store.save_team(
            TeamWrite(
                state=change.state,
                expected_version=change.state.version - 1,
                entry=change.entry,
                entry_expires_at=change.entry.at + ACTIVITY_RETENTION,
                joined=change.joined,
                replaces=replaces,
                gone=change.gone,
            )
        )
        return change.state

    def _change(
        self, user_id: str, decide: Callable[[TeamState, datetime], TeamChange | None]
    ) -> TeamState:
        """The caller's team after `decide`, which checks their role on every try. One that
        returns None found nothing to change."""

        def attempt() -> TeamState:
            state = self._require(user_id).state
            change = decide(state, self._clock())
            return state if change is None else self._save(change)

        return self._retry(attempt)

    def _mine_after(
        self, user_id: str, decide: Callable[[TeamState, datetime], TeamChange | None]
    ) -> MyTeamView:
        state = self._change(user_id, decide)
        return self._my_view(Membership(state, changes.require_member(state, user_id)))

    def _departed(self, change: TeamChange, before: TeamState) -> TeamChange:
        """A departure, with the finished months' figures kept as they are before the
        person's numbers are erased (phishai.domain.teams.accuracy)."""
        today = today_in(before, self._clock())
        accuracy = freeze(before, self._progress(before), today)
        state = change.state.model_copy(update={"accuracy": accuracy})
        return TeamChange(state, change.entry, gone=change.gone)

    def create(
        self,
        user_id: str,
        *,
        name: str,
        display_name: str,
        time_zone: str | None,
        disclosure: TeamDisclosureVersion,
    ) -> MyTeamView:
        def attempt() -> MyTeamView:
            mine, stale = find_membership(self._store, user_id)
            if mine is not None:
                raise AlreadyInTeamError
            change = changes.create(
                team_id=self._new_id().replace("-", ""),
                member_id=self._new_id(),
                user_id=user_id,
                name=name,
                display_name=display_name,
                time_zone=time_zone or FALLBACK_ZONE,
                disclosure=disclosure,
                now=self._clock(),
            )
            state = self._save(change, stale)
            return self._my_view(Membership(state, state.members[0]))

        return self._retry(attempt)

    def join(
        self, user_id: str, token: str, display_name: str, disclosure: TeamDisclosureVersion
    ) -> MyTeamView:
        def attempt() -> MyTeamView:
            mine, stale = find_membership(self._store, user_id)
            if mine is not None and mine.state.id == team_of(token):
                return self._my_view(mine)  # a repeat, whatever became of the link
            state = self._store.get_team(team_of(token))
            if state is None:
                raise InvitationNotValidError
            now = self._clock()
            # The link first: whether the caller has a team is not a reason to say that a
            # link that does not work would have.
            changes.valid_invitation(state, token, now)
            if mine is not None:
                raise AlreadyInTeamError
            change = changes.join(
                state,
                token,
                member_id=self._new_id(),
                user_id=user_id,
                display_name=display_name,
                disclosure=disclosure,
                seat_limit=self._seat_limit,
                now=now,
            )
            joined = self._save(change, stale)
            return self._my_view(Membership(joined, joined.members[-1]))

        return self._retry(attempt)

    def leave(self, user_id: str) -> MyTeamView:
        self._change(
            user_id, lambda state, now: self._departed(changes.leave(state, user_id, now), state)
        )
        return MyTeamView()

    def _report_after(
        self, user_id: str, decide: Callable[[TeamState, datetime], TeamChange | None]
    ) -> TeamReportView:
        self._change(user_id, decide)
        return self.report(user_id)

    def remove(self, user_id: str, member_id: str) -> TeamReportView:
        return self._report_after(
            user_id,
            lambda state, now: self._departed(
                changes.remove(state, user_id, member_id, now), state
            ),
        )

    def rename_me(self, user_id: str, name: str) -> MyTeamView:
        return self._mine_after(
            user_id, lambda state, now: changes.rename_member(state, user_id, name, now)
        )

    def rename(self, user_id: str, name: str) -> MyTeamView:
        return self._mine_after(
            user_id, lambda state, now: changes.rename(state, user_id, name, now)
        )

    def transfer(self, user_id: str, member_id: str) -> MyTeamView:
        return self._mine_after(
            user_id, lambda state, now: changes.transfer(state, user_id, member_id, now)
        )

    def set_role(self, user_id: str, member_id: str, role: TeamRole) -> TeamReportView:
        return self._report_after(
            user_id, lambda state, now: changes.set_role(state, user_id, member_id, role, now)
        )

    def invite(self, user_id: str, wanted: NewInvitation) -> TeamInvitationCreatedView:
        secret, invitation_id = self._new_secret(), self._new_id()

        def decide(state: TeamState, now: datetime) -> TeamChange:
            return changes.invite(
                state,
                user_id,
                invitation_id=invitation_id,
                secret_hash=changes.secret_hash(state.id + secret),
                label=wanted.label,
                expires_in_days=wanted.expires_in_days,
                max_uses=wanted.max_uses,
                now=now,
            )

        state = self._change(user_id, decide)
        # The only time the token exists outside the link: the store holds its hash.
        return TeamInvitationCreatedView(
            token=state.id + secret, invitation=invitation_view(state, state.invitations[-1])
        )

    def revoke(self, user_id: str, invitation_id: str) -> TeamInvitationsView:
        state = self._change(
            user_id, lambda state, now: changes.revoke(state, user_id, invitation_id, now)
        )
        return invitations_view(state, self._seat_limit, self._clock())

    def assign(self, user_id: str, wanted: NewAssignment) -> TeamReportView:
        assignment_id = self._new_id()
        return self._report_after(
            user_id,
            lambda state, now: changes.assign(
                state,
                user_id,
                assignment_id=assignment_id,
                rounds=wanted.rounds,
                first_due=wanted.first_due,
                repeat=wanted.repeat,
                now=now,
            ),
        )

    def end_assignment(self, user_id: str, assignment_id: str) -> TeamReportView:
        return self._report_after(
            user_id, lambda state, now: changes.end_assignment(state, user_id, assignment_id, now)
        )

    def delete(self, user_id: str, name: str) -> MyTeamView:
        """Delete the team: first its record, so nobody is in it, then what else is left."""

        def attempt() -> TeamState:
            state = self._require(user_id).state
            changes.require_owner(state, user_id)
            if name != state.name:
                raise TeamNameMismatchError
            self._store.close_team(state, self._clock())
            return state

        state = self._retry(attempt)
        logger.info(TEAM_ERASURE_STARTED, extra={"team_people": len(state.members)})
        left = self._store.erase_team(state, self._clock())
        self._erased(left)
        if not left:
            logger.info(TEAM_ERASURE_FINISHED)
        return MyTeamView()
