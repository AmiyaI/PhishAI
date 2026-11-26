"""Whether a scenario reads as a finished, coherent message: the exact rules. Pure logic.

The rules in phishai.domain.generation hold a scenario to its plan and its company: the
right hosts, the planned ask, quoted evidence. These hold it to what a learner notices on
reading it (docs/architecture.md, Generated scenarios, "Finished messages"). Each property
is decided by the one mechanism that can decide it exactly:

- Structural facts of the text are read here: a template leftover ({first_name}, [Date]),
  and a date field (a labelled line whose label names a point in time) holding only a
  relative offset ("Check-in: in 10 days"), which reads as a field never filled in. A
  window or an estimate is finished ("Delivery estimate: within 3 days"), and so is a
  relative time in a sentence ("Your order ships in 3 days.").
- Red flags: each category is listed once; a domain category quotes its host (the hosts
  are read by the one parser); a request category points at a request the message makes.
- Requests are never read from the prose. The generator declares every request its message
  makes (ScenarioStructure.requests), and the publish review reads them again on its own
  (ScenarioReview.requests); the rules below apply to those fields: a genuine message never
  asks for a secret to be said on the call or sent back to the sender, each request quotes
  the message, and each request flag points at a request of its kind.
- The explanation's verdict is never read either: its first sentence is written by code
  from the answer (verdict_sentence), so it cannot state the wrong one.

What needs reading (one coherent story, an offer too good to be true, urgency, tone, a
reason that contradicts the verdict, a reference to something absent) is the publish
review's (phishai.domain.review): keyword rules for those both missed real cases and refused
good text, so there are none.

Each check returns the rule broken as (code, reason for the model), or None; the caller
raises it (generation.GenerationRejectedError), so a generated scenario that breaks one is
sent back once with the reason, and a stored one is withdrawn by the owner's revalidation.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from types import MappingProxyType

from phishai.domain.models import (
    DISCLOSING_ACTIONS,
    SECRET_TARGETS,
    Content,
    EmailContent,
    IndicatorCategory,
    MessageRequest,
    RedFlag,
    RequestAction,
    RequestTarget,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
    evidence_in_content,
    quotes_overlap,
)

type Problem = tuple[str, str]

_I = IndicatorCategory
_A = RequestAction
_T = RequestTarget


def _plain(text: str) -> str:
    """NFKC, with typographic apostrophes and dashes as ASCII, so the patterns match."""
    return unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY)


_TYPOGRAPHY = str.maketrans(
    {
        chr(0x2019): "'",
        chr(0x2018): "'",
        chr(0x2010): "-",
        chr(0x2011): "-",
        chr(0x2013): "-",
        chr(0x2014): "-",
    }
)


def reading_text(content: Content) -> list[str]:
    """The fields a learner reads as prose, each on its own: an email's subject, body and
    link text, a call's transcript, a page's title, notice and button."""
    match content:
        case EmailContent():
            fields = [content.subject, content.body, content.link_text]
        case VoiceContent():
            fields = [content.transcript]
        case WebContent():
            fields = [content.page_title, content.notice, content.submit_label]
    return [_plain(f) for f in fields if f]


# Template leftovers a finished message never shows: a token of a template language, or a
# bracketed slot named for what was to be filled in.
_PLACEHOLDER = re.compile(
    "|".join(
        (
            r"\{\{[^{}]*\}\}",
            r"\$\{[^{}]*\}",
            r"\{\s*[A-Za-z_][\w ]{0,30}\}",
            r"%[A-Z][A-Z_]{2,}%",
            r"(?i:\[\s*(?:insert|enter|add|your|first|last|full|customer|recipient|user|company|"
            r"date|time|day|amount|name|number|address|link|url|phone|placeholder|tbd|todo|xx+)"
            r"\b[^\]\n]{0,40}\])",
            r"\[[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\]",
            r"(?i:<\s*(?:first[ _]?name|last[ _]?name|name|date|time|amount|link|url|company|"
            r"address|number|phone)\s*>)",
            r"(?i:\blorem ipsum\b)",
            r"\b(?:TODO|TBD|PLACEHOLDER|XXX+)\b",
        )
    )
)

# Date fields. The product rule, once: a point in time given as a relative offset ("in 10
# days") as the whole value of a field that holds a date reads as a template never filled in;
# a window ("within 3 days") is a finished value in any field, and so is any relative time in
# a sentence ("Your order ships in 3 days."). A labelled line ("Check-in: ...") is a field,
# and its label says what it holds: a label that names a point in time (a date, a check-in,
# an appointment, a due date, when something starts, ends or renews) holds a date, unless it
# says it is an estimate or a window. The value is the rest of the line, or the next line
# when the label ends its own; counts are digits or number words.
_DATE_LABEL_WORDS = frozenset(
    {
        "date", "day", "check-in", "checkin", "check-out", "checkout", "appointment", "due",
        "deadline", "expires", "expiry", "expiration", "departure", "departs", "arrival",
        "pickup", "pick-up", "drop-off", "dropoff", "starts", "start", "ends", "end", "renews",
        "renewal", "scheduled", "when", "reservation", "booking", "visit", "flight",
    }
)  # fmt: skip
_ESTIMATE_LABEL_WORDS = frozenset(
    {"estimate", "estimated", "eta", "window", "expected", "approximately", "approx", "typical"}
)
_UNITS = r"(?:business\s+|working\s+)?(?:minutes?|hours?|days?|nights?|weeks?|months?|years?)"
_ONES = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    "fifteen|sixteen|seventeen|eighteen|nineteen"
)
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_COUNT = (
    rf"(?:\d+|(?:{_TENS})(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|{_ONES}|"
    r"a|an|a few|a couple(?: of)?|several)"
)
# A point in time given as an offset: "in 10 days", "10 days from now", a bare "10 days".
# A window ("within 3 days") is a finished value in any field, so it is not one.
_OFFSET = re.compile(
    rf"(?:(?:in|after|about|around|approximately)\s+)?{_COUNT}\s+{_UNITS}"
    r"(?:\s+(?:from now|from today|later|away))?"
    r"(?:,?\s+(?:at|by|from)\s+[\w: .]{1,12})?[.!]?",
    re.IGNORECASE,
)
_LABELLED = re.compile(r"^[ \t]*([^\W\d][\w /&'().-]{0,40}?)[ \t]*:[ \t]*(.*)$", re.MULTILINE)
_MAX_LABEL_WORDS = 5


def _label_words(label: str) -> list[str]:
    return [w.strip("().'&/").casefold() for w in re.split(r"[\s/]+", label) if w]


def _is_date_label(label: str) -> bool:
    words = _label_words(label)
    if not words or len(words) > _MAX_LABEL_WORDS:
        return False
    return bool(set(words) & _DATE_LABEL_WORDS) and not set(words) & _ESTIMATE_LABEL_WORDS


def _labelled_values(text: str) -> Iterable[tuple[str, str]]:
    """Each labelled line's label and value; a value on the line after its label counts."""
    for found in _LABELLED.finditer(text):
        value = found.group(2).strip()
        if not value:
            rest = text[found.end() :].lstrip("\n")
            value = rest.split("\n", 1)[0].strip() if rest else ""
        yield found.group(1), value


def unfilled_content(content: Content) -> Problem | None:
    """Template leftovers, and a date field whose value is only a relative offset."""
    for text in reading_text(content):
        found = _PLACEHOLDER.search(text)
        if found is not None:
            return (
                "unfilled_placeholder",
                f"{found.group(0)!r} is a template placeholder; write the finished message",
            )
        for label, value in _labelled_values(text):
            if _is_date_label(label) and _OFFSET.fullmatch(value):
                return (
                    "relative_field_value",
                    f"'{label}: {value}' reads as a date field never filled in: say when in a "
                    "sentence (such as: your appointment is in 3 days at 2 pm), not as the "
                    "value of a date field",
                )
    return None


# Red flags.

# What a request category is about: the request a flag of it must point at. A category the
# contract adds later (IndicatorCategory is an open enum) has no entry until one is written,
# so it is not held to one.
REQUEST_FITS: Mapping[IndicatorCategory, frozenset[RequestAction | RequestTarget]] = (
    MappingProxyType(
        {
            _I.CREDENTIAL_REQUEST: frozenset({_T.PASSWORD}),
            _I.CODE_REQUEST: frozenset({_T.ONE_TIME_CODE}),
            _I.PAYMENT_OR_GIFT_CARD_REQUEST: frozenset({_T.MONEY, _T.CARD_DETAILS}),
            _I.MONEY_TRANSFER_REQUEST: frozenset({_A.PAY_OR_TRANSFER, _T.MONEY}),
            _I.PERSONAL_INFORMATION_REQUEST: frozenset(
                {_T.IDENTITY_DETAILS, _T.CONTACT_DETAILS, _T.BANK_DETAILS, _T.CARD_DETAILS}
            ),
            _I.REMOTE_ACCESS_REQUEST: frozenset({_A.INSTALL_OR_ALLOW, _T.DEVICE}),
            _I.CALLBACK_REQUEST: frozenset({_A.CALL_NUMBER}),
            _I.UNEXPECTED_ATTACHMENT: frozenset({_A.OPEN_ATTACHMENT}),
            _I.SECRECY_REQUEST: frozenset({_A.KEEP_SECRET}),
        }
    )
)


def fits(request: MessageRequest, category: IndicatorCategory) -> bool:
    """The request is one a flag of this request category is about."""
    wanted = REQUEST_FITS.get(category, frozenset())
    return request.action in wanted or request.target in wanted


def _quoted_hosts_ok(evidence: str, names: Iterable[str]) -> bool:
    low = evidence.casefold()
    return any(n.casefold() in low for n in names if n)


def flag_problem(
    red_flags: Sequence[RedFlag],
    *,
    links: Sequence[str],
    imitations: Sequence[str],
    sender_domain: str | None,
    foreign: Sequence[str],
    link_text: str | None,
) -> Problem | None:
    """Each category once, and each domain category's evidence quoting its host. The hosts
    are as generation reads them: `links` the link and site hosts (as written and as the
    browser shows them), `imitations` the hosts that imitate the company, `sender_domain` an
    email's sender domain, `foreign` every host not the company's."""
    seen: set[IndicatorCategory] = set()
    for flag in red_flags:
        if flag.category in seen:
            return (
                "duplicate_flag",
                f"{flag.category.value} is listed twice: list each category once, with the "
                "one quote that shows it best",
            )
        seen.add(flag.category)
    for flag in red_flags:
        evidence = _plain(flag.evidence)
        match flag.category:
            case _I.LOOKALIKE_DOMAIN:
                shown = _quoted_hosts_ok(evidence, imitations)
            case _I.SUSPICIOUS_LINK:
                label = _plain(link_text).casefold() if link_text else ""
                shown = bool(label) and evidence.casefold() in label
                shown = shown or _quoted_hosts_ok(evidence, links)
            case _I.SENDER_MISMATCH:
                shown = _quoted_hosts_ok(evidence, [sender_domain] if sender_domain else foreign)
            case _:
                continue
        if not shown:
            return (
                "flag_unsupported",
                f"the {flag.category.value} evidence {flag.evidence!r} does not quote the host "
                "it is about: quote the host, or leave the category out",
            )
    return None


# Requests.


def request_problem(
    requests: Sequence[MessageRequest],
    content: Content,
    verdict: Verdict,
    red_flags: Sequence[RedFlag],
    *,
    reader: str = "the requests",
    linked: bool = True,
) -> Problem | None:
    """The exact rules over the requests a message makes (declared by the generator, or
    read by the publish review: `reader` names which, for the reason):

    - each request quotes the message;
    - a genuine message never asks for a secret (a code, password, card or bank details) to
      be said on the call or sent back to the sender; typing it on the company's own page
      is the genuine flow and is allowed, and a warning ("never share this code") is not a
      request at all;
    - each red flag of a request category points at a request of its kind: its evidence and
      the request's share words in one field (a credential_request flag quoting "No password
      is required." points at no request for a password). `linked` False asks only that a
      request of the kind exists: the publish review quotes on its own, so its quote of a
      request need not be the words a stored flag chose."""
    for request in requests:
        if not evidence_in_content(request.evidence, content):
            return (
                "request_not_quoted",
                f"{reader} quote {request.evidence!r}, which is not in the message: copy each "
                "request's words exactly from one field",
            )
    if verdict is Verdict.LEGITIMATE:
        for request in requests:
            if request.action in DISCLOSING_ACTIONS and request.target in SECRET_TARGETS:
                return (
                    "genuine_secret_ask",
                    f"a genuine message never asks for a {request.target.value.replace('_', ' ')}"
                    f" to be given to the sender, but {request.evidence!r} does; it may read a "
                    "code out, say where to type it on the company's own page, and say never "
                    "to share it",
                )
    for flag in red_flags:
        if flag.category not in REQUEST_FITS:
            continue
        if not any(
            fits(r, flag.category)
            and (not linked or quotes_overlap(flag.evidence, r.evidence, content))
            for r in requests
        ):
            return (
                "flag_request_unsupported",
                f"the {flag.category.value} evidence {flag.evidence!r} is not one of {reader} "
                f"of that kind: quote the words of the request it is about, and list that "
                "request in requests",
            )
    return None


# The explanation's first sentence, written by code from the answer.

_NOUNS: Mapping[ScenarioType, str] = MappingProxyType(
    {ScenarioType.EMAIL: "email", ScenarioType.VOICE: "call", ScenarioType.WEB: "page"}
)


def verdict_sentence(channel: ScenarioType, verdict: Verdict) -> str:
    """The sentence an explanation starts with: "This call is phishing." It is written
    here, never by the model, so an explanation never states the wrong verdict."""
    said = "phishing" if verdict is Verdict.PHISHING else "genuine"
    return f"This {_NOUNS[channel]} is {said}."


def explanation_of(channel: ScenarioType, verdict: Verdict, reasons: str) -> str:
    """The stored explanation: the verdict sentence, then the model's reasons."""
    return f"{verdict_sentence(channel, verdict)} {reasons.strip()}"


def stated_verdict(explanation: str) -> Verdict | None:
    """The verdict an explanation's code-written first sentence states, or None for an
    explanation written before the verdict sentence was."""
    for channel in ScenarioType:
        for verdict in Verdict:
            if explanation.startswith(verdict_sentence(channel, verdict)):
                return verdict
    return None
