"""What a company itself says about phone calls that claim to be from it.

Some companies say plainly that they never phone about something: Google never calls
about account security, Coinbase never calls at all, Spotify offers no support by phone.
A call claiming to be from such a company about that is phishing for the real-world
reason, and the company's own words are the lesson. So:

- a company with a statement may be the subject of a phishing call even when it has no
  genuine call to balance it (phishai.domain.generation, NEVER_CALLS_SHARE), and
- every phishing call the statement speaks to carries it into the scenario's explanation
  (GenerationPlan.teaching_point), quoted exactly.

Each statement is the company's own sentence, short and verbatim, on its own help or
policy page (or its parent's), opened and read on 2026-11-24 for United States customers,
in a browser where a site refuses automated reading. `families` are the kinds of call it
speaks to: a statement about account security says nothing about a prize call. It never
covers a call the learner placed (Pretext.learner_calls): the company did not call them. A
statement about unsolicited calls (`unsolicited_only`) says nothing about a call that
presents as the company answering the learner's own request (Pretext.follows_request): a
company that calls back about a case may make that call. A statement that the company
never calls at all (`never_calls`) also keeps every genuine call the company would start
away from it (phishai.domain.pretexts), so no round shows the company calling.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.pretext_model import Channel, Family, Pretext

__all__ = ["CALL_STATEMENTS", "CallStatement", "says_never_calls", "statement_for"]

# Long enough to say something, short enough to quote whole in a two to four sentence
# explanation.
MAX_QUOTE_CHARS = 140


@dataclass(frozen=True, slots=True)
class CallStatement:
    quote: str  # the company's own words, verbatim
    source: str  # the page they are on
    families: frozenset[Family]  # the kinds of call they speak to
    # The words are about unsolicited calls, so not about a call that follows the
    # learner's own request (Pretext.follows_request).
    unsolicited_only: bool = False
    # The words say the company never phones at all: no genuine call it starts is planned.
    never_calls: bool = False


_ACCOUNT = frozenset({Family.ACCOUNT_SECURITY, Family.ONE_TIME_CODE, Family.ACCOUNT_RECOVERY})
# Every call about the customer's own account, payments or support: not a recruiter's or a
# prize call, which a company's support statement does not speak to.
_ANY_ACCOUNT_CALL = frozenset(Family) - {Family.JOB_OFFER, Family.PRIZE_OR_REWARD}

CALL_STATEMENTS: Mapping[str, CallStatement] = MappingProxyType(
    {
        "google": CallStatement(
            "Google will never call you about your account security.",
            "https://support.google.com/faqs/answer/17170932",
            _ACCOUNT,
        ),
        "coinbase": CallStatement(
            "Coinbase will never call you.",
            "https://www.coinbase.com/blog/how-to-spot-and-stop-customer-support-scams",
            _ANY_ACCOUNT_CALL,
            never_calls=True,
        ),
        "spotify": CallStatement(
            "We currently don't offer support by phone.",
            "https://support.spotify.com/us/article/contact-us/",
            _ANY_ACCOUNT_CALL,
        ),
        "microsoft": CallStatement(
            "Microsoft does not make unsolicited calls to offer technical support or ask for "
            "personal or financial information.",
            "https://support.microsoft.com/en-us/support/protect-yourself-from-online-scams-and-attacks",
            _ANY_ACCOUNT_CALL,
            unsolicited_only=True,
        ),
        "amazon": CallStatement(
            "Amazon will never contact you first to ask you for your password, verification "
            "passcodes, or security question.",
            "https://www.amazon.com/gp/help/customer/display.html?nodeId=G9MX9LXNWXFKMJYU",
            _ACCOUNT,
        ),
        "venmo": CallStatement(
            "NEVER provide the verification code sent to your phone to anyone.",
            "https://help.venmo.com/cs/articles/common-scams-on-venmo-vhel167",
            frozenset({Family.ONE_TIME_CODE}),
        ),
        "apple": CallStatement(
            "If you get an unsolicited or suspicious phone call from someone claiming to be "
            "from Apple or Apple Support, just hang up.",
            "https://support.apple.com/en-us/102568",
            _ANY_ACCOUNT_CALL,
            unsolicited_only=True,
        ),
    }
)


def statement_for(org_id: str, pretext: Pretext) -> CallStatement | None:
    """The company's own words that speak to this phishing call, if any: a call the
    company would have started, of a kind its statement covers, and for words about
    unsolicited calls, one that does not present as answering the learner's request."""
    statement = CALL_STATEMENTS.get(org_id)
    if (
        statement is None
        or pretext.learner_calls
        or pretext.channel is not Channel.VOICE
        or pretext.family not in statement.families
        or (statement.unsolicited_only and pretext.follows_request)
    ):
        return None
    return statement


def says_never_calls(org_id: str) -> bool:
    """The company's own words say it never phones at all (CallStatement.never_calls)."""
    statement = CALL_STATEMENTS.get(org_id)
    return statement is not None and statement.never_calls


def _check() -> None:
    for org_id, statement in CALL_STATEMENTS.items():
        if org_id not in ORGANIZATIONS_BY_ID:
            raise ValueError(f"{org_id} is not in ORGANIZATIONS")
        if not statement.source.startswith("https://") or not statement.families:
            raise ValueError(f"{org_id}: a statement names its page and what it covers")
        if not 0 < len(statement.quote) <= MAX_QUOTE_CHARS or '"' in statement.quote:
            raise ValueError(f"{org_id}: a statement is one short sentence, quotable whole")


_check()
