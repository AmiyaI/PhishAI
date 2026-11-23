"""Analyzer tools offered to the model. Each is a pure function over strings.

Tools that inspect the pasted message take no input: they always read the
message the learner submitted, so the model can neither rewrite it nor make a
tool read anything else.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from phishai.domain.analyzer.headers import parse_email_headers
from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.urls import MAX_URL_LENGTH, extract_urls, parse_url


class ToolInputError(ValueError):
    """The model asked for an unknown tool or sent input that does not match its schema."""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]


_NO_INPUT: Mapping[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="extract_urls",
        description="List the distinct URLs that appear in the submitted message.",
        input_schema=_NO_INPUT,
    ),
    ToolSpec(
        name="parse_url",
        description=(
            "Parse one URL: scheme, host, registrable domain, IP literal host, userinfo "
            "trick, subdomain depth, embedded domain, punycode or mixed script host, "
            "suspicious TLD. Does not visit the URL."
        ),
        input_schema={
            "type": "object",
            "properties": {"url": {"type": "string", "description": "The URL to parse."}},
            "required": ["url"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="compare_link_text",
        description=(
            "For every HTML or Markdown link in the submitted message, compare the domain "
            "shown in the link text with the domain of the real target."
        ),
        input_schema=_NO_INPUT,
    ),
    ToolSpec(
        name="parse_email_headers",
        description=(
            "Read email headers in the submitted message: From, Reply-To and Return-Path "
            "alignment, display name spoofing, and SPF, DKIM and DMARC results."
        ),
        input_schema=_NO_INPUT,
    ),
)


def _expect_no_input(tool_input: Mapping[str, object]) -> None:
    if tool_input:
        raise ToolInputError("this tool takes no input")


def run_tool(name: str, tool_input: Mapping[str, object], content: str) -> dict[str, Any]:
    """Run one tool against the submitted content and return a JSON-ready result."""
    match name:
        case "extract_urls":
            _expect_no_input(tool_input)
            return {"urls": extract_urls(content)}
        case "parse_url":
            url = tool_input.get("url")
            if set(tool_input) != {"url"} or not isinstance(url, str):
                raise ToolInputError("parse_url takes exactly one string field, url")
            if len(url) > MAX_URL_LENGTH:
                raise ToolInputError("url is too long")
            return parse_url(url).model_dump(mode="json")
        case "compare_link_text":
            _expect_no_input(tool_input)
            return {"links": [link.model_dump(mode="json") for link in compare_link_text(content)]}
        case "parse_email_headers":
            _expect_no_input(tool_input)
            return parse_email_headers(content).model_dump(mode="json")
        case _:
            raise ToolInputError("unknown tool")
