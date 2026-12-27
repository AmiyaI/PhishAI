"""The names people type for a team and for themselves."""

import unicodedata

MAX_NAME_CHARS = 60
# Joiners are part of how some languages are spelt, so they are kept between two letters
# or marks, and refused anywhere else, where nothing would show them.
_JOINERS = frozenset("\u200c\u200d")
# Control, format, private, surrogate and unassigned characters, line and paragraph
# separators: none of them shows, and some reorder or hide the text around them.
_REFUSED = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})


def _joins(name: str, at: int) -> bool:
    around = name[at - 1 : at] + name[at + 1 : at + 2]
    return len(around) == 2 and all(unicodedata.category(c)[0] in "LM" for c in around)  # noqa: PLR2004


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
        if unicodedata.category(character) in _REFUSED:
            raise ValueError("a name cannot hold control or invisible characters")
    return name
