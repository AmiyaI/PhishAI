"""An interest list (joinWaitlist with `interest`): open in both sign up modes, apart from
the waitlist and from the other list, and as silent about who is on it.

Named to run before test_routes.py, whose last test checks that every documented
(operation, status) pair was exercised in this session.
"""

import base64
import io
import json
from argparse import Namespace
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import waitlist_partition
from phishai.api.requests import WaitlistJoinRequest, names_interest
from phishai.domain.waitlist import ConsentVersion, Interest, SignupMode, consent_fits
from tests.api.harness import NOW, WAITLIST_IP_QUOTA, WAITLIST_MAX_ENTRIES, Api, build_api
from tests.api.test_join_waitlist_privacy import OPERATOR
from tests.conftest import TABLE

ADDRESS = "ada@example.com"
WAITLIST_TEXT = "2026-11-25"
INTEREST_TEXT = "2026-12-27"
LISTS = (None, *Interest)


@pytest.fixture(params=[SignupMode.OPEN, SignupMode.WAITLIST])
def api(request: pytest.FixtureRequest, dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb, signup_mode=request.param)


@pytest.fixture
def open_api(dynamodb: DynamoDBClient) -> Api:
    return build_api(dynamodb, signup_mode=SignupMode.OPEN)


def _ask(api: Api, interest: str = "teams", network: int = 1, **extra: object) -> Any:
    body: dict[str, object] = {
        "email": ADDRESS,
        "consentVersion": INTEREST_TEXT,
        "interest": interest,
    }
    ip = f"198.51.100.{network}"
    return api.call("joinWaitlist", user=None, json_body=body | extra, source_ip=ip)


def _listed(api: Api, interest: Interest | None) -> list[str]:
    partition = waitlist_partition(interest)
    return [e.email for e in OPERATOR.entries(api.dynamodb, TABLE, NOW, partition)]


@pytest.mark.parametrize("interest", list(Interest))
def test_asking_is_accepted_in_both_modes_and_kept_on_that_list_only(
    api: Api, interest: Interest
) -> None:
    response = _ask(api, interest.value, source="search")
    assert (response.status, response.body) == (202, {"status": "received"})
    for on in LISTS:
        assert _listed(api, on) == ([ADDRESS] if on is interest else [])
    item = api.dynamodb.get_item(
        TableName=TABLE,
        Key={"pk": {"S": f"WAITLIST#{interest.value}"}, "sk": {"S": f"ENTRY#{ADDRESS}"}},
    )["Item"]
    # The same attributes as a waitlist entry: the list is the key, never a stored field.
    assert set(item) == {
        "pk",
        "sk",
        "joinedOn",
        "consentVersion",
        "source",
        "expiresAt",
        "revision",
    }
    assert item["consentVersion"] == {"S": INTEREST_TEXT}


def test_a_listed_address_a_new_one_and_a_caught_one_get_the_same_answer(api: Api) -> None:
    first = _ask(api, network=1)
    again = _ask(api, network=2)
    caught = _ask(api, network=3, email="bot@example.com", website="https://spam.example")
    assert first == again == caught
    assert _listed(api, Interest.TEAMS) == [ADDRESS]
    assert OPERATOR.stored_count(api.dynamodb, TABLE, waitlist_partition(Interest.TEAMS)) == 3


def test_a_full_list_does_not_fill_the_others(open_api: Api) -> None:
    for n in range(WAITLIST_MAX_ENTRIES):
        assert _ask(open_api, network=n, email=f"a{n}@example.com").status == 202
    refused = _ask(open_api, network=99)
    assert (refused.status, refused.body["code"]) == (409, "waitlist_full")
    assert OPERATOR.stored_count(open_api.dynamodb, TABLE) == 0


def test_the_daily_limit_covers_every_list_together(api: Api) -> None:
    """One network cannot get a fresh allowance by naming another list."""
    names = [i.value for i in Interest]
    for n in range(WAITLIST_IP_QUOTA):
        assert _ask(api, names[n % 2], email=f"a{n}@example.com").status == 202
    assert _ask(api, names[0]).status == 429
    assert _ask(api, names[1]).status == 429


def test_the_waitlist_itself_stays_closed_while_sign_up_is_open(open_api: Api) -> None:
    body = {"email": ADDRESS, "consentVersion": WAITLIST_TEXT}
    refused = open_api.call("joinWaitlist", user=None, json_body=body)
    assert (refused.status, refused.body["code"]) == (409, "signup_open")
    assert _listed(open_api, None) == []


@pytest.mark.parametrize(
    "body",
    [
        {"email": ADDRESS, "consentVersion": WAITLIST_TEXT, "interest": "teams"},
        {"email": ADDRESS, "consentVersion": INTEREST_TEXT, "interest": "SECRET-LIST"},
        {"email": ADDRESS, "consentVersion": INTEREST_TEXT, "interest": None},
        {"email": "not an address", "consentVersion": INTEREST_TEXT, "interest": "teams"},
        {"consentVersion": INTEREST_TEXT, "interest": "teams"},
    ],
)
def test_a_request_that_names_an_interest_wrongly_is_400_and_stores_nothing(
    api: Api, body: dict[str, object]
) -> None:
    response = api.call("joinWaitlist", user=None, json_body=body)
    assert (response.status, response.body["code"]) == (400, "validation_error")
    assert "SECRET" not in json.dumps(response.body)
    assert api.dynamodb.scan(TableName=TABLE)["Items"] == []


def test_the_interest_text_is_refused_for_the_waitlist(dynamodb: DynamoDBClient) -> None:
    waitlist = build_api(dynamodb, signup_mode=SignupMode.WAITLIST)
    body = {"email": ADDRESS, "consentVersion": INTEREST_TEXT}
    assert waitlist.call("joinWaitlist", user=None, json_body=body).status == 400


def test_every_consent_text_belongs_to_one_kind_of_list() -> None:
    for version in ConsentVersion:
        assert consent_fits(None, version) is not consent_fits(Interest.TEAMS, version)
        assert consent_fits(Interest.TEAMS, version) is consent_fits(Interest.BRAND_WATCH, version)


@pytest.mark.parametrize(
    ("body", "named"),
    [
        ('{"interest": "teams"}', True),
        ('{"interest": 5}', True),
        ('{"email": "interest"}', False),
        ('["interest"]', False),
        ('{"interest"', False),
        ("", False),
        (None, False),
        ("[" * 1500, False),
        ('{"interest": "' + "x" * 2 * WaitlistJoinRequest.max_body_bytes + '"}', False),
    ],
)
def test_whether_a_body_names_an_interest_is_read_without_failing(
    body: str | None, named: bool
) -> None:
    assert names_interest(body, base64_encoded=False) is named
    encoded = None if body is None else base64.b64encode(body.encode()).decode()
    assert names_interest(encoded, base64_encoded=True) is named
    assert names_interest("not base64 \xff", base64_encoded=True) is False


def test_the_owner_works_on_one_list_and_a_removal_covers_them_all(
    open_api: Api, capsys: pytest.CaptureFixture[str]
) -> None:
    for n, interest in enumerate(Interest):
        _ask(open_api, interest.value, network=n)
        _ask(open_api, interest.value, network=n + 10, email=f"{interest.value}@example.com")
    target = OPERATOR.Target(environment="dev", region="us-east-1", table=TABLE)

    def run(stdin: str = "", **args: object) -> str:
        assert (
            OPERATOR.run(Namespace(**args), open_api.dynamodb, target, NOW, io.StringIO(stdin)) == 0
        )
        return capsys.readouterr().out

    assert run(command="count", list="teams") == (
        "dev, teams list: 2 entries kept, 2 stored, capping count 2.\n"
    )
    assert run(command="count", list=None) == "dev: 0 entries kept, 0 stored, capping count 0.\n"
    exported = run(command="export", list="brand_watch", out="-")
    assert "brand_watch@example.com" in exported
    assert "teams@example.com" not in exported
    assert run(command="delete", stdin=ADDRESS) == "Deleted.\n"
    assert _listed(open_api, Interest.TEAMS) == ["teams@example.com"]
    assert _listed(open_api, Interest.BRAND_WATCH) == ["brand_watch@example.com"]
    assert run(command="delete", stdin=ADDRESS) == "That address is not on the list.\n"
    rows = OPERATOR.read_export(io.StringIO(exported))
    # The export of one list never clears another, and clears its own.
    assert OPERATOR.purge(open_api.dynamodb, TABLE, rows).deleted == 0
    partition = waitlist_partition(Interest.BRAND_WATCH)
    assert OPERATOR.purge(open_api.dynamodb, TABLE, rows, partition).deleted == 1
    # No maintenance lowers a count.
    for interest in Interest:
        assert OPERATOR.stored_count(open_api.dynamodb, TABLE, waitlist_partition(interest)) == 2
