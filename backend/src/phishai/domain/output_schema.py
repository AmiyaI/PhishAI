"""Pieces of the JSON schemas sent to Bedrock structured output.

Claude's structured output does not enforce string or array lengths (minLength, maxLength,
minItems), so a reply can obey the schema and still fail the Pydantic validation that
follows. Every such rule is therefore stated in the field's description, in these exact
words, and tests/unit/test_schema_parity.py fails on any field that leaves one out. A reply
that still breaks one is sent back once with the reason (the Bedrock adapter).
"""

from collections.abc import Iterable
from typing import Any, get_args

from pydantic import BaseModel

NON_EMPTY = "Never empty."
# Stands in for any part of a validation error's location that is not a name this code
# defined. Pydantic's location for an extra key (`extra_forbidden`) is the key itself,
# which the model wrote, so it may carry any text, even pasted analyzer content.
UNEXPECTED_FIELD = "<unexpected field>"

# Where a schema check failed (field path, with aliases) and its rule, such as
# (("content", "WebContent", "submitLabel"), "string_too_short"). Never the value, and
# never a key the model wrote: any other name is UNEXPECTED_FIELD. Here, not with the
# errors that carry it (phishai.domain.errors), because validation reads it: what
# validation imports is fingerprinted (phishai.domain.content_rules), and errors are not
# content.
SchemaProblem = tuple[tuple[str | int, ...], str]


def at_most(characters: int) -> str:
    return f"At most {characters} characters."


def text(description: str | None = None, *, max_chars: int | None = None) -> dict[str, Any]:
    """A required, non-empty string field, with its rules stated for the model."""
    words = [description] if description else []
    words.append(NON_EMPTY)
    if max_chars is not None:
        words.append(at_most(max_chars))
    return {"type": "string", "description": " ".join(words)}


def field_names(model: type[BaseModel]) -> frozenset[str]:
    """Every name a validation error's location can hold for `model`: the field names and
    aliases of it and of every model it contains, and those models' class names (Pydantic
    names the branch of a union of models by its class)."""
    names: set[str] = set()
    seen: set[type[BaseModel]] = set()

    def visit(annotation: Any) -> None:
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            if annotation in seen:
                return
            seen.add(annotation)
            names.add(annotation.__name__)
            for name, field in annotation.model_fields.items():
                names.update(n for n in (name, field.alias) if n)
                visit(field.annotation)
        for argument in get_args(annotation):
            visit(argument)

    visit(model)
    return frozenset(names)


def safe_location(loc: Iterable[str | int], known: frozenset[str]) -> tuple[str | int, ...]:
    """A validation error's location with every part that is not an index or a known name
    replaced by UNEXPECTED_FIELD, so it is safe to log and to quote back to the model."""
    return tuple(
        part if isinstance(part, int) or part in known else UNEXPECTED_FIELD for part in loc
    )
