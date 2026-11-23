"""Validate real handler responses against api/openapi.yaml."""

from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

SPEC_PATH = Path(__file__).resolve().parents[3] / "api" / "openapi.yaml"
_ROOT = "urn:phishai:openapi"
METHODS = ("get", "post", "put", "patch", "delete")


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


@cache
def spec() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(SPEC_PATH.read_text())
    return loaded


@cache
def _registry() -> Registry[Any]:
    resource = Resource.from_contents(spec(), default_specification=DRAFT202012)
    registry: Registry[Any] = Registry().with_resource(_ROOT, resource)
    return registry


def operations() -> dict[str, tuple[str, str]]:
    """operationId -> (HTTP method, path template)."""
    found: dict[str, tuple[str, str]] = {}
    for path, item in spec()["paths"].items():
        for method in METHODS:
            if method in item:
                found[item[method]["operationId"]] = (method.upper(), path)
    return found


def documented_statuses(operation_id: str) -> set[int]:
    method, path = operations()[operation_id]
    return {int(code) for code in spec()["paths"][path][method.lower()]["responses"]}


def _resolve(pointer: str) -> tuple[str, dict[str, Any]]:
    node: Any = spec()
    for token in pointer.strip("/").split("/"):
        node = node[token.replace("~1", "/").replace("~0", "~")]
    if "$ref" in node:
        return _resolve(node["$ref"].removeprefix("#"))
    return pointer, node


def validate_schema(pointer: str, body: object) -> None:
    validator = Draft202012Validator(
        {"$ref": f"{_ROOT}#{pointer}"}, registry=_registry(), format_checker=FormatChecker()
    )
    validator.validate(body)


def validate_response(operation_id: str, status: int, content_type: str, body: object) -> None:
    """Raise AssertionError or ValidationError unless the response matches the contract."""
    method, path = operations()[operation_id]
    assert status in documented_statuses(operation_id), f"{operation_id} never returns {status}"
    pointer, response = _resolve(f"/paths/{_escape(path)}/{method.lower()}/responses/{status}")
    media = response.get("content", {})
    assert content_type in media, f"{operation_id} {status} is not documented as {content_type}"
    validate_schema(f"{pointer}/content/{_escape(content_type)}/schema", body)


def validate_problem(body: object) -> None:
    validate_schema("/components/schemas/Problem", body)
