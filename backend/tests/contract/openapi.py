"""Validate real handler responses against api/openapi.yaml: status, media type, body, headers."""

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

SPEC_PATH = Path(__file__).resolve().parents[3] / "api" / "openapi.yaml"
CONTRACT_VERSION = "1.10.0"
PROBLEM_JSON = "application/problem+json"
_ROOT = "urn:phishai:openapi"
METHODS = ("get", "post", "put", "patch", "delete")
# Problem codes whose responses must say when to retry.
RETRY_AFTER_CODES = frozenset({"quota_exceeded", "service_unavailable"})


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


def _responses(operation_id: str) -> dict[str, Any]:
    method, path = operations()[operation_id]
    responses: dict[str, Any] = spec()["paths"][path][method.lower()]["responses"]
    return responses


def documented_statuses(operation_id: str) -> set[int]:
    """The explicitly listed status codes (the `default` response is not a status)."""
    return {int(code) for code in _responses(operation_id) if code != "default"}


def has_default_response(operation_id: str) -> bool:
    return "default" in _responses(operation_id)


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


def _header_value(schema: Mapping[str, Any], raw: str) -> object:
    return int(raw) if schema.get("type") == "integer" and raw.lstrip("-").isdigit() else raw


def validate_response(
    operation_id: str,
    status: int,
    content_type: str,
    body: object,
    headers: Mapping[str, str] | None = None,
) -> None:
    """Raise AssertionError or ValidationError unless the response matches the contract.

    A status that is not listed must be covered by the operation's `default` response.
    Problem bodies must also use the type URN for their code and repeat the HTTP status,
    quota_exceeded and service_unavailable must carry a valid Retry-After header, and only
    quota_exceeded carries (and always carries) the quota member, and only pool_exhausted
    the pool member.
    """
    method, path = operations()[operation_id]
    key = str(status) if status in documented_statuses(operation_id) else "default"
    assert key != "default" or has_default_response(operation_id), (
        f"{operation_id} never returns {status}"
    )
    pointer, response = _resolve(f"/paths/{_escape(path)}/{method.lower()}/responses/{key}")
    media = response.get("content", {})
    assert content_type in media, f"{operation_id} {status} is not documented as {content_type}"
    validate_schema(f"{pointer}/content/{_escape(content_type)}/schema", body)

    present = {k.lower(): v for k, v in (headers or {}).items()}
    for name, header in response.get("headers", {}).items():
        if name.lower() in present:
            schema = header["schema"]
            validate_schema(
                f"{pointer}/headers/{_escape(name)}/schema",
                _header_value(schema, present[name.lower()]),
            )
    if content_type == PROBLEM_JSON:
        assert isinstance(body, dict)
        assert body["status"] == status
        assert body["type"] == f"urn:phishai:problem:{body['code']}"
        if body["code"] in RETRY_AFTER_CODES:
            assert "retry-after" in present, f"{body['code']} without Retry-After"
        assert ("quota" in body) == (body["code"] == "quota_exceeded"), (
            f"{body['code']} with quota {body.get('quota')!r}"
        )
        practice_codes = {"pool_exhausted", "out_of_practice"}
        assert ("practice" in body) == (body["code"] in practice_codes), (
            f"{body['code']} with practice {body.get('practice')!r}"
        )


def validate_problem(body: object) -> None:
    validate_schema("/components/schemas/Problem", body)
