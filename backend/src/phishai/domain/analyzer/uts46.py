"""UTS 46 processing of a domain, with the settings the WHATWG URL Standard gives browsers.

"Domain to ASCII" in the URL Standard runs UTS 46 ToASCII with CheckHyphens, VerifyDnsLength
and UseSTD3ASCIIRules off and CheckBidi, CheckJoiners and nontransitional processing on.
Nontransitional matters for phishing: the deviation characters (sharp s, final sigma, the
zero width joiners) are kept, so `americanexpreß.com` is the host `xn--americanexpre-ndb.com`
in every current browser, never `americanexpress.com` as IDNA 2003 (the standard library's
`encodings.idna`) would read it.

The mapping is Unicode's NFKC case folding with UTS 46's own data where it differs: the
characters UTS 46 ignores and the ones it disallows although NFKC would map them, both taken
from Node's URL parser (ICU) code point by code point. How that was measured, and the table
of hosts held to it, is in tests/fixtures/whatwg_hosts.json. Two kinds of host cannot be read
here with certainty and raise `UnverifiableHostError`: a character this Python's Unicode
database does not know (a browser on a newer Unicode may accept it), a zero width
non-joiner outside the one context checked (after a virama), and a label that breaks the
Bidi Rule (browsers refuse most, not all). Callers never attribute such a
host to anyone and flag it.
"""

import unicodedata
from functools import lru_cache

# What UTS 46 removes ("ignored" in its mapping table).
_IGNORED = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200B),
    (0x2060, 0x2064),
    (0x206A, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0100, 0xE01EF),
)
# Assigned characters UTS 46 disallows although their category and NFKC form would pass:
# ideographic description characters and the object and replacement characters.
_DISALLOWED = (
    (0x2FF0, 0x2FFF),
    (0x31EF, 0x31EF),
    (0xFFFC, 0xFFFD),
)
_FULL_STOPS = frozenset("\u3002\uff0e\uff61")  # read as "." before anything else
_DEVIATIONS = frozenset("\u00df\u03c2\u200c\u200d")  # kept by nontransitional processing
_SPECIAL = {"\u1e9e": "\u00df"}  # capital sharp s maps to sharp s, not to "ss"
_ZWNJ, _ZWJ = "\u200c", "\u200d"
_VIRAMA = 9  # canonical combining class
_REFUSED_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Zl", "Zp", "Zs"})
# The URL Standard's forbidden domain code points among ASCII.
FORBIDDEN_DOMAIN = frozenset([chr(c) for c in range(0x20)] + list(" #/:<>?@[\\]^|%\x7f"))
_RTL = frozenset({"R", "AL"})
_BIDI_LTR_ALLOWED = frozenset({"L", "EN", "ES", "CS", "ET", "ON", "BN", "NSM"})
_BIDI_RTL_ALLOWED = frozenset({"R", "AL", "AN", "EN", "ES", "CS", "ET", "ON", "BN", "NSM"})


class Uts46Error(ValueError):
    """A browser refuses this domain."""


class UnverifiableHostError(ValueError):
    """The domain may be valid for a browser, but its host cannot be computed with certainty."""


def _in(ranges: tuple[tuple[int, int], ...], code: int) -> bool:
    return any(low <= code <= high for low, high in ranges)


@lru_cache(maxsize=4096)
def _map(ch: str) -> str:
    """UTS 46 step 1 (Map) for one non-ASCII code point."""
    code = ord(ch)
    if _in(_IGNORED, code):
        return ""
    if ch in _FULL_STOPS:
        return "."
    if ch in _DEVIATIONS:
        return ch
    if ch in _SPECIAL:
        return _SPECIAL[ch]
    category = unicodedata.category(ch)
    if category == "Cn":
        raise UnverifiableHostError("a character this Unicode database does not know")
    if category in _REFUSED_CATEGORIES or _in(_DISALLOWED, code):
        raise Uts46Error("a disallowed character")
    mapped = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", ch).casefold())
    for out in mapped:
        # A character that folds to a full stop or to forbidden ASCII is disallowed
        # (UTS 46 never lets a mapping split a label or add a delimiter).
        if out == "." or out in _FULL_STOPS or out in FORBIDDEN_DOMAIN:
            raise Uts46Error("a character that maps to a delimiter")
        if not out.isascii() and unicodedata.category(out) in _REFUSED_CATEGORIES:
            raise Uts46Error("a character that maps to a disallowed one")
    return mapped


def _check_joiners(label: str) -> None:
    for index, ch in enumerate(label):
        if ch not in (_ZWNJ, _ZWJ):
            continue
        before = label[index - 1] if index else ""
        if before and unicodedata.combining(before) == _VIRAMA:
            continue
        if ch == _ZWJ:
            raise Uts46Error("a zero width joiner outside its context")
        # ZWNJ is also valid between joining letters (RFC 5892 A.1), which is not checked.
        raise UnverifiableHostError("a zero width non-joiner")


def _bidi_ok(label: str) -> bool:
    """The Bidi Rule of RFC 5893 section 2, for a label of a domain with right to left text."""
    if not label:
        return True
    classes = [unicodedata.bidirectional(ch) for ch in label]
    first = classes[0]
    trailing = list(classes)
    while trailing and trailing[-1] == "NSM":
        trailing.pop()
    last = trailing[-1] if trailing else first
    if first in _RTL:  # rules 2, 3 and 4
        return (
            all(c in _BIDI_RTL_ALLOWED for c in classes)
            and last in {"R", "AL", "EN", "AN"}
            and not ("EN" in classes and "AN" in classes)
        )
    # Rule 1, then rules 5 and 6.
    return first == "L" and all(c in _BIDI_LTR_ALLOWED for c in classes) and last in {"L", "EN"}


def _validate(label: str) -> None:
    if unicodedata.normalize("NFC", label) != label:
        raise Uts46Error("a label that is not in normal form")
    if label and unicodedata.category(label[0]).startswith("M"):
        raise Uts46Error("a label that starts with a combining mark")
    _check_joiners(label)


def _validate_decoded(label: str) -> None:
    """A decoded A-label must hold something non-ASCII, and only characters that UTS 46
    keeps as they are (a mapped or disallowed one could never have been encoded)."""
    if label.isascii():
        raise Uts46Error("an A-label of ASCII text")
    for ch in label:
        if ch.isascii():
            kept = ch == ch.lower() and ch != "." and ch not in FORBIDDEN_DOMAIN
        else:
            kept = _map(ch) == ch
        if not kept:
            raise Uts46Error("an A-label of characters UTS 46 would map or refuse")
    _validate(label)


def to_ascii(domain: str) -> tuple[str, str, bool]:
    """(A-label form, U-label form, any punycode label invalid) of a non-ASCII domain.

    Raises Uts46Error where a browser refuses the domain and UnverifiableHostError where
    its host cannot be computed with certainty. An ASCII "xn--" label that does not decode
    is reported in the third value rather than raised: callers flag it.
    """
    mapped = "".join(ch.lower() if ch.isascii() else _map(ch) for ch in domain)
    labels = unicodedata.normalize("NFC", mapped).split(".")
    ascii_labels: list[str] = []
    unicode_labels: list[str] = []
    invalid_punycode = False
    for label in labels:
        if label.isascii():
            shown = label
            if label.startswith("xn--"):
                try:
                    shown = label[4:].encode("ascii").decode("punycode")
                    _validate_decoded(shown)
                except UnicodeError, Uts46Error, UnverifiableHostError:
                    invalid_punycode, shown = True, label
            ascii_labels.append(label)
            unicode_labels.append(shown)
            continue
        _validate(label)
        ascii_labels.append("xn--" + label.encode("punycode").decode("ascii"))
        unicode_labels.append(label)
    bidi = any(unicodedata.bidirectional(ch) in {"R", "AL", "AN"} for ch in "".join(unicode_labels))
    if bidi and not all(_bidi_ok(label) for label in unicode_labels):
        # Browsers refuse most such hosts, but not every one (their Unicode is newer).
        raise UnverifiableHostError("a label that breaks the Bidi Rule")
    return ".".join(ascii_labels), ".".join(unicode_labels), invalid_punycode
