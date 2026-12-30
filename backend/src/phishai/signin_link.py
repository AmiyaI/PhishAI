"""Cognito pre sign-up trigger: decides what a first Google or Apple sign-in becomes.

Cognito invokes this function before it creates a user. For a native sign-up
(PreSignUp_SignUp, PreSignUp_AdminCreateUser) it returns the event unchanged, before anything
else, because while a provider is on every password sign-up waits for it. For the first
sign-in of a Google or Apple identity (PreSignUp_ExternalProvider) it does exactly one of these:

- The provider sent no email address, or did not say it is verified: the sign-in is refused with
  UNVERIFIED_MESSAGE before anything is looked up. An account is never made on such an address.
- No password account has the address: in open mode the event is returned and Cognito creates a
  separate federated user. In waitlist mode it is refused with CLOSED_MESSAGE.
- An account exists and the provider is authoritative for the address: the provider identity
  is linked to that account with AdminLinkProviderForUser, so the person signs in to the
  account they already have, with its `sub` and its progress.
- An account exists and the provider is not authoritative for the address, or the account is not
  in a state to be linked (its password must be reset, say): the sign-in is refused with
  REFUSED_MESSAGE, and the person signs in with their password instead.

A person whose Google or Apple identity already has an account, linked or its own, never comes
here again: Cognito signs them in without a sign-up, in either mode.

The mode is the handler infra/signin_link.tf names, open_handler or waitlist_handler, from the
same signup_mode as the pool and the site. It is not left to the pool's
allow_admin_create_user_only: Cognito's documentation describes it as a setting of the SignUp
operation and does not say what it does to a federated sign-up. It is not an environment
variable either: the deploy roles may not use the key that encrypts one on any function but the
API's (infra/bootstrap/iam.tf, DenyKeyUseOutsideOwnFunctionEnvironment).

Why "authoritative". Google says it is authoritative for an address that ends in @gmail.com,
and that for one that does not and has no `hd` claim "ownership of the third party email account
may have since changed" (Verify the Google ID token on your server side). AWS warns that
AdminLinkProviderForUser "allows a user with an external federated identity to sign in as an
existing user in the user pool", so it must only be used "with external IdPs and provider
attributes that have been trusted by the application owner" (Cognito Developer Guide, Linking
federated users to an existing user profile). A provider's `email_verified` says the address was
verified at some point, not that its owner controls the mailbox today: a Google or Apple account
can be registered on any address the person could read once (a former employer's, an expired
domain). Only a mailbox the provider itself hosts cannot be registered that way, so linking needs
all of:

- `email_verified` is true (Google and Apple send it as a string or a boolean),
- the address is in a domain the provider hosts (AUTHORITATIVE_DOMAINS): gmail.com and
  googlemail.com for Google, icloud.com, me.com and mac.com for Apple,
- the password account is CONFIRMED and its own `email_verified` is true, so it was proved by
  a code sent to that address and nobody can stage an account on someone else's address. A
  federated user is never one, whatever its status: "You can set a password for the
  automatically created federated user profile", which turns its status to CONFIRMED (the same
  page), while its address was only ever vouched for by a provider.

Apple's Hide My Email addresses (privaterelay.appleid.com) are their own identity: they never
match a password account, so such a sign-in always becomes a separate account. An address
whose provider is not authoritative (a Google account on a company or Yahoo address, for
example) never links. Google Workspace domains could be trusted through the ID token's `hd`
claim, which would need a custom attribute in the pool: an owner decision, not made here.

The function logs the decision and the provider only: never the email, the user name or the
provider's subject. It fails closed: any error refuses the sign-in, and nothing is created.
"""

from collections.abc import Iterator, Mapping, Sequence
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

# The site shows its own copy for these codes (TRIGGER_CODES in frontend/src/auth/redirect.ts).
# The text after the code is what someone sees if Cognito shows the message itself.
REFUSED_CODE: Final = "PHISHAI_PASSWORD_ACCOUNT_EXISTS"
REFUSED_MESSAGE: Final = (
    f"{REFUSED_CODE}: This email already has a PhishAI account that signs in with a password."
    " Sign in with your email and password."
)
CLOSED_CODE: Final = "PHISHAI_SIGN_UP_CLOSED"
CLOSED_MESSAGE: Final = f"{CLOSED_CODE}: PhishAI is not taking new accounts right now."
UNVERIFIED_CODE: Final = "PHISHAI_EMAIL_NOT_VERIFIED"
UNVERIFIED_MESSAGE: Final = (
    f"{UNVERIFIED_CODE}: The provider did not confirm this email address."
    " Confirm it there, or use your email and a password."
)
FAILED_CODE: Final = "PHISHAI_SIGN_IN_FAILED"
FAILED_MESSAGE: Final = f"{FAILED_CODE}: Sign in could not be completed. Try again later."

# A synchronous Cognito trigger has 5 seconds; two short attempts fit inside it.
COGNITO_CONFIG: Final = Config(
    connect_timeout=1, read_timeout=2, retries={"max_attempts": 2, "mode": "standard"}
)


# ListUsers may answer a filter over several pages, empty ones included. One address has a
# handful of users at most; more pages than this refuses the sign-in rather than miss an account.
MAX_PAGES: Final = 3

# Not a password account someone can have signed in to: a federated user, or a sign-up whose
# email was never confirmed (anybody can start one on anybody's address).
NOT_PASSWORD_ACCOUNTS: Final = frozenset({"EXTERNAL_PROVIDER", "UNCONFIRMED"})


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


def _users(cognito: CognitoAdmin, pool_id: str, email: str) -> Iterator[Mapping[str, Any]]:
    """Every user of the pool with exactly this email, over all of ListUsers' pages."""
    page: dict[str, Any] = {}
    for _ in range(MAX_PAGES):
        response = cognito.list_users(
            UserPoolId=pool_id,
            Filter=f"email = {_quoted(email)}",
            AttributesToGet=["email_verified"],
            **page,
        )
        yield from cast(Sequence[Mapping[str, Any]], response.get("Users", []))
        token = response.get("PaginationToken")
        if not token:
            return
        page = {"PaginationToken": token}
    raise SignInRefused(FAILED_MESSAGE)


def password_accounts(cognito: CognitoAdmin, pool_id: str, email: str) -> dict[str, bool]:
    """The verified password accounts with this email: user name, and whether it can be linked.

    A person may type capitals in one place and not in the other. The Developer Guide says that
    ListUsers searches ignore case (Searching for user accounts), the API reference says it of
    some attributes only, so the address is looked up as given and in lower case. Only a
    CONFIRMED account can be linked; one in any other state (a password reset asked for by an
    administrator) still counts as existing, so no second account is made beside it.
    """
    accounts: dict[str, bool] = {}
    for candidate in dict.fromkeys([email, email.lower()]):
        for user in _users(cognito, pool_id, candidate):
            attributes = {a.get("Name"): a.get("Value") for a in user.get("Attributes", [])}
            status, name = user.get("UserStatus"), str(user["Username"])
            if status in NOT_PASSWORD_ACCOUNTS or provider_of(name) is not None:
                continue
            if is_true(attributes.get("email_verified")):
                accounts[name] = status == "CONFIRMED"
    return accounts


def decide(cognito: CognitoAdmin, event: Mapping[str, Any], *, new_accounts: bool) -> str:
    """Links a first federated sign-in, refuses it (SignInRefused) or lets Cognito create a user.

    `new_accounts` is false in waitlist mode, where only an account that exists may sign in.

    Returns the decision for the log: "separate" or "linked".
    """
    identity = provider_of(str(event.get("userName", "")))
    if identity is None:
        # Only Google and Apple are configured; anything else is a misconfiguration.
        raise SignInRefused(FAILED_MESSAGE)
    provider, subject = identity
    attributes = cast(Mapping[str, Any], event.get("request", {}).get("userAttributes", {}))
    email = str(attributes.get("email", "")).strip()
    if not email or not is_true(attributes.get("email_verified")):
        raise SignInRefused(UNVERIFIED_MESSAGE)

    accounts = password_accounts(cognito, str(event["userPoolId"]), email)
    if not accounts:
        if not new_accounts:
            raise SignInRefused(CLOSED_MESSAGE)
        return "separate"
    [(account, linkable), *others] = accounts.items()
    if others or not linkable or not provider_is_authoritative(provider, email, attributes):
        raise SignInRefused(REFUSED_MESSAGE)

    cognito.admin_link_provider_for_user(
        UserPoolId=event["userPoolId"],
        DestinationUser={"ProviderName": "Cognito", "ProviderAttributeValue": account},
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


def _handle(event: dict[str, Any], *, new_accounts: bool) -> dict[str, Any]:
    if event.get("triggerSource") != EXTERNAL_PROVIDER_TRIGGER:
        return event
    provider = _provider_label(event)
    try:
        decision = decide(_cognito(), event, new_accounts=new_accounts)
    except SignInRefused as refused:
        logger.info(
            "Federated sign-in refused.",
            # The code alone, which names the reason and nobody.
            extra={
                "decision": "refused",
                "reason": str(refused).partition(":")[0],
                "provider": provider,
            },
        )
        raise refused from None
    except Exception as error:  # noqa: BLE001 - every failure refuses the sign-in (fail closed)
        logger.error(
            "Federated sign-in failed.",
            extra={"decision": "failed", "provider": provider, **error_fields(error)},
        )
        raise SignInRefused(FAILED_MESSAGE) from None
    logger.info("Federated sign-in decided.", extra={"decision": decision, "provider": provider})
    return event


def open_handler(event: dict[str, Any], _context: LambdaContext) -> dict[str, Any]:
    """The trigger where signup_mode is open: a new person gets an account of their own."""
    return _handle(event, new_accounts=True)


def waitlist_handler(event: dict[str, Any], _context: LambdaContext) -> dict[str, Any]:
    """The trigger where signup_mode is waitlist: no new account, whatever the pool allows."""
    return _handle(event, new_accounts=False)
