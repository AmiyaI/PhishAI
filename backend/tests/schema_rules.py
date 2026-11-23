"""Checks for JSON schemas sent to Bedrock structured output."""

from collections.abc import Iterator, Mapping
from typing import Any

MAX_OPTIONAL_PROPERTIES = 12


def _objects(schema: Any) -> Iterator[Mapping[str, Any]]:
    if isinstance(schema, Mapping):
        if schema.get("type") == "object":
            yield schema
        for value in schema.values():
            yield from _objects(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _objects(item)


def assert_structured_output_schema(schema: Mapping[str, Any]) -> None:
    optional = 0
    objects = list(_objects(schema))
    assert objects, "schema has no objects"
    for obj in objects:
        assert obj.get("additionalProperties") is False, obj
        properties = obj.get("properties", {})
        required = set(obj.get("required", []))
        assert required <= set(properties), obj
        optional += len(set(properties) - required)
    assert optional <= MAX_OPTIONAL_PROPERTIES
