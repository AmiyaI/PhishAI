"""Whether a scenario reads as a finished message: the exact rules. Pure logic.

The rules in phishai.domain.generation hold a scenario to its plan and its company: the
right hosts, the planned ask, quoted evidence. These hold it to what a learner sees on
reading it (docs/architecture.md, Generated scenarios, "Finished messages"), and only where
the property is a fact of the text's structure, decided exactly, never by reading prose for
its meaning. A rule here withdraws a stored item, so it refuses only what is certainly a
flaw; a text a careful writer could have meant passes:

- an unfilled template slot where the message itself needs content: anywhere in a short
  visible field (a sender's or caller's name, a subject, a page title, a form label, a
  button), and in prose only as a greeting's name, a signature or introduction, a whole
  line or a labelled line's whole value ("Hi {first_name},", "[Your Name]", "Order:
  [ORDER_ID]"). Brackets and braces that are finished content pass ("Open [Date and time]
  in Settings", "the template variable is {name}"), and so does a slot a red flag quotes,
  which the scenario shows on purpose;
- a point-in-time field (a check-in, an appointment, a date, a departure) holding only a
  relative offset ("Check-in: in 10 days"), which reads as a field never filled in. A
  deadline or countdown ("Expires: in 24 hours", "Payment due: in 5 days") is finished, and
  in phishing a deliberate pressure cue; so is a window, an estimate or any relative time
  in a sentence;
- the same words flagged twice under one category (two different quotes may share one: a
  page that asks for a password and a recovery phrase shows two credential asks);
- a domain flag (lookalike_domain, suspicious_link, sender_mismatch) quoting the host it is
  about, as the browser resolves it, as it shows it, or its registrable domain;
- an explanation that speaks of "the learner" instead of to them, or names one of the
  plan's drawn people the message never mentions;
- in a call the learner placed, an opening that presents the call as one the company
  placed ("I'm calling", "this is Ben calling from UPS").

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
from collections.abc import Iterable, Iterator, Sequence

from phishai.domain.models import (
    Content,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    VoiceContent,
    WebContent,
)
from phishai.domain.organizations import ORGANIZATIONS
from phishai.domain.pretexts import GIVEN_NAMES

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


def visible_fields(content: Content) -> list[tuple[str, bool]]:
    """Every field a learner sees, each on its own, with whether it is prose: an email's
    sender name, subject, link text and body; a call's caller name and transcript; a page's
    title, brand, each form label, button and notice."""
    match content:
        case EmailContent():
            fields = [
                (content.from_name, False),
                (content.subject, False),
                (content.link_text, False),
                (content.body, True),
            ]
        case VoiceContent():
            fields = [(content.claimed_identity, False), (content.transcript, True)]
        case WebContent():
            fields = [
                (content.page_title, False),
                (content.brand_name, False),
                *((label, False) for label in content.form_fields),
                (content.submit_label, False),
                (content.notice, True),
            ]
    return [(_plain(f), prose) for f, prose in fields if f]


# Template slots: a token of a template language, or a bracket naming exactly what was to
# be filled in. Each is a shape a finished field never has where content stands; a masked
# number ("XXXX-1234"), a "TBD", a key name ("[Enter]") or a settings label ("[Date and
# time]") is not one of them.
_SLOT_NAMES = (
    r"(?:(?:your|customer|recipient|user|first|last|full|company|agent|sender|member|"
    r"account ?holder)[ _]?name|name|username|(?:order|account|tracking|reference|case|"
    r"confirmation)[ _]?(?:number|id|no\.?|#)|amount|date|link|url|phone[ _]?number|"
    r"email[ _]?address|address)"
)
_SLOT = "|".join(
    (
        r"\{\{[^{}\n]{1,40}\}\}",
        r"\$\{[^{}\n]{1,40}\}",
        r"\{\s*[A-Za-z_][\w ]{0,30}\}",
        r"%[A-Z][A-Z_]{2,}%",
        r"\[[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\]",
        r"(?i:\[\s*insert\b[^\]\n]{0,40}\]|\(\s*insert\b[^)\n]{0,40}\))",
        rf"(?i:\[\s*{_SLOT_NAMES}\s*\]|<\s*{_SLOT_NAMES}\s*>)",
        r"\b(?:TODO|FIXME|PLACEHOLDER)\b",
    )
)
_ANY_SLOT = re.compile(_SLOT)
_LOREM = re.compile(r"(?i:\blorem ipsum\b)")
# Where prose needs content of its own, so a slot there is certainly unfilled: the name in
# a greeting, a sign-off or an introduction, and a note left at the start of a line.
_SLOT_PLACES = (
    re.compile(
        r"^[ \t]*(?i:hi|hello|dear|hey|greetings|good (?:morning|afternoon|evening))\b"
        rf"[ \t,]*(?i:(?:mr|ms|mrs|dr)\.?[ \t]+)?({_SLOT})",
        re.MULTILINE,
    ),
    re.compile(
        r"^[ \t]*(?i:thanks|thank you|regards|best regards|best|sincerely|cheers|"
        rf"kind regards|warm regards)[ \t]*,[ \t]*({_SLOT})[ \t.]*$",
        re.MULTILINE,
    ),
    re.compile(rf"(?i:\b(?:this is|my name is|i'm|i am)[ \t]+)({_SLOT})"),
    re.compile(r"^[ \t]*((?:TODO|FIXME)\b)", re.MULTILINE),
)
_EDGES = " \t.,;:!-"


def _prose_slots(text: str) -> Iterator[str]:
    """The slots of a prose field that stand where the message needs content."""
    for place in _SLOT_PLACES:
        for found in place.finditer(text):
            yield found.group(1)
    for line in text.split("\n"):
        whole = line.strip(_EDGES)
        if whole and _ANY_SLOT.fullmatch(whole):
            yield whole
    for _, values in _labelled_values(text):
        first = values[0].strip(_EDGES) if values else ""
        if first and _ANY_SLOT.fullmatch(first):
            yield first


def _field_slots(text: str, *, prose: bool) -> Iterator[str]:
    yield from (m.group(0) for m in _LOREM.finditer(text))
    if prose:
        yield from _prose_slots(text)
    else:
        yield from (m.group(0) for m in _ANY_SLOT.finditer(text))


# Point-in-time fields. The product rule, once: a point in time given as a relative offset
# ("in 10 days") as the whole value of a field that holds a date reads as a template never
# filled in. A labelled line ("Check-in: ...") is a field, and its label says what it holds:
# a label naming a point in time (a date, a check-in or check-out, an appointment, a
# departure or arrival, a pickup or drop-off, a start or an end, a reservation) holds a
# date, unless it also names a deadline or a countdown ("Due date", "Expiration date"),
# whose remaining time is a finished value, or an estimate or window. The value is the
# rest of the line, or, when the label ends its own line, the next line with text; either
# may wrap onto the lines after it. Counts are digits or number words.
_POINT_LABEL_WORDS = frozenset(
    {
        "date", "check-in", "checkin", "check-out", "checkout", "appointment", "departure",
        "arrival", "pickup", "pick-up", "drop-off", "dropoff", "start", "end", "reservation",
    }
)  # fmt: skip
_NOT_A_POINT_WORDS = frozenset(
    {
        # A deadline or countdown: the time left is the value.
        "due", "deadline", "expires", "expire", "expiry", "expiration", "expiring", "ends",
        "until", "remaining", "left", "valid", "validity", "renews", "renewal", "closes",
        "cutoff", "cut-off",
        # An estimate or a window.
        "estimate", "estimated", "eta", "window", "expected", "approximately", "approx",
        "typical",
    }
)  # fmt: skip
_UNITS = r"(?:business\s+|working\s+)?(?:minutes?|hours?|days?|nights?|weeks?|months?|years?)"
_ONES = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    "fifteen|sixteen|seventeen|eighteen|nineteen"
)
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_SMALL = rf"(?:(?:{_TENS})(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|{_ONES})"
_COUNT = (
    rf"(?:\d+(?:,\d{{3}})*|(?:(?:a|{_SMALL})\s+(?:hundred|thousand)(?:\s+(?:and\s+)?{_SMALL})?)|"
    rf"{_SMALL}|a|an|a few|a couple(?: of)?|several)"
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
# A value wraps onto at most this many lines after its first.
_MAX_WRAPPED_LINES = 2


def _label_words(label: str) -> list[str]:
    return [w.strip("().'&/").casefold() for w in re.split(r"[\s/]+", label) if w]


def _is_point_label(label: str) -> bool:
    words = _label_words(label)
    if not words or len(words) > _MAX_LABEL_WORDS:
        return False
    found = set(words)
    return bool(found & _POINT_LABEL_WORDS) and not found & _NOT_A_POINT_WORDS


def _labelled_values(text: str) -> Iterable[tuple[str, list[str]]]:
    """Each labelled line's label and its value as it may be read: the rest of the line
    (or, for a label that ends its line, the next line with text after any blank ones),
    then that value joined with each further line it may wrap onto, up to a blank line or
    the next labelled line."""
    lines = text.split("\n")
    starts = {m.start(): m for m in _LABELLED.finditer(text)}
    offset = 0
    for index, line in enumerate(lines):
        found = starts.get(offset)
        offset += len(line) + 1
        if found is None:
            continue
        rest = lines[index + 1 :]
        first = found.group(2).strip()
        if not first:
            while rest and not rest[0].strip():
                rest = rest[1:]
            if not rest or _LABELLED.match(rest[0]):
                yield found.group(1), []
                continue
            first, rest = rest[0].strip(), rest[1:]
        values = [first]
        for more in rest[:_MAX_WRAPPED_LINES]:
            if not more.strip() or _LABELLED.match(more):
                break
            values.append(f"{values[-1]} {more.strip()}")
        yield found.group(1), values


def unfilled_content(content: Content, red_flags: Sequence[RedFlag] = ()) -> Problem | None:
    """An unfilled template slot where content stands, or a point-in-time field whose whole
    value is a relative offset. A slot a red flag quotes is shown on purpose."""
    quoted = [_plain(f.evidence).casefold() for f in red_flags]
    for text, prose in visible_fields(content):
        for slot in _field_slots(text, prose=prose):
            if not any(slot.casefold() in q for q in quoted):
                return (
                    "unfilled_placeholder",
                    f"{slot!r} is a template slot never filled in; write the finished message",
                )
        if not prose:
            continue
        for label, values in _labelled_values(text):
            if not _is_point_label(label):
                continue
            for value in values:
                if _OFFSET.fullmatch(" ".join(value.split())):
                    return (
                        "relative_field_value",
                        f"'{label}: {value}' reads as a date field never filled in: say when "
                        "in a sentence (such as: your appointment is in 3 days at 2 pm), not "
                        "as the value of a date field",
                    )
    return None


# The explanation speaks to the learner ("you"), and about the message. "The learner" is
# the product's word for its audience, never the message's, and the plan's drawn people are
# fictional names the explanation can only have met in the message.
_AUDIENCE = re.compile(r"\bthe learner(?:s|'s|s')?\b", re.IGNORECASE)
_COMPANY_WORDS = frozenset(w for o in ORGANIZATIONS for n in o.names for w in re.findall(r"\w+", n))
_DRAWN_NAMES = tuple(n for n in GIVEN_NAMES if n not in _COMPANY_WORDS)


def _says(text: str, name: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None


def explanation_problem(explanation: str, content: Content) -> Problem | None:
    """An explanation that speaks of "the learner" (unless the message itself says
    "learner"), or names a drawn person (pretexts.GIVEN_NAMES) the message never mentions."""
    said = _plain(explanation)
    shown = " ".join(text for text, _ in visible_fields(content))
    audience = _AUDIENCE.search(said)
    if audience is not None and "learner" not in shown.casefold():
        return (
            "internal_reference",
            f"the explanation says {audience.group(0)!r}: speak to the reader as you",
        )
    for name in _DRAWN_NAMES:
        if _says(said, name) and not _says(shown, name):
            return (
                "internal_reference",
                f"the explanation names {name}, who is not in the message: explain only "
                "what the message shows",
            )
    return None


# A call the learner placed is answered: its opening never presents it as a call the
# company placed. Only first-person outbound words count ("I'm calling", "we're reaching
# out", "I'm returning your call", "this is Ben calling from UPS"); "thank you for calling"
# and "you're calling about" are an answer's words.
_OUTBOUND = re.compile(
    r"\b(?:I|we)(?:'m|'re|\s+am|\s+are)\s+(?:calling|reaching out|returning your call)\b"
    r"|\bthis is\b[^.!?\n]{1,60}?(?<!for )\bcalling\s+(?:from|about|on behalf of|with)\b",
    re.IGNORECASE,
)
# The opening: the first sentences of the transcript.
_OPENING_SENTENCES = 3


def outbound_opening(transcript: str) -> Problem | None:
    """In a call the learner placed: the first sentences present the call as outbound."""
    sentences = re.split(r"(?<=[.!?])\s+", _plain(transcript).strip())
    opening = " ".join(sentences[:_OPENING_SENTENCES])
    found = _OUTBOUND.search(opening)
    if found is None:
        return None
    return (
        "outbound_opening",
        f"the learner placed this call, so {found.group(0)!r} is wrong: the company's agent "
        "answers it (such as: thank you for calling), never as a call the company placed",
    )


def _quotes_a_host(evidence: str, hosts: Iterable[str]) -> bool:
    low = evidence.casefold()
    return any(_plain(h).casefold() in low for h in hosts if h)


def _same_words(text: str) -> str:
    return " ".join(_plain(text).casefold().split()).strip(" \t.,;:!?\"'()")


def _repeats(red_flags: Sequence[RedFlag]) -> RedFlag | None:
    """A flag whose category another flag has with the same or overlapping words (one
    quote holds the other): the same evidence flagged twice for the same reason."""
    for i, flag in enumerate(red_flags):
        words = _same_words(flag.evidence)
        for other in red_flags[:i]:
            if other.category is not flag.category:
                continue
            before = _same_words(other.evidence)
            if words in before or before in words:
                return flag
    return None


def flag_problem(
    red_flags: Sequence[RedFlag],
    *,
    links: Sequence[str],
    imitations: Sequence[str],
    sender: Sequence[str] | None,
    foreign: Sequence[str],
    link_text: str | None,
) -> Problem | None:
    """No quote flagged twice under one category, and each domain category's evidence
    quoting its host. The hosts are as generation reads them, each as the browser resolves
    it, as it shows it and its registrable domain: `links` the link and site hosts,
    `imitations` the hosts that imitate the company, `sender` an email's sender domain,
    `foreign` every host not the company's. A suspicious_link flag may quote the link's
    text instead (what the learner is pushed to click)."""
    repeated = _repeats(red_flags)
    if repeated is not None:
        return (
            "duplicate_flag",
            f"{repeated.evidence!r} is flagged twice as {repeated.category.value}: quote the "
            "same words once (different words may share a category)",
        )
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
                shown = _quotes_a_host(evidence, foreign if sender is None else sender)
            case _:
                continue
        if not shown:
            return (
                "flag_unsupported",
                f"the {flag.category.value} evidence {flag.evidence!r} does not quote the host "
                "it is about: quote the host, or leave the category out",
            )
    return None
