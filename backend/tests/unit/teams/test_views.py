"""What each person is shown of a team (phishai.domain.teams.views)."""

from datetime import date, timedelta

from phishai.domain.teams import changes
from phishai.domain.teams.model import (
    MemberProgress,
    MonthTally,
    TeamActivityEntry,
    TeamActivityKind,
    TeamRepeat,
    TeamRole,
    TeamState,
)
from phishai.domain.teams.views import (
    TeamMemberRecordView,
    activity_view,
    invitations_view,
    membership_view,
    report_view,
)
from tests.unit.teams.factories import NOW, invited, joined, member, team

LATER = NOW + timedelta(days=40)  # 11 April


def _team() -> TeamState:
    state = joined(joined(team(), "zoe"), "adam", role=TeamRole.MANAGER)
    state = joined(state, "bella")
    return changes.assign(
        state,
        "user-owner",
        assignment_id="assignment-1",
        rounds=2,
        first_due=date(2026, 3, 31),
        repeat=TeamRepeat.MONTHLY,
        now=NOW,
    ).state


def _progress() -> dict[str, MemberProgress]:
    return {
        "member-zoe": MemberProgress(
            version=2,
            round_days=(date(2026, 3, 5), date(2026, 3, 6), date(2026, 4, 2)),
            months=(MonthTally(month="2026-03", answered=12, correct=3),),
        )
    }


def test_the_report_lists_everyone_the_owner_first_then_managers_then_members_by_name() -> None:
    report = report_view(_team(), _progress(), LATER)
    assert [m.name for m in report.members] == ["Rosa", "Adam", "Bella", "Zoe"]
    zoe = report.members[-1]
    assert zoe.rounds == 3
    assert zoe.last_active_on == date(2026, 4, 2)
    assert [(t.period_id, t.status) for t in zoe.training] == [
        ("assignment-1.1", "to_do"),
        ("assignment-1.0", "done"),
    ]
    assert zoe.training[1].completed_on == date(2026, 3, 6)
    assert [(p.id, p.expected, p.done) for p in report.training] == [
        ("assignment-1.1", 4, 0),
        ("assignment-1.0", 4, 1),
    ]


def test_the_report_holds_no_account_id_and_no_ones_numbers() -> None:
    text = report_view(_team(), _progress(), LATER).model_dump_json(exclude_none=True)
    assert "user-" not in text
    assert "correct" not in text
    assert "answered" not in text
    assert '"months":[{"month":"2026-03"}]' in text  # one person is too few for a figure
    assert set(TeamMemberRecordView.model_fields) == {
        "id",
        "name",
        "role",
        "joined_on",
        "rounds",
        "last_active_on",
        "training",
    }


def test_a_person_sees_their_own_part_and_who_the_managers_are() -> None:
    state = _team()
    view = membership_view(state, member(state, "zoe"), _progress()["member-zoe"], LATER)
    assert [m.name for m in view.managers] == ["Rosa", "Adam"]
    assert view.me.name == "Zoe"
    assert view.me.rounds == 3
    assert [(t.period_id, t.status, t.rounds_done) for t in view.training] == [
        ("assignment-1.1", "to_do", 1),
        ("assignment-1.0", "done", 2),
    ]
    text = view.model_dump_json()
    assert "Bella" not in text
    assert "user-" not in text


def test_training_due_before_someone_joined_is_not_on_their_own_list() -> None:
    state = joined(invited(_team(), now=LATER), "late", now=LATER)
    view = membership_view(state, member(state, "late"), MemberProgress(), LATER)
    assert [t.period_id for t in view.training] == ["assignment-1.1"]
    report = report_view(state, {}, LATER)
    late = next(m for m in report.members if m.name == "Late")
    assert [t.status for t in late.training] == ["to_do", "not_expected"]
    assert [p.expected for p in report.training] == [5, 4]


def test_dates_are_the_teams_own() -> None:
    # Half past eleven at night in UTC is the next day in Paris.
    late = NOW.replace(hour=23, minute=30)
    state = team(now=late)
    assert report_view(state, {}, late).today == date(2026, 3, 3)
    assert report_view(state, {}, late).members[0].joined_on == date(2026, 3, 3)


def test_the_links_shown_hold_no_secret_and_leave_out_expired_ones() -> None:
    state = invited(team())
    view = invitations_view(state, 25, NOW)
    assert (view.seats.used, view.seats.limit) == (1, 25)
    assert [i.id for i in view.invitations] == ["invitation-1"]
    assert changes.secret_hash("token-one") not in view.model_dump_json()
    assert invitations_view(state, 25, NOW + timedelta(days=7)).invitations == ()


def test_the_activity_log_names_people_as_they_are_now_and_nobody_who_left() -> None:
    state = _team()
    entries = (
        TeamActivityEntry(kind=TeamActivityKind.TEAM_CREATED, at=NOW, actor="member-owner"),
        TeamActivityEntry(
            kind=TeamActivityKind.MEMBER_REMOVED,
            at=NOW,
            actor="member-adam",
            subject="member-gone",
        ),
    )
    view = activity_view(state, entries, start=4, more=True)
    assert [(e.number, e.actor, e.subject) for e in view.entries] == [
        (6, "Adam", None),
        (5, "Rosa", None),
    ]
    assert view.next_before == "5"
    assert activity_view(state, entries, start=0, more=False).next_before is None
