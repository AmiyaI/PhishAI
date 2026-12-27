"""The names people type for a team and for themselves."""

import unicodedata

MAX_NAME_CHARS = 60
# Joiners are part of how some languages are spelt, so they are kept between two letters
# or marks, and refused anywhere else, where nothing would show them.
_JOINERS = frozenset("\u200c\u200d")
# Characters that are letters or signs by category and show nothing: the Hangul, Khmer and
# musical fillers, the Braille blank and the combining grapheme joiner. A name of them alone
# would be an empty row on a report.
_BLANK = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\U0001d159")
# Variation selectors choose how the character before them looks (an emoji, a form of an
# ideograph in a Japanese name), so each belongs directly after one that shows.
_SELECTORS = frozenset(
    chr(c)
    for first, last in ((0x180B, 0x180D), (0x180F, 0x180F), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
    for c in range(first, last + 1)
)
# Control, format, private, surrogate and unassigned characters, line and paragraph
# separators: none of them shows, and some reorder or hide the text around them.
_REFUSED = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})


def _joins(name: str, at: int) -> bool:
    around = name[at - 1 : at] + name[at + 1 : at + 2]
    return len(around) == 2 and all(unicodedata.category(c)[0] in "LM" for c in around)  # noqa: PLR2004


def _selects(name: str, at: int) -> bool:
    return at > 0 and unicodedata.category(name[at - 1])[0] not in "MZ"


def clean_name(typed: str) -> str:
    """The name to store: composed (NFC), with single spaces. Raises ValueError, whose text
    never repeats the name."""
    # Each space separator as one space; other white space (a line break, a tab) is a
    # control character and refused below.
    spaced = "".join(" " if unicodedata.category(c) == "Zs" else c for c in typed)
    name = unicodedata.normalize("NFC", " ".join(filter(None, spaced.split(" "))))
    if not name:
        raise ValueError("a name needs at least one character")
    if len(name) > MAX_NAME_CHARS:
        raise ValueError(f"a name has at most {MAX_NAME_CHARS} characters")
    if unicodedata.category(name[0])[0] == "M":
        raise ValueError("a name starts with a letter, a number or a sign")
    for at, character in enumerate(name):
        if character in _JOINERS and _joins(name, at):
            continue
        if character in _SELECTORS and _selects(name, at):
            continue
        if character in _BLANK | _SELECTORS or unicodedata.category(character) in _REFUSED:
            raise ValueError("a name cannot hold control or invisible characters")
    return name
