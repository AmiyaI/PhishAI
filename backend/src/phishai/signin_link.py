"""Cognito pre sign-up trigger: decides what a first Google or Apple sign-in becomes.

Cognito invokes this function before it creates a user. For a native sign-up
(PreSignUp_SignUp, PreSignUp_AdminCreateUser) it returns the event unchanged. For the first
sign-in of a Google or Apple identity (PreSignUp_ExternalProvider) it looks for an existing
password account with the same email and then does exactly one of these:

- No such account: the event is returned and Cognito creates a separate federated user.
- An account exists and the provider is authoritative for the address: the provider identity
  is linked to that account with AdminLinkProviderForUser, so the person signs in to the
  account they already have, with its `sub` and its progress.
- An account exists and the provider is not authoritative for the address: the sign-in is
  refused with REFUSED_MESSAGE, and the person signs in with their password instead.

Why "authoritative". AWS warns that AdminLinkProviderForUser "allows a user with an external
federated identity to sign in as an existing user in the user pool", so it must only be used
"with external IdPs and provider attributes that have been trusted by the application owner"
(Cognito Developer Guide, Linking federated users to an existing user profile). A provider's
`email_verified` says the address was verified at some point, not that its owner controls the
mailbox today: a Google or Apple account can be registered on any address the person could
read once (a former employer's, an expired domain). Only a mailbox the provider itself hosts
cannot be registered that way, so linking needs all of:

- `email_verified` is true (Google and Apple send it as a string or a boolean),
- the address is in a domain the provider hosts (AUTHORITATIVE_DOMAINS): gmail.com and
  googlemail.com for Google, icloud.com, me.com and mac.com for Apple,
- the password account is CONFIRMED and its own `email_verified` is true, so it was proved by
  a code sent to that address and nobody can stage an account on someone else's address.

Apple's Hide My Email addresses (privaterelay.appleid.com) are their own identity: they never
match a password account, so such a sign-in always becomes a separate account. An address
whose provider is not authoritative (a Google account on a company or Yahoo address, for
example) never links. Google Workspace domains could be trusted through the ID token's `hd`
claim, which would need a custom attribute in the pool: an owner decision, not made here.

The function logs the decision and the provider only: never the email, the user name or the
provider's subject. It fails closed: any error refuses the sign-in, and nothing is created.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Final, Protocol, cast

import boto3
from aws_lambda_powertools.utilities.typing import LambdaContext
from botocore.config import Config

from phishai.observability import error_fields, logger

EXTERNAL_PROVIDER_TRIGGER: Final = "PreSignUp_ExternalProvider"

# Cognito names a federated user "<provider name>_<provider subject>". The provider names are
# the ones infra/cognito.tf creates; the prefix is compared without case.
PROVIDERS: Final = {"google": "Google", "signinwithapple": "SignInWithApple"}

AUTHORITATIVE_DOMAINS: Final[Mapping[str, frozenset[str]]] = {
    "Google": frozenset({"gmail.com", "googlemail.com"}),
    "SignInWithApple": frozenset({"icloud.com", "me.com", "mac.com"}),
}

# The site shows its own copy for these codes (frontend/src/auth/redirectErrors.ts). The text
# after the code is what someone sees if Cognito shows the message itself.
REFUSED_CODE: Final = "PHISHAI_PASSWORD_ACCOUNT_EXISTS"
REFUSED_MESSAGE: Final = (
    f"{REFUSED_CODE}: This email already has a PhishAI account that signs in with a password."
    " Sign in with your email and password."
)
FAILED_CODE: Final = "PHISHAI_SIGN_IN_FAILED"
FAILED_MESSAGE: Final = f"{FAILED_CODE}: Sign in could not be completed. Try again later."

# A synchronous Cognito trigger has 5 seconds; two short attempts fit inside it.
COGNITO_CONFIG: Final = Config(
    connect_timeout=1, read_timeout=2, retries={"max_attempts": 2, "mode": "standard"}
)


class CognitoAdmin(Protocol):
    """The two calls this function makes, as boto3's cognito-idp client provides them."""

    def list_users(self, **kwargs: Any) -> Mapping[str, Any]: ...

    def admin_link_provider_for_user(self, **kwargs: Any) -> Mapping[str, Any]: ...


class SignInRefused(Exception):  # noqa: N818 - the name says what Cognito shows the person
    """Raised to refuse a sign-in. Cognito puts the message in the redirect's error_description."""


def is_true(value: object) -> bool:
    """Google and Apple send booleans as true or as the string "true"; anything else is false."""
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def provider_of(user_name: str) -> tuple[str, str] | None:
    """The Cognito provider name and the provider's subject, from a federated user name."""
    prefix, separator, subject = user_name.partition("_")
    provider = PROVIDERS.get(prefix.lower())
    if not separator or not subject or provider is None:
        return None
    return provider, subject


def domain_of(email: str) -> str:
    return email.rpartition("@")[2].lower()


def provider_is_authoritative(provider: str, email: str, attributes: Mapping[str, Any]) -> bool:
    return is_true(attributes.get("email_verified")) and domain_of(email) in (
        AUTHORITATIVE_DOMAINS.get(provider, frozenset())
    )


def _quoted(email: str) -> str:
    """The email as a ListUsers filter value. Refuses characters the filter cannot carry."""
    if '"' in email or "\\" in email or not email.isprintable():
        raise SignInRefused(FAILED_MESSAGE)
    return f'"{email}"'


def password_accounts(cognito: CognitoAdmin, pool_id: str, email: str) -> list[str]:
    """User names of the confirmed, verified password accounts with this email.

    Cognito compares the filter value exactly, and a person may have typed capitals when they
    signed up, so the address is looked up as given and in lower case. Federated users
    (EXTERNAL_PROVIDER) and accounts that never confirmed their email are not candidates.
    """
    names: set[str] = set()
    for candidate in dict.fromkeys([email, email.lower()]):
        response = cognito.list_users(
            UserPoolId=pool_id,
            Filter=f"email = {_quoted(candidate)}",
            AttributesToGet=["email_verified"],
            Limit=10,
        )
        users = cast(Sequence[Mapping[str, Any]], response.get("Users", []))
        for user in users:
            attributes = {a.get("Name"): a.get("Value") for a in user.get("Attributes", [])}
            if user.get("UserStatus") == "CONFIRMED" and is_true(attributes.get("email_verified")):
                names.add(str(user["Username"]))
    return sorted(names)


def decide(cognito: CognitoAdmin, event: Mapping[str, Any]) -> str:
    """Links, refuses (raises SignInRefused) or lets Cognito create a separate user.

    Returns the decision for the log: "native", "separate" or "linked".
    """
    if event.get("triggerSource") != EXTERNAL_PROVIDER_TRIGGER:
        return "native"
    identity = provider_of(str(event.get("userName", "")))
    if identity is None:
        # Only Google and Apple are configured; anything else is a misconfiguration.
        raise SignInRefused(FAILED_MESSAGE)
    provider, subject = identity
    attributes = cast(Mapping[str, Any], event.get("request", {}).get("userAttributes", {}))
    email = str(attributes.get("email", "")).strip()
    if not email:
        return "separate"

    accounts = password_accounts(cognito, str(event["userPoolId"]), email)
    if not accounts:
        return "separate"
    if len(accounts) > 1 or not provider_is_authoritative(provider, email, attributes):
        raise SignInRefused(REFUSED_MESSAGE)

    cognito.admin_link_provider_for_user(
        UserPoolId=event["userPoolId"],
        DestinationUser={"ProviderName": "Cognito", "ProviderAttributeValue": accounts[0]},
        SourceUser={
            "ProviderName": provider,
            "ProviderAttributeName": "Cognito_Subject",
            "ProviderAttributeValue": subject,
        },
    )
    return "linked"


def _provider_label(event: Mapping[str, Any]) -> str:
    identity = provider_of(str(event.get("userName", "")))
    return identity[0] if identity else "none"


_client: CognitoAdmin | None = None


def _cognito() -> CognitoAdmin:
    global _client  # noqa: PLW0603 - one client per execution environment
    if _client is None:
        _client = cast(CognitoAdmin, boto3.client("cognito-idp", config=COGNITO_CONFIG))
    return _client


def lambda_handler(event: dict[str, Any], _context: LambdaContext) -> dict[str, Any]:
    provider = _provider_label(event)
    try:
        decision = decide(_cognito(), event)
    except SignInRefused as refused:
        logger.info(
            "Federated sign-in refused.", extra={"decision": "refused", "provider": provider}
        )
        raise refused from None
    except Exception as error:  # noqa: BLE001 - every failure refuses the sign-in (fail closed)
        logger.error(
            "Federated sign-in failed.",
            extra={"decision": "failed", "provider": provider, **error_fields(error)},
        )
        raise SignInRefused(FAILED_MESSAGE) from None
    if decision != "native":
        logger.info(
            "Federated sign-in decided.", extra={"decision": decision, "provider": provider}
        )
    return event
