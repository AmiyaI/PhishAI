"""Read pasted email headers: the sender's addresses and the receiving server's results.

Addresses. From, Reply-To, Sender and Return-Path are read by the standard library's
structured header parser (`email.headerregistry`, RFC 5322 address lists): groups, several
mailboxes in one field, quoted display names, comments and encoded words are the
library's job. Every mailbox of every field is kept, so an address added beside the real
one cannot hide it. Each value is bounded before the library sees it (length, comment
nesting, characters no encoder can write), and a value the library cannot read is
reported as unreadable, never raised: the library is not linear on some hostile input.
Every domain goes through the shared bounded host reader (`urls.parse_domain`).

Authentication-Results (RFC 8601). Parsed by `parse_authentication_results`: an
authserv-id, an optional version, then resinfo entries `method[/version]=result`, each with
an optional `reason=value` and its own `ptype.property=value` items, separated by ";".
Comments (CFWS, which nest and may hold quoted pairs) are removed before anything is
read, so text in a comment is never a property; values may be quoted strings. Exchange
Online writes no authserv-id and adds `action=none` style items: both are tolerated, and
an item without a ptype is ignored. Anything else that does not fit the grammar makes
that header unreadable.

Which header to believe. A receiving server adds its own Authentication-Results at the
top of the header block (RFC 8601 section 5, and it removes ones claiming its own
authserv-id), so the topmost header is the receiver's statement about this From. Lower
ones were written at earlier hops, by an upstream server or by the sender: a mailing
list or forwarder evaluated the message before it rewrote From, so their header.from may
legitimately name another domain (RFC 7489 section 10.5). They are kept as facts and never
produce a finding. ARC-Authentication-Results are the same kind of earlier-hop claim, and
an arc=pass result only says a chain is intact, not that its sealer is trustworthy, so
ARC never softens what the topmost header says. The rule assumes one received message:
with more than one From field (RFC 5322 allows one) the block was assembled or edited, its
order proves nothing, and every Authentication-Results header is read as the receiver's
(fail closed). Text above the receiver's header can only be written by whoever pastes, and
when only a body is pasted its first lines are whatever the sender wrote. So nothing here
is positive evidence (checks and evidence say how the results are used).
"""

import re
from dataclasses import dataclass
from email import policy
from email.headerregistry import Address, HeaderRegistry, UniqueAddressHeader
from email.parser import HeaderParser

from pydantic import Field

from phishai.domain.analyzer.urls import parse_domain, readable_text
from phishai.domain.models import DomainModel

FAILED_RESULTS = frozenset({"fail", "softfail", "permerror"})
ADDRESS_HEADERS = ("From", "Reply-To", "Sender", "Return-Path")
_AUTH_HEADER = "authentication-results"
_ARC_HEADER = "arc-authentication-results"
_SENDER_HEADERS = frozenset({h.lower() for h in ADDRESS_HEADERS} | {_AUTH_HEADER})
# Bounds applied before the standard library parses an address field. A real From, Reply-To
# or Return-Path is far shorter; longer or deeper is reported as unreadable.
MAX_ADDRESS_FIELD = 2000
MAX_COMMENT_DEPTH = 16
# Bounds on what is kept of one message, so the report given to the model stays small.
MAX_MAILBOXES = 20
MAX_AUTH_HEADERS = 20
MAX_RESULTS = 32
MAX_VALUE = 255
_KEYWORD = re.compile(r"^[a-z][a-z0-9-]{0,63}$", re.IGNORECASE)
_METHOD = re.compile(r"^([a-z][a-z0-9-]{0,63})(?:/[0-9]{1,4})?$", re.IGNORECASE)
_PROPERTY = re.compile(r"^([a-z][a-z0-9-]{0,63})\.([a-z][a-z0-9_-]{0,63})$", re.IGNORECASE)
_FOLD = re.compile(r"\r?\n")

_REGISTRY = HeaderRegistry()
_REGISTRY.map_to_type("return-path", UniqueAddressHeader)  # type: ignore[arg-type]
_POLICY = policy.default.clone(header_factory=_REGISTRY)


class Mailbox(DomainModel):
    address: str  # lowercase addr-spec, at most MAX_VALUE characters
    display_name: str | None = None
    domain: str | None = None  # the host as the shared parser reads it; None if unreadable
    registrable_domain: str | None = None
    unicode_domain: str | None = None


class AuthResult(DomainModel):
    method: str  # lowercase, without a version
    result: str  # lowercase
    reason: str | None = None
    # "ptype.property" (lowercase) to value, in order.
    properties: dict[str, str] = Field(default_factory=dict)


class AuthenticationHeader(DomainModel):
    authserv_id: str | None = None
    results: tuple[AuthResult, ...] = ()
    readable: bool = True
    problem: str | None = None  # why it could not be read


class HeaderReport(DomainModel):
    headers_found: bool
    # Every mailbox of every From field, in order. All are checked; the model is shown
    # the first MAX_MAILBOXES.
    from_mailboxes: tuple[Mailbox, ...] = ()
    from_fields: int = 0
    several_in_one_from: bool = False  # one From field holds more than one mailbox
    reply_to: tuple[Mailbox, ...] = ()
    sender: tuple[Mailbox, ...] = ()
    return_path: tuple[Mailbox, ...] = ()
    # Address fields the library could not read, or with a mailbox whose domain is not one.
    unreadable: tuple[str, ...] = ()
    # The topmost Authentication-Results: the receiving server's statement.
    receiver: AuthenticationHeader | None = None
    # Lower Authentication-Results, written at earlier hops (at most MAX_AUTH_HEADERS).
    earlier_hops: tuple[AuthenticationHeader, ...] = ()
    arc_hops: int = 0  # ARC-Authentication-Results headers, never read as evidence

    @property
    def from_address(self) -> str | None:
        return self.from_mailboxes[0].address if self.from_mailboxes else None

    @property
    def from_display_name(self) -> str | None:
        return self.from_mailboxes[0].display_name if self.from_mailboxes else None

    @property
    def multiple_from(self) -> bool:
        """More than one From field (RFC 5322 allows one) or more than one mailbox in it."""
        return self.from_fields > 1 or self.several_in_one_from

    @property
    def assembled(self) -> bool:
        """More than one From field: the block is not one received message as a server
        delivered it (RFC 5322 allows one From), so its order proves nothing."""
        return self.from_fields > 1

    @property
    def evaluated(self) -> tuple[AuthenticationHeader, ...]:
        """The Authentication-Results headers read as the receiver's statement.

        Normally only the topmost. In an assembled block every one, so text added above a
        real header block (a second From and a passing result) cannot push the receiving
        server's failure down into the earlier hops.
        """
        if self.receiver is None:
            return ()
        return (self.receiver, *self.earlier_hops) if self.assembled else (self.receiver,)

    def receiver_results(self, method: str) -> tuple[AuthResult, ...]:
        return tuple(r for h in self.evaluated for r in h.results if r.method == method)


# Authentication-Results ------------------------------------------------------------------


class _UnreadableError(ValueError):
    """The value does not fit the grammar."""


@dataclass(frozen=True, slots=True)
class _Token:
    text: str
    start: int
    end: int
    special: bool = False  # ";" or "="
    quoted: bool = False


def _skip_comment(value: str, start: int) -> int:
    """The index after the comment that opens at `start`. Comments nest; "\\" quotes."""
    depth, i = 0, start
    while i < len(value):
        ch = value[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "(":
            depth += 1
            if depth > MAX_COMMENT_DEPTH:
                raise _UnreadableError("comments nested too deeply")
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise _UnreadableError("unterminated comment")


def _quoted(value: str, start: int) -> tuple[str, int]:
    """The text of the quoted string that opens at `start`, and the index after it."""
    out: list[str] = []
    i = start + 1
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            out.append(value[i + 1])
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    raise _UnreadableError("unterminated quoted string")


def _lex(value: str) -> list[_Token]:
    """Tokens of a header value with comments removed. Linear in the value's length."""
    tokens: list[_Token] = []
    i, n = 0, len(value)
    while i < n:
        ch = value[i]
        if ch == "(":
            i = _skip_comment(value, i)
        elif ch == ")":
            raise _UnreadableError("unbalanced comment")
        elif ch == '"':
            start = i
            text, i = _quoted(value, i)
            tokens.append(_Token(text, start, i, quoted=True))
        elif ch in ";=":
            tokens.append(_Token(ch, i, i + 1, special=True))
            i += 1
        elif ch.isspace():
            i += 1
        else:
            start = i
            while i < n and not value[i].isspace() and value[i] not in '();="':
                i += 1
            tokens.append(_Token(value[start:i], start, i))
    return tokens


def _segments(tokens: list[_Token]) -> list[list[_Token]]:
    segments: list[list[_Token]] = [[]]
    for token in tokens:
        if token.special and token.text == ";":
            segments.append([])
        else:
            segments[-1].append(token)
    return segments


def _word(token: _Token) -> str:
    if token.special:
        raise _UnreadableError("misplaced '='")
    return token.text


def _items(tokens: list[_Token]) -> list[tuple[str, str]]:
    """`name=value` pairs. A value written with base64 padding directly after it
    (header.b=abc==) keeps the padding, as servers write it although the grammar's token
    excludes "="."""
    items: list[tuple[str, str]] = []
    at = 0
    while at < len(tokens):
        if at + 3 > len(tokens):
            raise _UnreadableError("an item is not name=value")
        name, equals, value = tokens[at : at + 3]
        if name.special or name.quoted or not equals.special or equals.text != "=":
            raise _UnreadableError("an item is not name=value")
        if value.special:
            raise _UnreadableError("an item is not name=value")
        text, end, at = value.text, value.end, at + 3
        while at < len(tokens) and tokens[at].text == "=" and tokens[at].start == end:
            text, end, at = text + "=", tokens[at].end, at + 1
        items.append((name.text, text))
    return items


def _resinfo(segment: list[_Token]) -> AuthResult:
    """`method[/version]=result [reason=value] [ptype.property=value ...]`."""
    if len(segment) < 3 or not segment[1].special:  # noqa: PLR2004 - method, "=", result
        raise _UnreadableError("a result is not method=result")
    method = _METHOD.fullmatch(_word(segment[0]))
    result = _word(segment[2])
    if method is None or segment[0].quoted or segment[2].quoted or not _KEYWORD.fullmatch(result):
        raise _UnreadableError("a result is not method=result")
    reason: str | None = None
    properties: dict[str, str] = {}
    for name, value in _items(segment[3:]):
        key = name.lower()
        if key == "reason":
            reason = value[:MAX_VALUE]
        elif _PROPERTY.fullmatch(key):
            if key in properties:  # one property twice: which one is meant is unknowable
                raise _UnreadableError(f"{key} is given twice in one result")
            properties[key] = value[:MAX_VALUE]
        elif not _KEYWORD.fullmatch(key):
            raise _UnreadableError("an item is not name=value")
        # Anything else (Exchange's action=none) carries no property and is ignored.
    return AuthResult(
        method=method.group(1).lower(),
        result=result.lower(),
        reason=reason,
        properties=properties,
    )


def _authserv_id(first: list[_Token]) -> str:
    if not first:
        raise _UnreadableError("no authserv-id")
    if len(first) > 2 or (len(first) == 2 and not first[1].text.isdigit()):  # noqa: PLR2004 - authserv-id and version
        raise _UnreadableError("the authserv-id is not one value")
    return first[0].text[:MAX_VALUE].lower()


def _authentication_header(value: str) -> AuthenticationHeader:
    segments = _segments(_lex(value))
    first, resinfos = segments[0], segments[1:]
    authserv_id: str | None = None
    if any(t.special for t in first):  # no authserv-id: the first segment is a result
        resinfos = [first, *resinfos]
    else:
        authserv_id = _authserv_id(first)
    entries = [s for s in resinfos if s]
    if len(entries) == 1 and [t.text.lower() for t in entries[0]] == ["none"]:
        return AuthenticationHeader(authserv_id=authserv_id)
    if len(entries) > MAX_RESULTS:
        raise _UnreadableError("too many results")
    return AuthenticationHeader(
        authserv_id=authserv_id, results=tuple(_resinfo(s) for s in entries)
    )


def parse_authentication_results(value: str) -> AuthenticationHeader:
    """One Authentication-Results value (RFC 8601 section 2.2). Never raises."""
    try:
        return _authentication_header(value)
    except _UnreadableError as error:
        return AuthenticationHeader(readable=False, problem=str(error))


# Addresses ---------------------------------------------------------------------------------


def _writable(value: str) -> bool:
    """Text the library can process: no lone surrogates (no encoder can write them)."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _comment_depth(value: str) -> int:
    depth = deepest = 0
    for ch in value:
        if ch == "(":
            depth += 1
            deepest = max(deepest, depth)
        elif ch == ")":
            depth = max(depth - 1, 0)
    return deepest


def _mailbox(address: Address) -> Mailbox | None:
    """The mailbox with its domain read by the shared parser, or None when it has none."""
    if not address.username and not address.domain:
        return None
    domain = parse_domain(address.domain) if address.domain else None
    return Mailbox(
        address=readable_text(address.addr_spec.lower()[:MAX_VALUE]),
        display_name=readable_text(address.display_name[:MAX_VALUE]) or None,
        domain=domain.host if domain else None,
        registrable_domain=domain.registrable_domain if domain else None,
        unicode_domain=domain.unicode_host if domain else None,
    )


def parse_address_field(name: str, value: str) -> tuple[tuple[Mailbox, ...], bool]:
    """(mailboxes, readable) of one address field. Never raises.

    A null reverse path (`Return-Path: <>`, RFC 5321) has no mailbox and is readable.
    """
    value = _FOLD.sub("", value).strip()
    if name.lower() == "return-path" and value == "<>":
        return (), True
    if len(value) > MAX_ADDRESS_FIELD or not _writable(value):
        return (), False
    if _comment_depth(value) > MAX_COMMENT_DEPTH:
        return (), False
    try:
        header = _POLICY.header_factory(name, value)
        addresses = header.addresses
    except Exception:  # noqa: BLE001 - the library on hostile input: unreadable, never a crash
        return (), False
    mailboxes = tuple(m for a in addresses if (m := _mailbox(a)) is not None)
    readable = bool(mailboxes) and all(m.domain is not None for m in mailboxes)
    return mailboxes, readable or (not addresses and not header.defects)


# The whole block -------------------------------------------------------------------------


def _raw_headers(content: str) -> list[tuple[str, str]]:
    """(name, raw value) of every header line at the top of the pasted text, in order."""
    message = HeaderParser(policy=_POLICY).parsestr(readable_text(content).lstrip())
    return [(name, str(value)) for name, value in message.raw_items()]


def parse_email_headers(content: str) -> HeaderReport:
    """Header facts from pasted raw email text. Missing headers yield an empty report."""
    raw = _raw_headers(content)
    if not any(name.lower() in _SENDER_HEADERS for name, _ in raw):
        return HeaderReport(headers_found=False)
    fields: dict[str, list[Mailbox]] = {h.lower(): [] for h in ADDRESS_HEADERS}
    counts: dict[str, int] = dict.fromkeys(fields, 0)
    unreadable: list[str] = []
    several_in_one_from = False
    authentication: list[AuthenticationHeader] = []
    arc = 0
    for name, value in raw:
        key = name.lower()
        if key in fields:
            counts[key] += 1
            mailboxes, readable = parse_address_field(name, value)
            fields[key].extend(mailboxes)
            several_in_one_from = several_in_one_from or (key == "from" and len(mailboxes) > 1)
            if not readable:
                unreadable.append(name)
        elif key == _AUTH_HEADER and len(authentication) < MAX_AUTH_HEADERS:
            authentication.append(parse_authentication_results(_FOLD.sub(" ", value)))
        elif key == _ARC_HEADER:
            arc += 1
    return HeaderReport(
        headers_found=True,
        from_mailboxes=tuple(fields["from"]),
        from_fields=counts["from"],
        several_in_one_from=several_in_one_from,
        reply_to=tuple(fields["reply-to"]),
        sender=tuple(fields["sender"]),
        return_path=tuple(fields["return-path"]),
        unreadable=tuple(dict.fromkeys(unreadable)),
        receiver=authentication[0] if authentication else None,
        earlier_hops=tuple(authentication[1:]),
        arc_hops=arc,
    )
