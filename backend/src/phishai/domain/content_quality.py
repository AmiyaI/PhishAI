"""Whether a scenario reads as a finished message: the exact rules. Pure logic.

The rules in phishai.domain.generation hold a scenario to its plan and its company: the
right hosts, the planned ask, quoted evidence. These hold it to what a learner sees on
reading it (docs/architecture.md, Generated scenarios, "Finished messages"), and only where
the property is a fact of the text's structure, decided exactly, never by reading prose for
its meaning:

- a template leftover ({first_name}, [Customer Name], <name>, [ORDER_ID]);
- a date field (a labelled line whose label names a point in time) holding only a relative
  offset ("Check-in: in 10 days"), which reads as a field never filled in. A window or an
  estimate is finished ("Delivery estimate: within 3 days"), and so is any relative time in
  a sentence ("Your order ships in 3 days.", "URGENT: within 24 hours your account ...");
- each red flag category listed once;
- a domain flag (lookalike_domain, suspicious_link, sender_mismatch) quoting the host it is
  about (the hosts are read by the one parser, phishai.domain.analyzer.urls).

What needs reading for meaning (whether a genuine message asks for a secret, whether the
explanation contradicts the verdict, whether a quote shows urgency, one coherent story, a
reference to something absent) is not decided here: a keyword rule for those both misses
real cases and refuses good text.

Each check returns the rule broken as (code, reason for the model), or None; the caller
raises it (generation.GenerationRejectedError), so a generated scenario that breaks one is
sent back once with the reason, and a stored one is withdrawn by the owner's revalidation.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence

from phishai.domain.models import (
    Content,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    VoiceContent,
    WebContent,
)

type Problem = tuple[str, str]

_I = IndicatorCategory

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


def _plain(text: str) -> str:
    """NFKC, with typographic apostrophes and dashes as ASCII, so the patterns match."""
    return unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY)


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
# slot named for what was to be filled in. Each alternative is a shape no finished message
# has; a masked number ("XXXX-1234"), a "TBD" or a key name in brackets is not one of them.
_PLACEHOLDER = re.compile(
    "|".join(
        (
            r"\{\{[^{}]*\}\}",
            r"\$\{[^{}]*\}",
            r"\{\s*[A-Za-z_][\w ]{0,30}\}",
            r"%[A-Z][A-Z_]{2,}%",
            r"(?i:\[\s*(?:insert|your|first|last|full|customer|recipient|user|company|"
            r"date|time|amount|name|number|address|link|url|phone|placeholder)"
            r"\b[^\]\n]{0,40}\])",
            r"\[[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\]",
            r"(?i:<\s*(?:first[ _]?name|last[ _]?name|full[ _]?name|name|date|time|amount|"
            r"link|url|company|address|number|phone)\s*>)",
            r"(?i:\blorem ipsum\b)",
            r"\b(?:TODO|PLACEHOLDER)\b",
        )
    )
)

# Date fields. The product rule, once: a point in time given as a relative offset ("in 10
# days") as the whole value of a field that holds a date reads as a template never filled
# in; a window ("within 3 days") is a finished value in any field, and so is any relative
# time in a sentence. A labelled line ("Check-in: ...") is a field, and its label says what
# it holds: a label that names a point in time (a date, a check-in, an appointment, a due
# date, when something starts, ends or renews) holds a date, unless it says it is an
# estimate or a window. The value is the rest of the line, or the next non-empty line when
# the label ends its own; counts are digits or number words.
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
# A point in time given as an offset, and nothing else: "in 10 days", "10 days from now",
# "in 3 days at 2:00 PM". A window ("within 3 days") is not one.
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
    words = set(_label_words(label))
    if not words or len(_label_words(label)) > _MAX_LABEL_WORDS:
        return False
    return bool(words & _DATE_LABEL_WORDS) and not words & _ESTIMATE_LABEL_WORDS


def _labelled_values(text: str) -> Iterable[tuple[str, str]]:
    """Each labelled line's label and value; a value on the next non-empty line after a
    label that ends its own line counts as that label's."""
    for found in _LABELLED.finditer(text):
        value = found.group(2).strip()
        if not value:
            rest = text[found.end() :].lstrip("\n")
            value = rest.split("\n", 1)[0].strip() if rest else ""
        yield found.group(1), value


def unfilled_content(content: Content) -> Problem | None:
    """A template leftover, or a date field whose whole value is a relative offset."""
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
                    "value of a labelled line",
                )
    return None


def _quotes_a_host(evidence: str, hosts: Iterable[str]) -> bool:
    low = evidence.casefold()
    return any(h.casefold() in low for h in hosts if h)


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
    are as generation reads them, each as the browser resolves it, as it shows it and its
    registrable domain: `links` the link and site hosts, `imitations` the hosts that
    imitate the company, `sender_domain` an email's sender domain, `foreign` every host not
    the company's. A suspicious_link flag may quote the link's text instead (what the
    learner is pushed to click)."""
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
                shown = _quotes_a_host(evidence, imitations)
            case _I.SUSPICIOUS_LINK:
                label = _plain(link_text).casefold() if link_text else ""
                shown = (bool(label) and evidence.casefold() in label) or _quotes_a_host(
                    evidence, links
                )
            case _I.SENDER_MISMATCH:
                shown = _quotes_a_host(evidence, [sender_domain] if sender_domain else foreign)
            case _:
                continue
        if not shown:
            return (
                "flag_unsupported",
                f"the {flag.category.value} evidence {flag.evidence!r} does not quote the host "
                "it is about: quote the host, or leave the category out",
            )
    return None
