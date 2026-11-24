"""Pieces of the JSON schemas sent to Bedrock structured output.

Claude's structured output does not enforce string or array lengths (minLength, maxLength,
minItems), so a reply can obey the schema and still fail the Pydantic validation that
follows. Every such rule is therefore stated in the field's description, in these exact
words, and tests/unit/test_schema_parity.py fails on any field that leaves one out. A reply
that still breaks one is sent back once with the reason (the Bedrock adapter).
"""

from typing import Any

NON_EMPTY = "Never empty."


def at_most(characters: int) -> str:
    return f"At most {characters} characters."


def text(description: str | None = None, *, max_chars: int | None = None) -> dict[str, Any]:
    """A required, non-empty string field, with its rules stated for the model."""
    words = [description] if description else []
    words.append(NON_EMPTY)
    if max_chars is not None:
        words.append(at_most(max_chars))
    return {"type": "string", "description": " ".join(words)}
