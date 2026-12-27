"""Names people type (phishai.domain.teams.names): shown to others, printed and exported,
so nothing in one can hide, reorder or break the text around it."""

import pytest

from phishai.domain.teams.names import MAX_NAME_CHARS, clean_name


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("  Rosa   Marín ", "Rosa Marín"),
        ("O'Neill & Sons", "O'Neill & Sons"),
        ("Cafe\u0301", "Caf\u00e9"),  # composed, so equal names are equal
        (
            "\u0639\u0644\u06cc\u200c\u0631",
            "\u0639\u0644\u06cc\u200c\u0631",
        ),  # a joiner between letters is spelling
        ("=2+2", "=2+2"),  # the export makes it safe, the name stays as typed
    ],
)
def test_a_name_is_kept_as_typed_but_for_its_spaces(typed: str, kept: str) -> None:
    assert clean_name(typed) == kept


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "a\nb",
        "a\x00b",
        "a\x7fb",
        "\u202eevil",  # right to left override
        "a\u2066b",
        "a\u200bb",  # zero width space
        "\ufeffa",
        "a\u2028b",
        "\u200d",
        "a\u200d",
        "1\u200c2",
        "a\ue000b",
        "\u0301",  # a mark on nothing
        "x" * (MAX_NAME_CHARS + 1),
    ],
)
def test_a_name_that_hides_or_breaks_text_is_refused(typed: str) -> None:
    with pytest.raises(ValueError, match="name"):
        clean_name(typed)


def test_a_lone_surrogate_is_refused() -> None:
    with pytest.raises(ValueError, match="name"):
        clean_name("a\ud800b")
