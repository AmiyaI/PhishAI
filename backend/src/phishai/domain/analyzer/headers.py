"""Read the email header fields of pasted text: the sender's addresses and every
authentication result.

The pasted text is attacker controlled, so nothing here depends on a position in it: not
the topmost header, not the first clause, mailbox or property. Every field line the checks
read (`ADDRESS_HEADERS`, `AUTH_HEADERS`) is found wherever it is in the text, with the
folded continuation lines that follow it, and every part of it is kept. Text added around,
inside or between fields can therefore add facts but never hide one (checks says how the
facts become findings, and why that makes them monotone).

A field line is a line that starts with one of those names and a colon. A line that starts
with whitespace is read both ways, as a continuation of the field above it and, if it
starts with a field name, as a field of its own, so indenting a field does not hide it.

Parsing is local and never atomic. Both parsers here are linear scanners written for this,
not the standard library's (which is not linear on some hostile input), and both read what
they can: a malformed part is recorded as a problem (an "unreadable" finding is added) and
everything around it is still read. Nothing is truncated before it is read; the checks'
report to the model bounds what it shows.

Addresses (RFC 5322): every mailbox of every From, Reply-To, Sender and Return-Path field,
groups included, with quoted strings, comments, angle addresses and RFC 2047 encoded words.
Besides the mailboxes, every address written anywhere in a field's value is kept
(`AddressField.addresses_in_text`), so an address shown in a display name counts as one the
From field shows.

Authentication-Results and ARC-Authentication-Results (RFC 8601, RFC 8617): comments are
removed (only balanced ones; an unbalanced parenthesis is a problem and ignored), then every
`method=result` of a registered method starts a result, and every `ptype.property=value`
after it belongs to it, whatever separators or junk lie between. A property given twice
keeps both values. The authserv-id and the ARC instance tag are read but decide nothing.
"""

import base64
import binascii
import codecs
import dataclasses
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote_to_bytes

from pydantic import Field

from phishai.domain.analyzer.urls import UrlReport, parse_domain, readable_text
from phishai.domain.models import DomainModel

FAILED_RESULTS = frozenset({"fail", "softfail", "permerror"})
ADDRESS_HEADERS = ("From", "Reply-To", "Sender", "Return-Path")
AUTH_HEADERS = ("Authentication-Results", "ARC-Authentication-Results")
# Methods of the IANA Email Authentication Methods registry, and Microsoft's compauth. A
# `name=value` whose name is one of these always starts a result.
METHODS = frozenset(
    {
        "arc", "auth", "bimi", "compauth", "dkim", "dkim-adsp", "dkim-atps", "dmarc",
        "domainkeys", "iprev", "rrvs", "sender-id", "smime", "spf", "vbr",
    }
)  # fmt: skip
_NAMES = {name.lower(): name for name in (*ADDRESS_HEADERS, *AUTH_HEADERS)}
_FIELD = re.compile(
    r"[ \t]*(" + "|".join(re.escape(n) for n in _NAMES) + r")[ \t]*:", re.IGNORECASE
)
_METHOD = re.compile(r"([a-z][a-z0-9-]*)(?:/[0-9]+)?", re.IGNORECASE)
_PROPERTY = re.compile(r"[a-z][a-z0-9-]*\.[a-z][a-z0-9_.-]*", re.IGNORECASE)
_KEYWORD = re.compile(r"[a-z][a-z0-9_-]*", re.IGNORECASE)
# What ends a word: in an authentication header (where values hold ":" and "@"), and in
# an address field (where "=" belongs to encoded words).
_AUTH_SEPARATORS = ';="()'
_ADDRESS_SEPARATORS = ',;:"()<>'
# An address written in text. It may only start where a run of address characters starts,
# so a search is linear in the text's length.
ADDRESS_IN_TEXT = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.IGNORECASE)
_ENCODED_WORD = re.compile(r"=\?([^?\s]{1,64})\?([bq])\?([^?\s]*)\?=", re.IGNORECASE)


class Mailbox(DomainModel):
    address: str  # lowercase addr-spec
    display_name: str | None = None  # everything shown beside the address, decoded
    domain: str | None = None  # the host as the shared parser reads it; None if unreadable
    registrable_domain: str | None = None
    unicode_domain: str | None = None
    attributable: bool = False  # the domain can be named as a company's (urls)
    # Addresses the display name shows, lowercase: a display name naming another
    # address than the mailbox's is the classic spoof.
    shown_addresses: tuple[str, ...] = ()


class AddressField(DomainModel):
    name: str  # From, Reply-To, Sender or Return-Path
    mailboxes: tuple[Mailbox, ...] = ()
    # Every address written anywhere in the value, lowercase, mailboxes and display text.
    addresses_in_text: tuple[str, ...] = ()
    # Addresses its display text shows, in any part of it (lowercase).
    shown_addresses: tuple[str, ...] = ()
    # The loose reading (quotes and parentheses read as spaces), so that no quote or
    # parenthesis added to the field can hide a mailbox or the address a display shows.
    loose_mailboxes: tuple[Mailbox, ...] = ()
    loose_shown: tuple[str, ...] = ()
    # Registrable domains of all of them that could be read.
    domains: tuple[str, ...] = ()
    problems: tuple[str, ...] = ()

    @property
    def readable(self) -> bool:
        return not self.problems


class AuthResult(DomainModel):
    method: str  # lowercase, without a version
    result: str  # lowercase
    reason: str | None = None
    # Every ("ptype.property" lowercase, value) pair, in order, repeats kept.
    properties: tuple[tuple[str, str], ...] = ()

    def values(self, name: str) -> tuple[str, ...]:
        return tuple(value for key, value in self.properties if key == name)


class AuthenticationHeader(DomainModel):
    field: str  # Authentication-Results or ARC-Authentication-Results
    authserv_id: str | None = None
    results: tuple[AuthResult, ...] = ()
    # The results of the loose reading (quotes and parentheses read as spaces): a superset
    # that added quotes or parentheses cannot shrink. Findings read both.
    loose_results: tuple[AuthResult, ...] = ()
    problems: tuple[str, ...] = ()  # what could not be read; the rest was

    @property
    def readable(self) -> bool:
        return not self.problems


class HeaderReport(DomainModel):
    headers_found: bool
    # Every address field and every authentication header, wherever they were found.
    fields: tuple[AddressField, ...] = ()
    authentication: tuple[AuthenticationHeader, ...] = Field(default=())

    def _of(self, name: str) -> tuple[AddressField, ...]:
        return tuple(f for f in self.fields if f.name == name)

    def _mailboxes(self, name: str) -> tuple[Mailbox, ...]:
        return tuple(m for f in self._of(name) for m in f.mailboxes)

    @property
    def from_mailboxes(self) -> tuple[Mailbox, ...]:
        return self._mailboxes("From")

    @property
    def reply_to(self) -> tuple[Mailbox, ...]:
        return self._mailboxes("Reply-To")

    @property
    def sender(self) -> tuple[Mailbox, ...]:
        return self._mailboxes("Sender")

    @property
    def return_path(self) -> tuple[Mailbox, ...]:
        return self._mailboxes("Return-Path")

    @property
    def from_fields(self) -> int:
        """From fields that name at least one address."""
        return sum(1 for f in self._of("From") if f.mailboxes)

    @property
    def several_in_one_from(self) -> bool:
        return any(len(f.mailboxes) > 1 for f in self._of("From"))

    @property
    def multiple_from(self) -> bool:
        """More than one From field (RFC 5322 allows one) or more than one mailbox in it."""
        return self.from_fields > 1 or self.several_in_one_from

    @property
    def from_domains(self) -> frozenset[str]:
        """The registrable domain of every address any From field shows."""
        return frozenset(d for f in self._of("From") for d in f.domains)

    @property
    def from_address(self) -> str | None:
        """For display only: the first From mailbox. No decision uses it."""
        mailboxes = self.from_mailboxes
        return mailboxes[0].address if mailboxes else None

    @property
    def from_display_name(self) -> str | None:
        mailboxes = self.from_mailboxes
        return mailboxes[0].display_name if mailboxes else None

    @property
    def unreadable(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(f.name for f in self.fields if not f.readable))

    @property
    def arc_hops(self) -> int:
        return sum(1 for h in self.authentication if h.field == AUTH_HEADERS[1])

    def results(self, method: str) -> tuple[AuthResult, ...]:
        """Every result of the method in every authentication header."""
        return tuple(r for h in self.authentication for r in h.results if r.method == method)


# Lexing --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # "word", "quoted", "comment", "angle" or one separator character
    text: str
    start: int
    end: int


_QUOTE_OR_ESCAPE = re.compile(r'[\\"]')
_PARENTHESIS = re.compile(r"[()]")


def _spaced(value: str) -> str:
    """The value with every whitespace, control or invisible character as a space, the same
    length: token boundaries are found in it, token text is taken from the value."""
    if value.isprintable():
        return value
    return "".join(ch if ch.isprintable() else " " for ch in value)


def _quote_spans(value: str) -> tuple[dict[int, int], int | None]:
    """{start: end} of every terminated quoted string ("\\" quotes a character), and the
    start of an unterminated one. Linear: only quotes and backslashes are visited."""
    spans: dict[int, int] = {}
    opened: int | None = None
    skip = -1
    for match in _QUOTE_OR_ESCAPE.finditer(value):
        at = match.start()
        if at == skip:
            continue
        if value[at] == "\\":
            if opened is not None:
                skip = at + 1
        elif opened is None:
            opened = at
        else:
            spans[opened] = at + 1
            opened = None
    return spans, opened


def _outside(spans: dict[int, int]) -> Callable[[int], bool]:
    """A test of whether a position, asked in increasing order, is outside every span."""
    ordered = sorted(spans.items())
    index = 0

    def outside(at: int) -> bool:
        nonlocal index
        while index < len(ordered) and ordered[index][1] <= at:
            index += 1
        return not (index < len(ordered) and ordered[index][0] <= at)

    return outside


def _comment_spans(value: str, quotes: dict[int, int]) -> tuple[dict[int, int], list[int]]:
    """{start: end} of every outermost balanced comment, and the positions of parentheses
    that match nothing. A parenthesis inside a quoted string is text. One pass with a stack
    over the parentheses."""
    parentheses = [m.start() for m in _PARENTHESIS.finditer(value)]
    outside = _outside(quotes)
    parentheses = [at for at in parentheses if outside(at)]
    spans, stack, stray = _matched(value, parentheses)
    if stack:
        # Unclosed parentheses: read the rest as if they were not there, keeping the
        # comments that closed.
        stray += stack
        unclosed = frozenset(stack)
        spans, _, _ = _matched(value, [at for at in parentheses if at not in unclosed])
    return spans, stray


def _matched(value: str, parentheses: list[int]) -> tuple[dict[int, int], list[int], list[int]]:
    """(outermost comment spans, unclosed "(" positions, unmatched ")" positions)."""
    spans: dict[int, int] = {}
    stack: list[int] = []
    stray: list[int] = []
    for at in parentheses:
        if value[at] == "(":
            stack.append(at)
        elif stack:
            start = stack.pop()
            if not stack:
                spans[start] = at + 1
        else:
            stray.append(at)
    return spans, stack, stray


def _unquote(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text, flags=re.DOTALL)


_AUTH_WORD = re.compile(r'[^ ;="()]+')
_ADDRESS_WORD = re.compile(r'[^ ,;:"()<>]+')
_SPACES = re.compile(r" +")


def _lex(value: str, *, angles: bool, loose: bool = False) -> tuple[list[_Token], list[str]]:
    """Tokens of a header value and the problems met. Linear in the value's length.

    Quoted strings, balanced comments and (in address fields) angle addresses are single
    tokens; an unterminated quote, an unbalanced parenthesis or an unclosed "<" is a
    problem and is read as a space, so the text after it is still read. The loose reading
    has no quoted strings or comments at all: quotes and parentheses are spaces, so no
    quote or parenthesis added anywhere can turn text into a quoted string or comment.
    """
    separators = _ADDRESS_SEPARATORS if angles else _AUTH_SEPARATORS
    word = _ADDRESS_WORD if angles else _AUTH_WORD
    spaced = _spaced(value)
    quotes, open_quote = ({}, None) if loose else _quote_spans(value)
    comments, stray = ({}, []) if loose else _comment_spans(value, quotes)
    problems = []
    if open_quote is not None:
        problems.append("an unterminated quoted string")
    if stray:
        problems.append("an unbalanced parenthesis")
    ignored = set(stray) | ({open_quote} if open_quote is not None else set())
    tokens: list[_Token] = []
    i, n = 0, len(value)
    while i < n:
        ch = spaced[i]
        if ch == " ":
            i = _SPACES.match(spaced, i).end()  # type: ignore[union-attr]
        elif i in comments:
            end = comments[i]
            tokens.append(_Token("comment", value[i + 1 : end - 1], i, end))
            i = end
        elif i in quotes:
            end = quotes[i]
            tokens.append(_Token("quoted", _unquote(value[i + 1 : end - 1]), i, end))
            i = end
        elif i in ignored or (loose and ch in '"()'):
            i += 1
        elif angles and ch == "<":
            close = _angle_end(value, i, quotes, comments)
            if close is None:
                problems.append("an unclosed angle address")
                i += 1
            else:
                tokens.append(_Token("angle", value[i + 1 : close], i, close + 1))
                i = close + 1
        elif ch in separators:
            tokens.append(_Token(ch, ch, i, i + 1))
            i += 1
        else:
            end = word.match(spaced, i).end()  # type: ignore[union-attr]
            tokens.append(_Token("word", value[i:end], i, end))
            i = end
    return tokens, [] if loose else problems


def _angle_end(
    value: str, start: int, quotes: dict[int, int], comments: dict[int, int]
) -> int | None:
    """The ">" closing the angle address at `start`, or None. It never reaches past the
    next "<", ",", ";" or line, so each character is scanned at most once."""
    i = start + 1
    while i < len(value):
        if i in quotes:
            i = quotes[i]
            continue
        if i in comments:
            i = comments[i]
            continue
        ch = value[i]
        if ch == ">":
            return i
        if ch in "<,;":
            return None
        i += 1
    return None


# Authentication-Results ----------------------------------------------------------------


def _value_after(tokens: list[_Token], at: int) -> tuple[str, int] | None:
    """The value of `name=value` whose "=" is at `at`, with base64 padding glued after it
    (header.b=abc==), and the index after it."""
    if at + 1 >= len(tokens) or tokens[at + 1].kind not in ("word", "quoted"):
        return None
    value, end, nxt = tokens[at + 1].text, tokens[at + 1].end, at + 2
    while nxt < len(tokens) and tokens[nxt].kind == "=" and tokens[nxt].start == end:
        value, end, nxt = value + "=", tokens[nxt].end, nxt + 1
    return value, nxt


@dataclass
class _Building:
    method: str
    result: str
    reason: str | None = None
    properties: list[tuple[str, str]] = dataclasses.field(default_factory=list)

    def done(self) -> AuthResult:
        return AuthResult(
            method=self.method,
            result=self.result,
            reason=self.reason,
            properties=tuple(self.properties),
        )


def parse_authentication_results(value: str, name: str = AUTH_HEADERS[0]) -> AuthenticationHeader:
    """Every result in one Authentication-Results (or ARC) value, read strictly and loosely
    (`_lex`). Never raises."""
    authserv_id, results, problems = _authentication(value, name, loose=False)
    _, loose, _ = _authentication(value, name, loose=True)
    return AuthenticationHeader(
        field=name,
        authserv_id=authserv_id,
        results=results,
        loose_results=loose,
        problems=problems,
    )


class _ResultReader:
    """Reads the items of one authentication header value, in order (`_authentication`)."""

    def __init__(self, arc: bool) -> None:
        self.arc = arc
        self.results: list[_Building] = []
        self.authserv_id: str | None = None
        # In the part that may name the authserv-id (in ARC, the one after the instance tag).
        self.first_part = self.part_start = True
        self.instance_tag = False
        self.problems: list[str] = []

    def separator(self) -> None:
        self.first_part, self.part_start = self.instance_tag, True
        self.instance_tag = False

    def item(self, key: str, value: str) -> None:
        method = _METHOD.fullmatch(key)
        if self.arc and self.first_part and key == "i" and not self.results:
            self.instance_tag = True  # the ARC instance tag; the authserv-id follows
        elif _PROPERTY.fullmatch(key):
            if not self.results:
                self.problems.append("a property before any result")
            else:
                self.results[-1].properties.append((key, value))
        elif key == "reason" and self.results:
            self.results[-1].reason = value
        elif method is not None and (method.group(1) in METHODS or self.part_start):
            self.results.append(_Building(method.group(1), value.lower()))
        elif not _KEYWORD.fullmatch(key):
            self.problems.append("an item that is not name=value")
        # Any other keyword=value (Exchange's action=none) carries nothing.
        self.part_start = False

    def word(self, token: _Token) -> None:
        first_word = self.first_part and token.kind == "word" and not self.results
        if first_word and self.authserv_id is None:
            self.authserv_id = token.text.lower()
            return
        if self.first_part and token.kind == "word" and token.text.isdigit():
            return  # the authserv-id's version
        if token.kind == "word" and token.text.lower() == "none" and not self.results:
            return  # no result
        self.problems.append("text that is not part of a result")


def _authentication(
    value: str, name: str, *, loose: bool
) -> tuple[str | None, tuple[AuthResult, ...], tuple[str, ...]]:
    """(authserv-id, results, problems) of one value.

    A result starts at `method=result` where the method is registered, or at the first
    `keyword=value` of a ";" separated part. A `ptype.property=value` item and `reason=`
    belong to the result before them, wherever the ";" are. Anything else is a problem, and
    reading goes on after it, so no added text can hide a result. (Text added between a
    result and its property can attach the property to another result; checks therefore
    read a failure as being about every header.from of its header.)
    """
    tokens, problems = _lex(value, angles=False, loose=loose)
    tokens = [t for t in tokens if t.kind != "comment"]
    reader = _ResultReader(arc=name == AUTH_HEADERS[1])
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.kind == ";":
            reader.separator()
            i += 1
        elif token.kind == "word" and i + 1 < len(tokens) and tokens[i + 1].kind == "=":
            found = _value_after(tokens, i + 1)
            if found is None:
                reader.problems.append("an item without a value")
                i += 2
            else:
                reader.item(token.text.lower(), found[0])
                i = found[1]
        else:
            reader.word(token)
            i += 1
    results = tuple(r.done() for r in reader.results)
    return reader.authserv_id, results, tuple(dict.fromkeys(problems + reader.problems))


# Addresses -----------------------------------------------------------------------------


def _decode_word(charset: str, encoding: str, text: str) -> str | None:
    try:
        codec = codecs.lookup(charset.split("*", 1)[0])
        if encoding.lower() == "b":
            raw = base64.b64decode(text + "=" * (-len(text) % 4))
        else:
            raw = unquote_to_bytes(text.replace("_", " ").replace("=", "%"))
        return raw.decode(codec.name, errors="replace")
    except LookupError, ValueError, binascii.Error:
        return None


def decode_encoded_words(text: str) -> str:
    """The text with its RFC 2047 encoded words decoded, as mail clients display it."""
    if "=?" not in text:
        return text

    def decoded(match: re.Match[str]) -> str:
        word = _decode_word(match.group(1), match.group(2), match.group(3))
        return match.group(0) if word is None else word

    return _ENCODED_WORD.sub(decoded, text)


def _shown(texts: list[str]) -> tuple[str, str]:
    """(display text as written, decoded) of a mailbox's display parts."""
    raw = " ".join(t for t in texts if t)
    return raw, decode_encoded_words(raw)


def _addresses_in(text: str) -> list[str]:
    """Addresses in the text, also as it renders: invisible characters drawn as nothing."""
    found = ADDRESS_IN_TEXT.findall(text)
    if not text.isprintable():
        found += ADDRESS_IN_TEXT.findall("".join(ch for ch in text if ch.isprintable()))
    return [a.lower() for a in found]


def _domain_of(address: str) -> UrlReport | None:
    _, at, domain = address.rpartition("@")
    return parse_domain(domain) if at and domain else None


def _mailboxes(addresses: list[str], display: list[str]) -> list[Mailbox]:
    """The mailboxes of one part of a field, all with the part's display text (read once)."""
    if not addresses:
        return []
    _, decoded = _shown(display)
    shown = _shown_in(display)
    return [_mailbox(address, readable_text(decoded) or None, shown) for address in addresses]


def _mailbox(address: str, display_name: str | None, shown: tuple[str, ...]) -> Mailbox:
    address = readable_text(address.strip().lower())
    domain = _domain_of(address)
    return Mailbox(
        address=address,
        display_name=display_name,
        domain=domain.host if domain else None,
        registrable_domain=domain.registrable_domain if domain else None,
        unicode_domain=domain.unicode_host if domain else None,
        attributable=domain.attributable if domain else False,
        shown_addresses=shown,
    )


def _route_removed(angle: str) -> str:
    """An angle address without an obsolete source route (<@relay:user@host>)."""
    return angle.rpartition(":")[2] if angle.startswith("@") else angle


def _shown_in(display: list[str]) -> tuple[str, ...]:
    raw, decoded = _shown(display)
    return tuple(dict.fromkeys(_addresses_in(raw) + _addresses_in(decoded)))


def _chunk(chunk: list[_Token]) -> tuple[list[Mailbox], list[str]]:
    """The mailboxes of one comma separated part of an address field, and its display text.

    With angle addresses, each is a mailbox and the rest of the part is its display text;
    a word holding an address beside them is a mailbox too. Without, the addr-spec is the
    word holding "@" (a quoted local part is the quoted string right before it) and the rest
    is display text (an old style comment).
    """
    angles = [t for t in chunk if t.kind == "angle"]
    if angles:
        # A bare address beside an angle address is a mailbox too (and display text of the
        # angle one), so adding an angle address never turns a mailbox into text.
        display = [t.text for t in chunk if t.kind in ("word", "quoted", "comment")]
        addresses = [_route_removed(a.text.strip()) for a in angles if a.text.strip()]
        bare = [t.text for t in chunk if t.kind == "word" and "@" in t.text.strip("@")]
        return _mailboxes(addresses, display) + _mailboxes(bare, []), display
    addresses = []
    used: set[int] = set()
    for index, token in enumerate(chunk):
        if token.kind != "word" or "@" not in token.text:
            continue
        address = token.text
        before = chunk[index - 1] if index else None
        if token.text.startswith("@") and before is not None and before.kind == "quoted":
            address = f'"{before.text}"{token.text}'
            used.add(index - 1)
        used.add(index)
        addresses.append(address)
    display = [t.text for i, t in enumerate(chunk) if i not in used]
    return _mailboxes(addresses, display), display


def _address_reading(value: str, *, loose: bool) -> tuple[list[Mailbox], list[str], list[str]]:
    """(mailboxes, display text, problems) of one reading of an address field."""
    tokens, problems = _lex(value, angles=True, loose=loose)
    chunks: list[list[_Token]] = [[]]
    for token in tokens:
        if token.kind in (",", ";"):
            chunks.append([])
        elif token.kind in ("word", "quoted", "comment", "angle"):
            chunks[-1].append(token)
    mailboxes: list[Mailbox] = []
    display: list[str] = []
    for chunk in filter(None, chunks):
        found, shown = _chunk(chunk)
        mailboxes += found
        display += shown
    return mailboxes, display, problems


def parse_address_field(name: str, value: str) -> AddressField:
    """Every mailbox of one address field, and every address written in it. Never raises.

    Mailboxes are separated by "," and ";"; a group's name ("name:") is read as display text
    of what follows it. A mailbox is an angle address with its display text, or a bare
    addr-spec. A null reverse path (`Return-Path: <>`, RFC 5321) has no mailbox and is
    readable. The field is also read loosely (`_lex`).
    """
    mailboxes, display, problems = _address_reading(value, loose=False)
    loose, loose_display, _ = _address_reading(value, loose=True)
    texts = _addresses_in(value) + _addresses_in(decode_encoded_words(value))
    in_text = tuple(dict.fromkeys([m.address for m in [*mailboxes, *loose]] + texts))
    domains: list[str] = []
    for address in in_text:
        report = _domain_of(address)
        if report is not None and report.registrable_domain:
            domains.append(report.registrable_domain)
    if any(m.domain is None for m in mailboxes):
        problems.append("an address whose domain is not a domain")
    null_path = name == "Return-Path" and value.strip() in ("<>", "")
    if not mailboxes and "@" in value and not null_path:
        problems.append("no address could be read")
    return AddressField(
        name=name,
        mailboxes=tuple(mailboxes),
        addresses_in_text=in_text,
        shown_addresses=_shown_in(display),
        loose_mailboxes=tuple(loose),
        loose_shown=_shown_in(loose_display),
        domains=tuple(dict.fromkeys(domains)),
        problems=tuple(dict.fromkeys(problems)),
    )


# The whole text ------------------------------------------------------------------------


def field_values(content: str) -> list[tuple[str, str]]:
    """(canonical name, unfolded value) of every field instance the checks read, in order.

    A field is a line starting with a read field's name and ":", with the lines after it
    that start with a space or tab. A line that starts with whitespace and a field name is
    also a field of its own (with its continuation lines up to the next such line), so a
    field cannot be hidden by indenting it under another. Linear: each line belongs to at
    most one unindented field and one indented one.
    """
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    found: list[tuple[str, str]] = []
    top: tuple[str, list[str]] | None = None
    inner: tuple[str, list[str]] | None = None

    def flush(field: tuple[str, list[str]] | None) -> None:
        if field is not None:
            found.append((field[0], "".join(field[1])))

    for line in lines:
        continuation = line[:1] in (" ", "\t")
        match = _FIELD.match(line)
        if continuation:
            if top is not None:
                top[1].append(line)
            if match:
                flush(inner)
                inner = (_NAMES[match.group(1).lower()], [line[match.end() :]])
            elif inner is not None:
                inner[1].append(line)
            continue
        flush(top)
        flush(inner)
        top = inner = None
        if match:
            top = (_NAMES[match.group(1).lower()], [line[match.end() :]])
    flush(top)
    flush(inner)
    return found


def parse_email_headers(content: str) -> HeaderReport:
    """Every address field and authentication header in pasted text, wherever it is."""
    fields: list[AddressField] = []
    authentication: list[AuthenticationHeader] = []
    for name, value in field_values(readable_text(content)):
        if name in ADDRESS_HEADERS:
            field = parse_address_field(name, value)
            # A line such as "From: the support team" names no address: nothing to read.
            if field.addresses_in_text or field.problems:
                fields.append(field)
        else:
            authentication.append(parse_authentication_results(value, name))
    return HeaderReport(
        headers_found=bool(fields or authentication),
        fields=tuple(fields),
        authentication=tuple(authentication),
    )
