"""The script that takes an account the owner is about to delete out of its team: the app's
own leaving and deleting (moto, no AWS), refused for an owner others still depend on."""

import json
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

import leave_team
from phishai.adapters.teams import DynamoTeamStore
from reset_learner import RefusedError
from tests.api.harness import USER, Api, build_api
from tests.api.test_manage_team_routes import MANAGER, MEMBER, create, join, link, report
from tests.conftest import TABLE


@pytest.fixture
def api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb, team_mode=True)


def everything(dynamodb: DynamoDBClient) -> str:
    return json.dumps(dynamodb.scan(TableName=TABLE)["Items"], default=str)


def test_it_leaves_only_when_confirmed_and_takes_the_name_with_it(
    api: Api, dynamodb: DynamoDBClient
) -> None:
    create(api)
    assert join(api, link(api), MEMBER, "Mia Zq7").status == 200
    before = everything(dynamodb)
    planned = leave_team.leave(dynamodb, TABLE, MEMBER, apply=False)
    assert planned == "Would leave (pass --confirm) a team of 2, as its member."
    assert everything(dynamodb) == before
    assert leave_team.leave(dynamodb, TABLE, MEMBER, apply=True) == (
        "Left a team of 2, as its member."
    )
    assert "Mia Zq7" not in everything(dynamodb)
    assert MEMBER not in json.dumps(report(api))
    assert [m["name"] for m in report(api)["members"]] == ["Rosa"]
    assert leave_team.leave(dynamodb, TABLE, MEMBER, apply=True).startswith("The account is in no")


def test_an_owner_alone_deletes_the_team(api: Api, dynamodb: DynamoDBClient) -> None:
    create(api)
    assert (
        leave_team.leave(dynamodb, TABLE, USER, apply=True) == "Deleted a team of 1, as its owner."
    )
    assert api.call("getTeam").body == {}
    assert "Harbour Dental" not in everything(dynamodb)


def test_an_owner_others_depend_on_is_refused_and_nothing_changes(
    api: Api, dynamodb: DynamoDBClient
) -> None:
    create(api)
    assert join(api, link(api), MANAGER, "Max").status == 200
    before = everything(dynamodb)
    with pytest.raises(RefusedError, match="owns a team of 2"):
        leave_team.leave(dynamodb, TABLE, USER, apply=True)
    assert everything(dynamodb) == before


def test_an_account_in_no_team_reads_and_changes_nothing_else(dynamodb: DynamoDBClient) -> None:
    said = leave_team.leave(dynamodb, TABLE, MEMBER, apply=True)
    assert said == "The account is in no team. Nothing to do."
    assert DynamoTeamStore(dynamodb, TABLE).get_team_pointer(MEMBER) is None


def test_the_command_checks_the_account_before_the_table(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[str] = []

    class Sts:
        def get_caller_identity(self) -> dict[str, str]:
            return {"Account": "999999999999"}

    def client(service: str, **_: Any) -> Any:
        asked.append(service)
        return Sts()

    monkeypatch.setattr("leave_team.boto3.client", client)
    status = leave_team.main(
        ["--environment", "dev", "--account", "123456789012", "--user", MEMBER, "--confirm"]
    )
    assert status == 2
    assert "another account" in capsys.readouterr().err
    assert asked == ["sts"]
