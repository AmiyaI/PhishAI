"""Teams through the real app on moto (docs/architecture.md, Team mode): what each role can
do, what nobody can find out, races, and what a round adds.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.ports import TeamConflictError
from phishai.team_service import MAX_WRITE_TRIES, TeamService
from tests.api.harness import (
    NOW,
    TEAM_SEATS,
    USER,
    Api,
    ApiResponse,
    build_api,
)
from tests.api.test_progression_routes import SCENARIOS, _scenario
from tests.api.test_routes import LEGITIMATE_ANALYSIS
from tests.bedrock_stubs import text_response
from tests.conftest import TABLE
from tests.pool_templates import demo_template

DISCLOSURE = "2026-12-27"
OWNER = USER
MANAGER = "6f1c2d3e-4b5a-4c7d-8e9f-0000000000b1"
MEMBER = "6f1c2d3e-4b5a-4c7d-8e9f-0000000000b2"
STRANGER = "6f1c2d3e-4b5a-4c7d-8e9f-0000000000b3"
RIVAL = "6f1c2d3e-4b5a-4c7d-8e9f-0000000000b4"
SIXTH = "6f1c2d3e-4b5a-4c7d-8e9f-0000000000b5"
ZONE = "Europe/Paris"
UNKNOWN = "99999999-0000-4000-8000-000000000000"


@pytest.fixture
def api(dynamodb: Any) -> Api:
    return build_api(dynamodb, team_mode=True)


def create(api: Api, user: str = OWNER, name: str = "Harbour Dental") -> ApiResponse:
    return api.call(
        "createTeam",
        user=user,
        json_body={
            "name": name,
            "displayName": "Rosa",
            "timeZone": ZONE,
            "disclosureVersion": DISCLOSURE,
        },
    )


def link(api: Api, user: str = OWNER, uses: int = 50, days: int = 7) -> str:
    made = api.call(
        "createTeamInvitation", user=user, json_body={"expiresInDays": days, "maxUses": uses}
    )
    assert made.status == 201, made.body
    token: str = made.body["token"]
    return token


def join(api: Api, token: str, user: str, name: str = "Sam") -> ApiResponse:
    return api.call(
        "joinTeam",
        user=user,
        json_body={"token": token, "displayName": name, "disclosureVersion": DISCLOSURE},
    )


def report(api: Api, user: str = OWNER) -> Any:
    found = api.call("getTeamReport", user=user)
    assert found.status == 200, found.body
    return found.body


def member_id(api: Api, name: str) -> str:
    found: str = next(m["id"] for m in report(api)["members"] if m["name"] == name)
    return found


@pytest.fixture
def firm(api: Api) -> Api:
    """An owner (Rosa), a manager (Max) and a member (Mia)."""
    create(api)
    token = link(api)
    assert join(api, token, MANAGER, "Max").status == 200
    assert join(api, token, MEMBER, "Mia").status == 200
    promoted = api.call(
        "setTeamMemberRole", json_body={"role": "manager"}, memberId=member_id(api, "Max")
    )
    assert promoted.status == 200
    return api


# Creating, inviting, joining


def test_a_person_without_a_team_has_none(api: Api) -> None:
    assert api.call("getTeam").body == {}


def test_creating_a_team_makes_the_caller_its_owner(api: Api) -> None:
    made = create(api)
    assert made.status == 201
    assert made.body["team"]["me"]["role"] == "owner"
    assert made.body["team"]["createdOn"] == "2026-11-23"  # 22:00 UTC is 23:00 in Paris
    assert api.call("getTeam").body == made.body
    again = create(api, name="Another")
    assert (again.status, again.body["code"]) == (409, "already_in_team")


def test_a_zone_the_browser_does_not_know_leaves_the_team_in_utc(api: Api) -> None:
    made = api.call(
        "createTeam",
        json_body={
            "name": "Clinic",
            "displayName": "Rosa",
            "timeZone": "Etc/Unknown",
            "disclosureVersion": DISCLOSURE,
        },
    )
    assert made.body["team"]["timeZone"] == "UTC"


def test_a_link_shows_the_team_before_joining_and_changes_nothing(api: Api) -> None:
    create(api)
    token = link(api)
    seen = api.call("previewTeamInvitation", user=MEMBER, json_body={"token": token})
    assert seen.body == {"name": "Harbour Dental", "owner": "Rosa", "membership": "none"}
    assert api.call("getTeam", user=MEMBER).body == {}
    assert len(report(api)["members"]) == 1
    mine = api.call("previewTeamInvitation", json_body={"token": token})
    assert mine.body["membership"] == "this_team"


def test_joining_puts_the_person_in_the_report(api: Api) -> None:
    create(api)
    joined = join(api, link(api), MEMBER, "  Mia   Long ")
    assert joined.status == 200
    assert joined.body["team"]["me"]["name"] == "Mia Long"
    assert joined.body["team"]["me"]["role"] == "member"
    assert [m["name"] for m in report(api)["members"]] == ["Rosa", "Mia Long"]


def test_joining_twice_is_one_seat_and_one_use(api: Api) -> None:
    create(api)
    token = link(api, uses=1)
    first = join(api, token, MEMBER)
    # A retry after a lost answer, when the link is used up.
    assert join(api, token, MEMBER, "Other name").body == first.body
    listed = api.call("listTeamInvitations").body
    assert listed["seats"] == {"used": 2, "limit": TEAM_SEATS}
    assert listed["invitations"][0]["uses"] == 1


def test_a_person_in_another_team_cannot_join(firm: Api) -> None:
    create(firm, RIVAL, "Rival")
    token = link(firm)
    seen = firm.call("previewTeamInvitation", user=RIVAL, json_body={"token": token})
    assert seen.body["membership"] == "other_team"
    refused = join(firm, token, RIVAL)
    assert (refused.status, refused.body["code"]) == (409, "already_in_team")


def test_every_link_that_does_not_work_gets_one_answer(api: Api) -> None:
    """Expired, withdrawn, used up, of a deleted team, altered or made up: the same body, so
    none says that a team or a link exists, or did."""
    create(api)
    create(api, RIVAL, "Gone")
    of_deleted = link(api, RIVAL)
    assert api.call("deleteTeam", user=RIVAL, json_body={"name": "Gone"}).status == 200
    expired = link(api, days=1)
    withdrawn = link(api)
    newest = api.call("listTeamInvitations").body["invitations"][0]
    assert api.call("revokeTeamInvitation", invitationId=newest["id"]).status == 200
    used = link(api, uses=1)
    assert join(api, used, MEMBER).status == 200
    live = link(api, days=7)
    api.clock[0] += timedelta(days=1)
    altered = live[:-1] + ("a" if live[-1] != "a" else "b")
    bad = [of_deleted, expired, withdrawn, used, altered, "f" * 75, live[:32] + "x" * 43]
    answers = {
        json.dumps(r.body, sort_keys=True)
        for token in bad
        for r in (
            api.call("previewTeamInvitation", user=STRANGER, json_body={"token": token}),
            join(api, token, STRANGER),
            join(api, token, RIVAL),
        )
    }
    assert len(answers) == 1
    assert json.loads(answers.pop())["code"] == "invitation_not_valid"
    # Someone with a team of their own learns no more.
    create(api, RIVAL, "New")
    assert join(api, "f" * 75, RIVAL).body["code"] == "invitation_not_valid"
    assert join(api, live, STRANGER).status == 200


def test_the_seats_run_out_and_the_link_is_not_used_up(api: Api) -> None:
    create(api)
    token = link(api)
    for n in range(TEAM_SEATS - 1):
        assert join(api, token, f"user-{n}", f"Person {n}").status == 200
    full = join(api, token, STRANGER)
    assert (full.status, full.body["code"]) == (409, "team_full")
    assert api.call("listTeamInvitations").body["invitations"][0]["uses"] == TEAM_SEATS - 1
    assert api.call("leaveTeam", user="user-0").status == 200
    assert join(api, token, STRANGER).status == 200


def test_no_answer_but_the_first_holds_a_links_token(api: Api, dynamodb: Any) -> None:
    create(api)
    token = link(api)
    seen = [api.call("listTeamInvitations"), api.call("getTeamActivity"), api.call("getTeam")]
    assert token not in json.dumps([r.body for r in seen])
    assert token[32:] not in json.dumps(dynamodb.scan(TableName=TABLE)["Items"])


# Who may do what. Every team operation, called by everyone who may not.

PATHS: dict[str, dict[str, Any]] = {
    "revokeTeamInvitation": {"invitationId": UNKNOWN},
    "endTeamAssignment": {"assignmentId": UNKNOWN},
    "removeTeamMember": {"memberId": UNKNOWN},
    "setTeamMemberRole": {"memberId": UNKNOWN},
}
BODIES: dict[str, dict[str, object]] = {
    "renameTeam": {"name": "Mine now"},
    "deleteTeam": {"name": "Harbour Dental"},
    "setTeamDisplayName": {"displayName": "New name"},
    "createTeamInvitation": {"expiresInDays": 7, "maxUses": 1},
    "createTeamAssignment": {"rounds": 1, "dueOn": "2026-11-30", "repeat": "once"},
    "setTeamMemberRole": {"role": "manager"},
    "transferTeam": {"memberId": UNKNOWN},
}
MANAGERS_ONLY = [
    "getTeamReport",
    "listTeamInvitations",
    "createTeamInvitation",
    "revokeTeamInvitation",
    "createTeamAssignment",
    "endTeamAssignment",
    "removeTeamMember",
    "getTeamActivity",
]
OWNER_ONLY = ["renameTeam", "deleteTeam", "setTeamMemberRole", "transferTeam"]
ANY_MEMBER = ["leaveTeam", "setTeamDisplayName"]


def attempt(api: Api, operation: str, user: str, **ids: Any) -> ApiResponse:
    body = BODIES.get(operation)
    if "memberId" in ids and operation == "transferTeam":
        body = {"memberId": ids.pop("memberId")}
    return api.call(operation, user=user, json_body=body, **{**PATHS.get(operation, {}), **ids})


REFUSED = [
    *((op, STRANGER) for op in (*MANAGERS_ONLY, *OWNER_ONLY, *ANY_MEMBER)),
    *((op, MEMBER) for op in (*MANAGERS_ONLY, *OWNER_ONLY)),
    *((op, MANAGER) for op in OWNER_ONLY),
]


@pytest.mark.parametrize(("operation", "user"), REFUSED)
def test_whoever_may_not_do_something_learns_nothing_and_changes_nothing(
    firm: Api, dynamodb: Any, operation: str, user: str
) -> None:
    """The real ids of the team, and an unknown one: the same 404 for each, whether the
    caller has no team, too low a role, or names something that does not exist."""
    created = firm.call(
        "createTeamAssignment", json_body={"rounds": 1, "dueOn": "2026-11-30", "repeat": "once"}
    )
    real = {
        "revokeTeamInvitation": {
            "invitationId": firm.call("listTeamInvitations").body["invitations"][0]["id"]
        },
        "endTeamAssignment": {"assignmentId": created.body["training"][0]["assignmentId"]},
        "removeTeamMember": {"memberId": member_id(firm, "Mia")},
        "setTeamMemberRole": {"memberId": member_id(firm, "Mia")},
        "transferTeam": {"memberId": member_id(firm, "Max")},
    }
    before = dynamodb.scan(TableName=TABLE)["Items"]
    known = attempt(firm, operation, user, **real.get(operation, {}))
    unknown = attempt(firm, operation, user)
    assert known.status == 404
    assert known.body == unknown.body
    assert known.body["code"] == "not_found"
    assert dynamodb.scan(TableName=TABLE)["Items"] == before


@pytest.mark.parametrize("operation", sorted(PATHS))
def test_another_teams_ids_are_as_unknown_as_made_up_ones(
    firm: Api, dynamodb: Any, operation: str
) -> None:
    create(firm, RIVAL, "Rival")
    created = firm.call(
        "createTeamAssignment", json_body={"rounds": 1, "dueOn": "2026-11-30", "repeat": "once"}
    )
    theirs = {
        "invitationId": firm.call("listTeamInvitations").body["invitations"][0]["id"],
        "assignmentId": created.body["training"][0]["assignmentId"],
        "memberId": member_id(firm, "Mia"),
    }
    (name,) = PATHS[operation]
    before = dynamodb.scan(TableName=TABLE)["Items"]
    crossed = attempt(firm, operation, RIVAL, **{name: theirs[name]})
    assert (crossed.status, crossed.body) == (404, attempt(firm, operation, RIVAL).body)
    assert dynamodb.scan(TableName=TABLE)["Items"] == before


@pytest.mark.parametrize("operation", [*MANAGERS_ONLY, *OWNER_ONLY, *ANY_MEMBER, "getTeam"])
def test_every_operation_needs_an_account(firm: Api, operation: str) -> None:
    refused = firm.call(
        operation, user=None, json_body=BODIES.get(operation), **PATHS.get(operation, {})
    )
    assert refused.status == 401


@pytest.mark.parametrize("operation", ["createTeam", "previewTeamInvitation", "joinTeam"])
def test_so_do_creating_and_joining(api: Api, operation: str) -> None:
    assert api.call(operation, user=None, json_body={}).status == 401


@pytest.mark.parametrize(
    ("operation", "body"),
    [
        ("createTeam", {"name": "A"}),
        ("previewTeamInvitation", {"token": "short"}),
        (
            "joinTeam",
            {"token": "f" * 75, "displayName": "a\u202eb", "disclosureVersion": DISCLOSURE},
        ),
        ("joinTeam", {"token": "f" * 75, "displayName": "Ana", "disclosureVersion": "2020-01-01"}),
        ("setTeamDisplayName", {"displayName": "   "}),
        ("renameTeam", {"name": "line\nbreak"}),
        ("deleteTeam", {"name": "Not its name"}),
        ("createTeamInvitation", {"expiresInDays": 31, "maxUses": 1}),
        ("createTeamInvitation", {"expiresInDays": 1, "maxUses": 0}),
        ("createTeamAssignment", {"rounds": 0, "dueOn": "2026-11-30", "repeat": "once"}),
        ("createTeamAssignment", {"rounds": 1, "dueOn": "2026-11-22", "repeat": "once"}),
        ("createTeamAssignment", {"rounds": 1, "dueOn": "2028-11-30", "repeat": "once"}),
        ("createTeamAssignment", {"rounds": 1, "dueOn": 20000, "repeat": "once"}),
        ("createTeamAssignment", {"rounds": 1, "dueOn": "2026-11-30T00:00:00", "repeat": "once"}),
        ("setTeamMemberRole", {"role": "owner"}),
        ("transferTeam", {"memberId": "x"}),
    ],
)
def test_a_malformed_request_is_refused_without_repeating_it(
    firm: Api, operation: str, body: dict[str, object]
) -> None:
    refused = firm.call(operation, json_body=body, **PATHS.get(operation, {}))
    assert (refused.status, refused.body["code"]) == (400, "validation_error")
    for value in body.values():
        if isinstance(value, str) and len(value) > 3:
            assert value not in refused.body["detail"]


@pytest.mark.parametrize("operation", sorted(PATHS))
def test_a_malformed_id_is_refused(firm: Api, operation: str) -> None:
    (name,) = PATHS[operation]
    assert attempt(firm, operation, OWNER, **{name: "BAD"}).status == 400


# Leaving, removing, roles


def test_leaving_takes_a_person_out_of_the_reports_at_once(firm: Api, dynamodb: Any) -> None:
    assert firm.call("leaveTeam", user=MEMBER).body == {}
    text = json.dumps(report(firm))
    assert "Mia" not in text
    assert firm.call("getTeam", user=MEMBER).body == {}
    assert firm.call("leaveTeam", user=MEMBER).status == 404
    left = json.dumps(
        [i for i in dynamodb.scan(TableName=TABLE)["Items"] if "TEAM#" in i["pk"]["S"]]
    )
    assert MEMBER not in left
    assert "Mia" not in left


def test_a_removed_person_is_out_at_once_and_a_second_removal_finds_nobody(firm: Api) -> None:
    mia = member_id(firm, "Mia")
    after = firm.call("removeTeamMember", user=MANAGER, memberId=mia)
    assert [m["name"] for m in after.body["members"]] == ["Rosa", "Max"]
    assert firm.call("getTeam", user=MEMBER).body == {}
    assert firm.call("removeTeamMember", user=MANAGER, memberId=mia).status == 404


def test_the_owner_hands_the_team_over_before_leaving(firm: Api) -> None:
    stuck = firm.call("leaveTeam")
    assert (stuck.status, stuck.body["code"]) == (409, "conflict")
    not_yet = firm.call("transferTeam", json_body={"memberId": member_id(firm, "Mia")})
    assert (not_yet.status, not_yet.body["code"]) == (409, "conflict")
    handed = firm.call("transferTeam", json_body={"memberId": member_id(firm, "Max")})
    assert handed.body["team"]["me"]["role"] == "manager"
    assert [m["role"] for m in report(firm, MANAGER)["members"]] == ["owner", "manager", "member"]
    assert firm.call("leaveTeam").body == {}
    assert firm.call("getTeamReport").status == 404


def test_a_role_taken_away_stops_working_at_once(firm: Api) -> None:
    assert firm.call("getTeamReport", user=MANAGER).status == 200
    firm.call("setTeamMemberRole", json_body={"role": "member"}, memberId=member_id(firm, "Max"))
    assert firm.call("getTeamReport", user=MANAGER).status == 404


def test_names_can_be_changed(firm: Api) -> None:
    renamed = firm.call("renameTeam", json_body={"name": "Harbour Clinic"})
    assert renamed.body["team"]["name"] == "Harbour Clinic"
    mine = firm.call("setTeamDisplayName", user=MEMBER, json_body={"displayName": "Mia L."})
    assert mine.body["team"]["me"]["name"] == "Mia L."
    assert "Mia L." in json.dumps(report(firm))


def test_a_name_changes_only_so_often_in_a_day_so_the_log_cannot_be_buried(firm: Api) -> None:
    def rename(name: str) -> ApiResponse:
        return firm.call("setTeamDisplayName", user=MEMBER, json_body={"displayName": name})

    assert [rename(f"Mia {n}").status for n in range(3)] == [200] * 3
    refused = rename("Mia again")
    assert (refused.status, refused.body["code"]) == (409, "conflict")
    assert rename("Mia 2").status == 200  # her name already: nothing to change
    kinds = [e["kind"] for e in firm.call("getTeamActivity").body["entries"]]
    assert kinds.count("member_renamed") == 3
    firm.clock[0] += timedelta(days=1)
    assert rename("Mia again").status == 200


def test_deleting_a_team_leaves_everyone_without_one(firm: Api) -> None:
    assert firm.call("deleteTeam", json_body={"name": "Harbour Dental"}).body == {}
    for user in (OWNER, MANAGER, MEMBER):
        assert firm.call("getTeam", user=user).body == {}
    assert create(firm, MEMBER, "My own").status == 201


def test_a_deletion_cut_short_still_leaves_nobody_in_the_team(
    firm: Api, monkeypatch: pytest.MonkeyPatch, log_records: list[str]
) -> None:
    """The team's record goes first; what could not be erased is logged as a count, is
    read by nothing and expires on its own."""
    store = _teams(firm)._store
    monkeypatch.setattr(store, "erase_team", lambda state, now: 4)
    assert firm.call("deleteTeam", json_body={"name": "Harbour Dental"}).status == 200
    assert firm.call("getTeam", user=MEMBER).body == {}
    assert firm.call("getTeamReport", user=MANAGER).status == 404
    assert create(firm, MEMBER, "My own").status == 201
    assert any("team erasure incomplete" in r and "'team_items_left': 4" in r for r in log_records)


def _team_items(dynamodb: Any) -> dict[str, Any]:
    found = dynamodb.scan(TableName=TABLE)["Items"]
    return {f"{i['pk']['S']} {i['sk']['S']}": i for i in found if i["pk"]["S"][:4] == "TEAM"}


@pytest.fixture
def cut_short(stocked: Api, monkeypatch: pytest.MonkeyPatch) -> Api:
    """A firm whose team was deleted by a request that ended before it erased anything but
    the team's record."""
    with monkeypatch.context() as patched:
        patched.setattr(_teams(stocked)._store, "erase_team", lambda state, now: 0)
        assert stocked.call("deleteTeam", json_body={"name": "Harbour Dental"}).status == 200
    return stocked


def test_a_deleted_team_collects_nothing_more_about_its_people(
    cut_short: Api, dynamodb: Any
) -> None:
    api = cut_short
    left = _team_items(dynamodb)
    assert f"TEAMOF#{MEMBER} TEAM" in left  # what a deletion cut short leaves behind
    assert finish(api, MEMBER, 1, start(api, MEMBER, 1)).status == 200
    api.bedrock.add_response("converse", text_response(LEGITIMATE_ANALYSIS))
    checked = api.call(
        "analyzeMessage", user=MEMBER, json_body={"kind": "email", "content": "Hello there"}
    )
    assert checked.status == 200
    assert _team_items(dynamodb) == left


def test_a_person_who_looks_is_rid_of_what_a_deletion_left_about_them(
    cut_short: Api, dynamodb: Any
) -> None:
    api = cut_short
    assert api.call("getTeam", user=MEMBER).body == {}
    left = _team_items(dynamodb)
    pointer = left[f"TEAMOF#{MEMBER} TEAM"]
    assert set(pointer) == {"pk", "sk", "version", "expiresAt"}
    assert "teamId" in left[f"TEAMOF#{MANAGER} TEAM"]  # another person's is theirs to find
    # Nothing is left to erase, so looking again writes nothing.
    assert api.call("getTeam", user=MEMBER).body == {}
    assert _team_items(dynamodb) == left


def test_looking_while_erasing_fails_still_says_there_is_no_team(
    cut_short: Api, monkeypatch: pytest.MonkeyPatch, log_records: list[str]
) -> None:
    monkeypatch.setattr(_teams(cut_short)._store, "erase_membership", lambda user, was, now: 2)
    assert cut_short.call("getTeam", user=MEMBER).body == {}
    assert any("team erasure incomplete" in r and "'team_items_left': 2" in r for r in log_records)


def test_a_deletion_that_is_cut_short_can_be_told_from_the_log(
    firm: Api, log_records: list[str]
) -> None:
    assert firm.call("deleteTeam", json_body={"name": "Harbour Dental"}).status == 200
    said = [r for r in log_records if "team erasure" in r]
    assert ["started" in r for r in said] == [True, False]
    assert "team erasure finished" in said[1]


def _teams(api: Api) -> TeamService:
    """The service behind the routes, for its store."""
    for route in api.app._static_routes:
        for cell in route.func.__closure__ or ():
            if isinstance(cell.cell_contents, TeamService):
                return cell.cell_contents
    raise AssertionError("no team route")


# Links and training have limits


def test_a_team_has_only_so_many_links_and_assignments(firm: Api) -> None:
    refusals = set()
    for operation in ("createTeamInvitation", "createTeamAssignment"):
        for _ in range(25):
            made = firm.call(operation, json_body=BODIES[operation])
            if made.status != 201:
                refusals.add((operation, made.status, made.body["code"]))
                break
    assert refusals == {
        ("createTeamInvitation", 409, "conflict"),
        ("createTeamAssignment", 409, "conflict"),
    }


# What a round adds


@pytest.fixture
def stocked(firm: Api) -> Api:
    repo = DynamoRepository(firm.dynamodb, TABLE, sleep=lambda _: None)
    for n in range(3):
        for scenario in SCENARIOS.values():
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            repo.add_pool_item(
                ItemUse.PRACTICE,
                copy,
                pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE),
            )
    return firm


def round_id(number: int) -> str:
    return f"0d5e1a2b-0000-4000-8000-{number:012d}"


def start(api: Api, user: str, number: int) -> list[str]:
    started = api.call(
        "startRound", user=user, json_body={"roundId": round_id(number), "timeZone": ZONE}
    )
    assert started.status == 201, started.body
    return [i["scenario"]["id"] for i in started.body["round"]["items"]]


def finish(api: Api, user: str, number: int, ids: list[str], wrong: int = 0) -> ApiResponse:
    for n, item in enumerate(ids):
        truth = _scenario(item).answer
        other = Verdict.LEGITIMATE if truth is Verdict.PHISHING else Verdict.PHISHING
        api.clock[0] += timedelta(seconds=10)
        answered = api.call(
            "answerRoundItem",
            user=user,
            json_body={"verdict": (other if n < wrong else truth).value},
            roundId=round_id(number),
            itemId=item,
        )
        assert answered.status == 200, answered.body
    return api.call("completeRound", user=user, roundId=round_id(number))


def test_a_finished_round_counts_once_and_completes_the_training(stocked: Api) -> None:
    api = stocked
    assigned = api.call(
        "createTeamAssignment",
        user=MANAGER,
        json_body={"rounds": 1, "dueOn": "2026-11-30", "repeat": "monthly"},
    )
    assert assigned.status == 201
    due = api.call("getTeam", user=MEMBER).body["team"]["training"]
    assert [(t["status"], t["roundsDone"], t["dueOn"]) for t in due] == [("to_do", 0, "2026-11-30")]
    done = finish(api, MEMBER, 1, start(api, MEMBER, 1), wrong=2)
    assert done.status == 200
    # Completing again returns what the round earned and counts nothing more.
    assert api.call("completeRound", user=MEMBER, roundId=round_id(1)).status == 200
    mia = next(m for m in report(api)["members"] if m["name"] == "Mia")
    assert mia["rounds"] == 1
    assert mia["lastActiveOn"] == "2026-11-23"
    assert mia["training"][0] == {
        "periodId": due[0]["periodId"],
        "status": "done",
        "completedOn": "2026-11-23",
    }
    assert report(api)["training"][0]["done"] == 1


def test_nothing_a_manager_can_read_says_how_a_person_answered(stocked: Api) -> None:
    api = stocked
    finish(api, MEMBER, 1, start(api, MEMBER, 1), wrong=3)
    api.clock[0] += timedelta(days=9)  # 2 December: November is over
    seen = [
        api.call(op, user=MANAGER).body
        for op in ("getTeamReport", "getTeamActivity", "listTeamInvitations", "getTeam")
    ]
    text = json.dumps(seen)
    for word in ("correct", "wrong", "verdict", "score", "phishing", "module", MEMBER):
        assert word not in text
    # One person practised in November: too few for a team figure.
    assert report(api)["accuracy"] == {"minimumPeople": 5, "months": [{"month": "2026-11"}]}


def test_a_team_figure_appears_with_five_people_once_the_month_is_over(stocked: Api) -> None:
    api = stocked
    token = link(api)
    people = [OWNER, MANAGER, MEMBER, STRANGER, RIVAL]
    for user in people[3:]:
        join(api, token, user, user[-2:])
    for n, user in enumerate(people):
        ids = start(api, user, n + 1)
        finish(api, user, n + 1, ids, wrong=len(ids) if n == 0 else 0)
    assert report(api)["accuracy"]["months"] == []
    api.clock[0] += timedelta(days=9)  # 2 December: November is over
    months = report(api)["accuracy"]["months"]
    assert months == [{"month": "2026-11", "percent": 80}]
    # Someone leaving changes neither the figure nor what can be worked out from it.
    api.call("leaveTeam", user=MEMBER)
    assert report(api)["accuracy"]["months"] == months


@pytest.mark.parametrize("operation", ["getTeamReport", "createTeamAssignment"])
def test_a_report_read_while_someone_is_removed_gives_nothing_about_them(
    stocked: Api, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """The removal lands after the report read who is in the team and before it read their
    part. Counted without them, the month's figure would differ from the one shown before
    and after, and the difference is their own accuracy."""
    api = stocked
    token = link(api)
    people = [OWNER, MANAGER, MEMBER, STRANGER, RIVAL, SIXTH]
    for user in people[3:]:
        join(api, token, user, user[-2:])
    for n, user in enumerate(people):
        ids = start(api, user, n + 1)
        finish(api, user, n + 1, ids, wrong=len(ids) if user == MEMBER else 0)
    api.clock[0] += timedelta(days=9)  # 2 December: November is over
    shown = report(api)["accuracy"]["months"]
    assert shown == [{"month": "2026-11", "percent": 83}]
    mia = member_id(api, "Mia")
    store = _teams(api)._store
    real, removed = store.get_member_progress, [False]

    def read(team: str, member: str) -> Any:
        if not removed[0]:
            removed[0] = True
            assert api.call("removeTeamMember", user=MANAGER, memberId=mia).status == 200
        return real(team, member)

    monkeypatch.setattr(store, "get_member_progress", read)
    body = {**BODIES["createTeamAssignment"], "dueOn": "2026-12-20"}
    during = api.call(operation, json_body=body if operation == "createTeamAssignment" else None)
    assert during.status in {200, 201}
    assert "Mia" not in [m["name"] for m in during.body["members"]]
    assert during.body["accuracy"]["months"] == shown
    assert report(api)["accuracy"]["months"] == shown


def test_a_report_nobody_stays_still_for_is_refused_not_guessed(
    firm: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Someone goes every time the parts are read: there is no moment to report, so the
    answer is to try again, never a report of whoever is left."""
    store = _teams(firm)._store
    real, reads = store.get_team, [0]

    def moving(team_id: str) -> Any:
        reads[0] += 1
        state = real(team_id)
        if state is None or reads[0] % 2:
            return state
        return state.model_copy(update={"members": state.members[:-1]})

    monkeypatch.setattr(store, "get_team", moving)
    refused = firm.call("getTeamReport")
    assert (refused.status, refused.body["code"]) == (503, "service_unavailable")
    assert reads[0] == 2 * MAX_WRITE_TRIES
    monkeypatch.undo()
    assert firm.call("getTeamReport").status == 200


def test_nothing_from_before_joining_is_shared(api: Api) -> None:
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    for scenario in SCENARIOS.values():
        repo.add_pool_item(
            ItemUse.PRACTICE,
            scenario,
            pool_item(scenario, demo_template(scenario), ItemUse.PRACTICE),
        )
    create(api)
    token = link(api)
    ids = start(api, MEMBER, 1)
    api.clock[0] += timedelta(minutes=1)
    assert join(api, token, MEMBER).status == 200
    # Begun before joining, finished after: still not the team's.
    assert finish(api, MEMBER, 1, ids).status == 200
    me = api.call("getTeam", user=MEMBER).body["team"]["me"]
    assert me["rounds"] == 0
    assert "lastActiveOn" not in me


def test_practice_goes_on_as_before_after_leaving(stocked: Api) -> None:
    ids = start(stocked, MEMBER, 1)
    assert stocked.call("leaveTeam", user=MEMBER).status == 200
    assert finish(stocked, MEMBER, 1, ids).status == 200
    assert "Mia" not in json.dumps(report(stocked))


# The log


def test_the_log_says_what_changed_and_forgets_who_left(firm: Api) -> None:
    firm.call("removeTeamMember", user=MANAGER, memberId=member_id(firm, "Mia"))
    entries = firm.call("getTeamActivity", user=MANAGER).body["entries"]
    assert [(e["kind"], e.get("actor"), e.get("subject")) for e in entries] == [
        ("member_removed", "Max", None),
        ("role_changed", "Rosa", "Max"),
        ("member_joined", None, None),
        ("member_joined", "Max", None),
        ("invitation_created", "Rosa", None),
        ("team_created", "Rosa", None),
    ]


def test_the_log_is_read_a_page_at_a_time(firm: Api) -> None:
    for n in range(40):
        firm.call("renameTeam", json_body={"name": f"Name {n}"})
    seen: list[int] = []
    query: dict[str, str] | None = None
    while True:
        page = firm.call("getTeamActivity", query=query).body
        seen += [e["number"] for e in page["entries"]]
        if "nextBefore" not in page:
            break
        query = {"before": page["nextBefore"]}
    assert seen == list(range(45, 0, -1))
    assert firm.call("getTeamActivity", query={"before": "x"}).status == 400
    assert firm.call("getTeamActivity", query={"before": "0"}).body == {"entries": []}


# Fair use of the shared limits


def test_a_team_cannot_use_up_what_everyone_shares(firm: Api) -> None:
    """A person may make 3 model calls a day and everyone together 5; a team, 3."""

    def analyse(user: str) -> ApiResponse:
        firm.bedrock.add_response("converse", text_response(LEGITIMATE_ANALYSIS))
        return firm.call(
            "analyzeMessage", user=user, json_body={"kind": "email", "content": "Hello there"}
        )

    used = [analyse(u) for u in (OWNER, MANAGER, MEMBER)]
    assert [r.status for r in used] == [200, 200, 200]
    refused = analyse(MEMBER)
    assert refused.status == 429
    assert refused.body["quota"] == {"kind": "model", "scope": "team"}
    assert "team" in refused.body["detail"]
    # Someone outside the team still has their share of the day.
    assert analyse(STRANGER).status == 200


# Races


def _losing(store: Any, times: int, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    real, calls = store.save_team, [0]

    def save(write: Any) -> None:
        calls[0] += 1
        if calls[0] <= times:
            raise TeamConflictError
        real(write)

    monkeypatch.setattr(store, "save_team", save)
    return calls


def test_the_last_seat_goes_to_one_of_two_people(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both read one free seat; the second write finds the team changed, reads again and is
    told the team is full."""
    create(api)
    token = link(api)
    for n in range(TEAM_SEATS - 2):
        join(api, token, f"user-{n}", f"Person {n}")
    store = _teams(api)._store
    real: Callable[[Any], None] = store.save_team
    raced: list[ApiResponse] = []

    def save(write: Any) -> None:
        if not raced and write.joined is not None and write.joined.user_id == STRANGER:
            raced.append(ApiResponse(0, {}, None))
            raced[0] = join(api, token, RIVAL)  # lands between the read and the write
        real(write)

    monkeypatch.setattr(store, "save_team", save)
    late = join(api, token, STRANGER)
    assert raced[0].status == 200
    assert (late.status, late.body["code"]) == (409, "team_full")
    assert len(report(api)["members"]) == TEAM_SEATS


def test_a_manager_removed_while_acting_changes_nothing(
    firm: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _teams(firm)._store
    max_id, mia_id = member_id(firm, "Max"), member_id(firm, "Mia")
    real: Callable[[Any], None] = store.save_team
    raced: list[int] = []

    def save(write: Any) -> None:
        if not raced:
            raced.append(1)
            assert firm.call("removeTeamMember", memberId=max_id).status == 200
        real(write)

    monkeypatch.setattr(store, "save_team", save)
    assert firm.call("removeTeamMember", user=MANAGER, memberId=mia_id).status == 404
    assert [m["name"] for m in report(firm)["members"]] == ["Rosa", "Mia"]


WRITES: dict[str, tuple[str, dict[str, object] | None]] = {
    "leaveTeam": (MEMBER, None),
    "setTeamDisplayName": (MEMBER, BODIES["setTeamDisplayName"]),
    "renameTeam": (OWNER, BODIES["renameTeam"]),
    "createTeamInvitation": (OWNER, BODIES["createTeamInvitation"]),
    "createTeamAssignment": (OWNER, BODIES["createTeamAssignment"]),
    "revokeTeamInvitation": (OWNER, None),
    "endTeamAssignment": (OWNER, None),
    "removeTeamMember": (OWNER, None),
    "setTeamMemberRole": (OWNER, {"role": "manager"}),
    "transferTeam": (OWNER, None),
    "deleteTeam": (OWNER, {"name": "Harbour Dental"}),
    "createTeam": (STRANGER, None),
    "joinTeam": (STRANGER, None),
}


@pytest.mark.parametrize("operation", sorted(WRITES))
def test_a_change_is_tried_again_and_then_asks_to_come_back(
    firm: Api, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    user, body = WRITES[operation]
    token = link(firm)
    assigned = firm.call("createTeamAssignment", json_body=BODIES["createTeamAssignment"])
    ids = {
        "revokeTeamInvitation": {
            "invitationId": firm.call("listTeamInvitations").body["invitations"][0]["id"]
        },
        "endTeamAssignment": {"assignmentId": assigned.body["training"][0]["assignmentId"]},
        "removeTeamMember": {"memberId": member_id(firm, "Mia")},
        "setTeamMemberRole": {"memberId": member_id(firm, "Mia")},
    }.get(operation, {})
    if operation == "transferTeam":
        body = {"memberId": member_id(firm, "Max")}
    person = {"displayName": "Sam", "disclosureVersion": DISCLOSURE}
    if operation == "createTeam":
        body = {"name": "New", "timeZone": ZONE, **person}
    if operation == "joinTeam":
        body = {"token": token, **person}
    store = _teams(firm)._store
    method = "close_team" if operation == "deleteTeam" else "save_team"
    real = getattr(store, method)
    calls = [0]

    def busy(*args: Any) -> None:
        calls[0] += 1
        if calls[0] <= MAX_WRITE_TRIES:
            raise TeamConflictError
        real(*args)

    monkeypatch.setattr(store, method, busy)
    refused = firm.call(operation, user=user, json_body=body, **ids)
    assert (refused.status, refused.body["code"]) == (503, "service_unavailable")
    assert calls[0] == MAX_WRITE_TRIES
    assert firm.call(operation, user=user, json_body=body, **ids).status in {200, 201}


def test_the_clock_of_the_harness_is_the_one_the_dates_above_assume() -> None:
    assert NOW.date().isoformat() == "2026-11-23"
