"""The pre sign-up trigger links, refuses or separates exactly as docs/architecture.md says."""

import ast
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import boto3
import pytest
from botocore.exceptions import ClientError

from phishai import signin_link
from phishai.signin_link import (
    CLOSED_MESSAGE,
    FAILED_MESSAGE,
    MAX_PAGES,
    REFUSED_MESSAGE,
    UNVERIFIED_MESSAGE,
    SignInRefused,
    is_true,
    open_handler,
    provider_of,
    waitlist_handler,
)
from tests.conftest import REGION

POOL = "us-east-1_TestPool1"
EMAIL = "learner@gmail.com"


class FakeCognito:
    """ListUsers answers from `users`; every call is recorded."""

    def __init__(self, users: list[dict[str, Any]] | None = None, *, fail: bool = False) -> None:
        self.users = users or []
        self.fail = fail
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def list_users(self, **kwargs: Any) -> Mapping[str, Any]:
        self.calls.append(("list_users", kwargs))
        if self.fail:
            raise ClientError({"Error": {"Code": "TooManyRequestsException"}}, "ListUsers")
        wanted = kwargs["Filter"].removeprefix('email = "').removesuffix('"')
        return {"Users": [u for u in self.users if u["_email"] == wanted]}

    def admin_link_provider_for_user(self, **kwargs: Any) -> Mapping[str, Any]:
        self.calls.append(("admin_link_provider_for_user", kwargs))
        return {}

    def linked(self) -> list[dict[str, Any]]:
        return [args for name, args in self.calls if name == "admin_link_provider_for_user"]


def decide(cognito: FakeCognito, event: Mapping[str, Any], *, new_accounts: bool = True) -> str:
    """The decision in open mode, unless a test is about the waitlist."""
    return signin_link.decide(cognito, event, new_accounts=new_accounts)


def native(
    email: str = EMAIL, *, status: str = "CONFIRMED", verified: str = "true", name: str = "n-1"
) -> dict[str, Any]:
    return {
        "_email": email,
        "Username": name,
        "UserStatus": status,
        "Attributes": [{"Name": "email_verified", "Value": verified}],
    }


def federated_event(
    user_name: str = "Google_1234567890",
    email: str | None = EMAIL,
    email_verified: object = "true",
) -> dict[str, Any]:
    attributes: dict[str, Any] = {}
    if email is not None:
        attributes["email"] = email
    if email_verified is not None:
        attributes["email_verified"] = email_verified
    return {
        "version": "1",
        "triggerSource": "PreSignUp_ExternalProvider",
        "userPoolId": POOL,
        "userName": user_name,
        "request": {"userAttributes": attributes},
        "response": {"autoConfirmUser": False, "autoVerifyEmail": False, "autoVerifyPhone": False},
    }


def test_no_password_account_means_a_separate_federated_user() -> None:
    cognito = FakeCognito()
    assert decide(cognito, federated_event()) == "separate"
    assert cognito.linked() == []


def test_a_gmail_address_google_verified_links_to_the_password_account() -> None:
    cognito = FakeCognito([native(name="native-user")])
    assert decide(cognito, federated_event("google_1234567890")) == "linked"
    assert cognito.linked() == [
        {
            "UserPoolId": POOL,
            "DestinationUser": {"ProviderName": "Cognito", "ProviderAttributeValue": "native-user"},
            "SourceUser": {
                "ProviderName": "Google",
                "ProviderAttributeName": "Cognito_Subject",
                "ProviderAttributeValue": "1234567890",
            },
        }
    ]


def test_an_icloud_address_apple_verified_links_with_a_boolean_claim() -> None:
    cognito = FakeCognito([native("someone@icloud.com")])
    event = federated_event("SignInWithApple_001.abc.123", "someone@icloud.com", True)
    assert decide(cognito, event) == "linked"
    source = cognito.linked()[0]["SourceUser"]
    assert source["ProviderName"] == "SignInWithApple"
    assert source["ProviderAttributeValue"] == "001.abc.123"


@pytest.mark.parametrize(
    ("user_name", "email", "verified"),
    [
        # Google is not the mailbox's host: anyone who could once read it can register it.
        ("Google_1", "learner@example.com", "true"),
        ("Google_1", "learner@yahoo.com", "true"),
        # Apple is not authoritative for a third party address either.
        ("SignInWithApple_1", "learner@gmail.com", "true"),
        # A name that only looks like the host's.
        ("Google_1", "learner@gmail.com.example.com", "true"),
        ("Google_1", "learner@notgmail.com", "true"),
    ],
)
@pytest.mark.parametrize("new_accounts", [True, False])
def test_an_untrusted_match_is_refused_and_never_linked(
    user_name: str, email: str, verified: object, new_accounts: bool
) -> None:
    cognito = FakeCognito([native(email)])
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event(user_name, email, verified), new_accounts=new_accounts)
    assert str(refused.value) == REFUSED_MESSAGE
    assert cognito.linked() == []


@pytest.mark.parametrize("verified", ["false", None, "yes", "", False, 1])
@pytest.mark.parametrize("users", [[], [native()]])
@pytest.mark.parametrize("new_accounts", [True, False])
def test_an_address_the_provider_does_not_vouch_for_gets_nothing(
    verified: object, users: list[dict[str, Any]], new_accounts: bool
) -> None:
    # Neither a link nor an account of its own: that account would carry an address nobody checked.
    # The answer is the same whether the address has an account, which it therefore does not tell.
    cognito = FakeCognito(users)
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event(email_verified=verified), new_accounts=new_accounts)
    assert str(refused.value) == UNVERIFIED_MESSAGE
    assert cognito.calls == []


def test_waitlist_mode_makes_no_new_account() -> None:
    cognito = FakeCognito()
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event(), new_accounts=False)
    assert str(refused.value) == CLOSED_MESSAGE
    assert cognito.linked() == []


def test_waitlist_mode_still_links_an_account_that_exists() -> None:
    cognito = FakeCognito([native(name="native-user")])
    assert decide(cognito, federated_event(), new_accounts=False) == "linked"
    [link] = cognito.linked()
    assert link["DestinationUser"]["ProviderAttributeValue"] == "native-user"


@pytest.mark.parametrize(
    "user",
    [native(status="UNCONFIRMED"), native(verified="false"), native(status="EXTERNAL_PROVIDER")],
)
def test_waitlist_mode_is_not_opened_by_an_account_nobody_proved(user: dict[str, Any]) -> None:
    with pytest.raises(SignInRefused) as refused:
        decide(FakeCognito([user]), federated_event(), new_accounts=False)
    assert str(refused.value) == CLOSED_MESSAGE


@pytest.mark.parametrize("status", ["RESET_REQUIRED", "FORCE_CHANGE_PASSWORD", "ARCHIVED"])
def test_an_account_that_cannot_be_linked_still_counts_as_existing(status: str) -> None:
    # No second account beside it, and no way around the reset an administrator asked for.
    cognito = FakeCognito([native(status=status)])
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event())
    assert str(refused.value) == REFUSED_MESSAGE
    assert cognito.linked() == []


class PagedCognito(FakeCognito):
    """Answers with `pages` in turn, the way ListUsers may: a filter can match on a later page."""

    def __init__(self, pages: list[list[dict[str, Any]]]) -> None:
        super().__init__()
        self.pages = pages

    def list_users(self, **kwargs: Any) -> Mapping[str, Any]:
        self.calls.append(("list_users", kwargs))
        at = int(kwargs.get("PaginationToken", "0"))
        more = {"PaginationToken": str(at + 1)} if at + 1 < len(self.pages) else {}
        return {"Users": self.pages[at], **more}


def test_an_account_on_a_later_page_is_found() -> None:
    cognito = PagedCognito([[], [native(name="native-user")]])
    assert decide(cognito, federated_event()) == "linked"
    assert [
        args.get("PaginationToken") for name, args in cognito.calls if name == "list_users"
    ] == [
        None,
        "1",
    ]


def test_more_pages_than_expected_refuse_rather_than_miss_an_account() -> None:
    cognito = PagedCognito([[]] * (MAX_PAGES + 1))
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event())
    assert str(refused.value) == FAILED_MESSAGE


def test_an_apple_private_relay_address_is_its_own_account() -> None:
    relay = "abc123@privaterelay.appleid.com"
    cognito = FakeCognito()
    assert decide(cognito, federated_event("SignInWithApple_1", relay, "true")) == "separate"
    assert cognito.linked() == []


def test_an_unconfirmed_or_unverified_password_account_is_not_a_link_target() -> None:
    # Someone who signed up with another person's address but never entered the code cannot
    # capture that person's Google sign-in, nor block it.
    cognito = FakeCognito(
        [native(status="UNCONFIRMED", name="a"), native(verified="false", name="b")]
    )
    assert decide(cognito, federated_event()) == "separate"
    assert cognito.linked() == []


def test_federated_users_with_the_same_email_are_not_link_targets() -> None:
    cognito = FakeCognito([native(status="EXTERNAL_PROVIDER", name="SignInWithApple_9")])
    assert decide(cognito, federated_event()) == "separate"


@pytest.mark.parametrize("name", ["signinwithapple_9", "SignInWithApple_9", "google_2"])
def test_a_federated_user_given_a_password_is_still_not_a_link_target(name: str) -> None:
    # Setting a password on a federated user makes its status CONFIRMED (Cognito Developer Guide,
    # Linking federated users). Its address was vouched for by a provider, never proved by a code
    # sent there, so whoever holds it must not receive the mailbox owner's Google sign-in.
    cognito = FakeCognito([native(status="CONFIRMED", name=name)])
    assert decide(cognito, federated_event()) == "separate"
    assert cognito.linked() == []


def test_a_password_account_typed_with_capitals_is_found() -> None:
    cognito = FakeCognito([native(EMAIL, name="native-user")])
    assert decide(cognito, federated_event(email="Learner@Gmail.com")) == "linked"
    filters = [args["Filter"] for name, args in cognito.calls if name == "list_users"]
    assert filters == ['email = "Learner@Gmail.com"', f'email = "{EMAIL}"']


def test_two_password_accounts_for_one_address_are_refused() -> None:
    cognito = FakeCognito([native(name="a"), native(name="b")])
    with pytest.raises(SignInRefused):
        decide(cognito, federated_event())
    assert cognito.linked() == []


@pytest.mark.parametrize("email", [None, "", "  "])
def test_no_email_means_no_account(email: str | None) -> None:
    cognito = FakeCognito([native()])
    with pytest.raises(SignInRefused) as refused:
        decide(cognito, federated_event(email=email))
    assert str(refused.value) == UNVERIFIED_MESSAGE
    assert cognito.calls == []


@pytest.mark.parametrize("email", ['a"b@gmail.com', "a\\b@gmail.com", "a\nb@gmail.com"])
def test_an_address_the_filter_cannot_carry_is_refused(email: str) -> None:
    with pytest.raises(SignInRefused) as refused:
        decide(FakeCognito(), federated_event(email=email))
    assert str(refused.value) == FAILED_MESSAGE


@pytest.mark.parametrize("user_name", ["Facebook_1", "Google", "Google_", "google1", ""])
def test_an_unknown_provider_is_refused(user_name: str) -> None:
    with pytest.raises(SignInRefused) as refused:
        decide(FakeCognito(), federated_event(user_name))
    assert str(refused.value) == FAILED_MESSAGE


def test_provider_names_ignore_case() -> None:
    assert provider_of("GOOGLE_1") == ("Google", "1")
    assert provider_of("signinwithapple_1.2") == ("SignInWithApple", "1.2")


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), ("true", True), (" TRUE ", True), (False, False), ("false", False), (1, False)],
)
def test_booleans_arrive_as_booleans_or_strings(value: object, expected: bool) -> None:
    assert is_true(value) is expected


def _handler(monkeypatch: pytest.MonkeyPatch, cognito: FakeCognito, event: dict[str, Any]) -> Any:
    monkeypatch.setattr(signin_link, "_client", cognito)
    return open_handler(event, cast(Any, None))


def test_the_handler_returns_the_event_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    event = federated_event()
    assert _handler(monkeypatch, FakeCognito([native()]), event) is event


def test_each_mode_has_its_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    """infra/signin_link.tf picks the handler by signup_mode; nothing else tells the two apart."""
    monkeypatch.setattr(signin_link, "_client", FakeCognito())
    event = federated_event()
    assert open_handler(event, cast(Any, None)) is event
    with pytest.raises(SignInRefused) as refused:
        waitlist_handler(event, cast(Any, None))
    assert str(refused.value) == CLOSED_MESSAGE
    # What the pool itself decides about a password sign-up is not this function's to change.
    password = event | {"triggerSource": "PreSignUp_SignUp"}
    assert waitlist_handler(password, cast(Any, None)) is password


def test_a_password_sign_up_is_left_alone_without_a_cognito_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # While a provider is on, every password sign-up waits for this function: it must not depend on
    # a client it does not use, whose creation costs time in a cold start and can fail.
    def refuse() -> Any:
        raise AssertionError("a password sign-up created the Cognito client")

    monkeypatch.setattr(signin_link, "_cognito", refuse)
    for handler in (open_handler, waitlist_handler):
        for source in ("PreSignUp_SignUp", "PreSignUp_AdminCreateUser"):
            event = federated_event() | {"triggerSource": source}
            assert handler(event, cast(Any, None)) is event


def _logged(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    return [dict(vars(record)) for record in caplog.records if record.name == "phishai"]


def test_an_aws_failure_refuses_the_sign_in_and_logs_no_personal_data(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="phishai")
    with pytest.raises(SignInRefused) as refused:
        _handler(monkeypatch, FakeCognito(fail=True), federated_event())
    assert str(refused.value) == FAILED_MESSAGE
    [record] = _logged(caplog)
    assert record["decision"] == "failed"
    assert record["provider"] == "Google"
    assert record["error_code"] == "TooManyRequestsException"
    assert EMAIL not in str(record)
    assert "1234567890" not in str(record)


def test_decisions_are_logged_without_personal_data(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="phishai")
    _handler(monkeypatch, FakeCognito([native()]), federated_event())
    other = "x@example.com"
    with pytest.raises(SignInRefused):
        _handler(monkeypatch, FakeCognito([native(other)]), federated_event(email=other))
    records = _logged(caplog)
    assert [r["decision"] for r in records] == ["linked", "refused"]
    assert records[1]["reason"] == "PHISHAI_PASSWORD_ACCOUNT_EXISTS"
    assert EMAIL not in str(records)
    assert other not in str(records)


def test_the_client_is_created_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signin_link, "_client", None)
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    first = signin_link._cognito()
    assert first is signin_link._cognito()


def test_the_trigger_makes_only_the_calls_its_role_grants() -> None:
    """infra/signin_link.tf grants cognito-idp:ListUsers and AdminLinkProviderForUser only."""
    tree = ast.parse(Path(signin_link.__file__).read_text())
    calls = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "cognito"
    }
    assert calls == {"list_users", "admin_link_provider_for_user"}
    client = boto3.client("cognito-idp", region_name=REGION)
    assert calls <= set(client.meta.method_to_api_mapping)
