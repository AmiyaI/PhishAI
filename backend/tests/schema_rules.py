"""Checks for JSON schemas sent to Bedrock structured output."""

from collections.abc import Iterator, Mapping
from typing import Any

from phishai.domain.output_schema import NON_EMPTY, at_most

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


# The model-facing schema against the validator ----------------------------------------
#
# Bedrock structured output for Claude does not enforce minLength, maxLength or array
# length constraints, so the schema sent to the model can be looser than the Pydantic
# model that validates its reply. Where it is, the reply can fail validation although the
# model obeyed its schema. Each such field must at least say so to the model in its
# description (NON_EMPTY), and validation failures are then corrected once
# (phishai.adapters.bedrock). This walk finds every gap, so a new field cannot add one.

# Constraints the model-facing schema cannot carry, and keys it can.
_LENGTH_KEYS = ("minLength", "maxLength", "minItems", "maxItems", "pattern")


def _resolve(node: Mapping[str, Any], defs: Mapping[str, Any]) -> Mapping[str, Any]:
    while "$ref" in node:
        node = defs[node["$ref"].rsplit("/", 1)[1]]
    return node


def _branches(node: Mapping[str, Any], defs: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    options = node.get("anyOf") or node.get("oneOf")
    if not options:
        return [_resolve(node, defs)]
    resolved = [_resolve(option, defs) for option in options]
    return [option for option in resolved if option.get("type") != "null"]


def schema_gaps(
    facing: Mapping[str, Any],
    validator: Mapping[str, Any],
    *,
    empty_means_absent: frozenset[str] = frozenset(),
    path: str = "",
) -> list[str]:
    """Every place where a reply valid under `facing` can fail `validator` (a Pydantic
    model's JSON schema, by alias), unless the field's description says so (NON_EMPTY).
    Optional strings in `empty_means_absent` are dropped when empty before validation."""
    defs = validator.get("$defs", {})
    gaps: list[str] = []
    candidates = _branches(validator, defs)
    if facing.get("type") == "object":
        keys = set(facing.get("properties", {}))
        # The validator's shape for this object: it knows every field the model may send
        # and needs no field the model is not offered.
        matching = [
            c
            for c in candidates
            if keys <= set(c.get("properties", {})) and set(c.get("required", [])) <= keys
        ]
        if len(matching) != 1:
            return [f"{path or '<root>'}: no single validator shape has fields {sorted(keys)}"]
        shape = matching[0]
        required = set(facing.get("required", []))
        for name in set(shape.get("required", [])) - required:
            gaps.append(f"{path}.{name}: required by the validator, optional for the model")
        for name, sub in facing["properties"].items():
            target = {**shape["properties"][name], "$defs": defs}
            optional = name not in required
            gaps += schema_gaps(
                sub,
                target,
                empty_means_absent=empty_means_absent,
                path=f"{path}.{name}" if path else name,
            )
            if optional and name in empty_means_absent:
                gaps = [g for g in gaps if not g.startswith(f"{path}.{name}: must be non-empty")]
        return gaps
    [shape] = candidates if len(candidates) == 1 else [candidates[0]]
    if facing.get("type") == "array":
        gaps += _length_gaps(facing, shape, path)
        return gaps + schema_gaps(
            facing["items"],
            {**_resolve(shape.get("items", {}), defs), "$defs": defs},
            empty_means_absent=empty_means_absent,
            path=f"{path}[]",
        )
    if "enum" in facing:
        allowed = set(_resolve(shape, defs).get("enum", facing["enum"]))
        if extra := set(facing["enum"]) - allowed:
            gaps.append(f"{path}: the model may send {sorted(extra)}, which validation rejects")
    return gaps + _length_gaps(facing, shape, path)


def _length_gaps(facing: Mapping[str, Any], shape: Mapping[str, Any], path: str) -> list[str]:
    gaps = []
    description = facing.get("description", "")
    for key in _LENGTH_KEYS:
        if key not in shape or facing.get(key) == shape[key]:
            continue
        if key in ("minLength", "minItems") and shape[key] == 1 and NON_EMPTY in description:
            continue
        if key == "maxLength" and at_most(shape[key]) in description:
            continue
        rule = "non-empty" if key in ("minLength", "minItems") else "limited"
        gaps.append(f"{path}: must be {rule} ({key}={shape[key]}), not said to the model")
    return gaps
