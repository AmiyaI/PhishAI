import pytest

from phishai.domain.analyzer.headers import parse_email_headers
from phishai.domain.analyzer.links import compare_link_text
from phishai.domain.analyzer.tools import TOOL_SPECS, ToolInputError, run_tool

HEADERS = """\
Return-Path: <bounce@mailer.bulk-sender.test>
Authentication-Results: mx.recipient.example; spf=fail smtp.mailfrom=bulk-sender.test;
 dkim=none; dmarc=fail header.from=fernhill.example
From: "Fernhill Savings" <alerts@fernhill.example>
Reply-To: help@fernhill-support.test
Subject: Action required

Body text here with https://fernhill-support.test/login
"""


def test_compare_link_text_flags_html_mismatch() -> None:
    html = '<p>Go to <a href="https://evil.test/login">https://fernhill.example/login</a></p>'
    [link] = compare_link_text(html)
    assert link.text == "https://fernhill.example/login"
    assert link.href == "https://evil.test/login"
    assert link.text_domain == "fernhill.example"
    assert link.href_domain == "evil.test"
    assert link.mismatch


def test_compare_link_text_handles_markdown_and_plain_labels() -> None:
    md = "[fernhill.example](https://fernhill.example/a) and [Click here](https://evil.test/x)"
    first, second = compare_link_text(md)
    assert not first.mismatch
    assert second.text_domain is None
    assert not second.mismatch
    assert second.href_domain == "evil.test"


def test_compare_link_text_ignores_anchors_without_href_and_nested_tags() -> None:
    html = '<a name="top">Top</a><a href="https://a.test/"><b>a.test</b> home</a>'
    [link] = compare_link_text(html)
    assert link.text == "a.test home"
    assert not link.mismatch


def test_compare_link_text_returns_empty_without_links() -> None:
    assert compare_link_text("no links here") == []


def test_compare_link_text_is_bounded() -> None:
    md = " ".join(f"[x{i}](https://a{i}.test/)" for i in range(100))
    assert len(compare_link_text(md)) == 50


def test_parse_email_headers_detects_mismatches_and_auth_failures() -> None:
    report = parse_email_headers(HEADERS)
    assert report.headers_found
    assert report.from_address == "alerts@fernhill.example"
    assert report.from_display_name == "Fernhill Savings"
    assert report.reply_to_address == "help@fernhill-support.test"
    assert report.return_path_address == "bounce@mailer.bulk-sender.test"
    assert report.reply_to_mismatch
    assert report.return_path_mismatch
    assert report.spf == "fail"
    assert report.dkim == "none"
    assert report.dmarc == "fail"


def test_parse_email_headers_matching_domains_and_passing_auth() -> None:
    text = (
        "Authentication-Results: mx.example; spf=pass; dkim=pass; dmarc=pass\n"
        "From: Tessera <billing@tesseracloud.example>\n"
        "Reply-To: support@help.tesseracloud.example\n"
        "Return-Path: <bounces@tesseracloud.example>\n\nHi"
    )
    report = parse_email_headers(text)
    assert not report.reply_to_mismatch
    assert not report.return_path_mismatch
    assert (report.spf, report.dkim, report.dmarc) == ("pass", "pass", "pass")


def test_display_name_spoofing_an_address_is_detected() -> None:
    report = parse_email_headers('From: "billing@tesseracloud.example" <x@evil.test>\n\nhi')
    assert report.display_name_address_mismatch


def test_parse_email_headers_without_headers() -> None:
    report = parse_email_headers("Hi Sam, are we still on for lunch?")
    assert not report.headers_found
    assert report.from_address is None
    assert report.spf is None


def test_tool_specs_are_closed_objects() -> None:
    names = {spec.name for spec in TOOL_SPECS}
    assert names == {"extract_urls", "parse_url", "compare_link_text", "parse_email_headers"}
    for spec in TOOL_SPECS:
        assert spec.input_schema["type"] == "object"
        assert spec.input_schema["additionalProperties"] is False


def test_run_tool_dispatches_against_the_submitted_content() -> None:
    assert run_tool("extract_urls", {}, HEADERS) == {
        "urls": ["https://fernhill-support.test/login"]
    }
    parsed = run_tool("parse_url", {"url": "https://x.evil.test/"}, HEADERS)
    assert parsed["registrableDomain"] == "evil.test"
    assert run_tool("parse_email_headers", {}, HEADERS)["spf"] == "fail"
    assert run_tool("compare_link_text", {}, "[a](https://b.test)") == {
        "links": [
            {
                "text": "a",
                "href": "https://b.test",
                "textDomain": None,
                "hrefDomain": "b.test",
                "mismatch": False,
            }
        ]
    }


@pytest.mark.parametrize(
    ("name", "tool_input"),
    [
        ("fetch_url", {}),
        ("parse_url", {}),
        ("parse_url", {"url": 5}),
        ("extract_urls", {"text": "smuggled"}),
    ],
)
def test_run_tool_rejects_unknown_tools_and_bad_input(
    name: str, tool_input: dict[str, object]
) -> None:
    with pytest.raises(ToolInputError):
        run_tool(name, tool_input, "content")
