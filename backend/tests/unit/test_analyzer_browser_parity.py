"""The host the analyzer attributes a URL to is the host a browser connects to, or none.

tests/fixtures/whatwg_hosts.json holds what Node's WHATWG URL parser returns for each input
(its note says how it was produced). For every row the analyzer either reads exactly that
host or refuses the URL: reports it unreadable, or reads it but attributes it to nobody
(`UrlReport.attributable` is false, so no company is named and the summary is false).
"""

import json
from pathlib import Path
from typing import Any

import pytest

from phishai.domain.analyzer.urls import parse_url

TABLE = Path(__file__).resolve().parents[1] / "fixtures" / "whatwg_hosts.json"
ROWS: list[dict[str, Any]] = json.loads(TABLE.read_text())["rows"]


def _browser_host(host: str | None) -> str | None:
    """Node's hostname without an IPv6 literal's brackets or the final dot of a fully
    qualified name, which reaches the same DNS name."""
    return host.strip("[]").removesuffix(".") if host else None


def test_the_table_is_large_and_varied() -> None:
    assert len(ROWS) >= 60
    assert any(row["host"] is None for row in ROWS)
    assert any(not row["input"].isascii() for row in ROWS)


@pytest.mark.parametrize("row", ROWS, ids=[repr(r["input"])[:40] for r in ROWS])
def test_the_analyzer_reads_the_browsers_host_or_refuses(row: dict[str, Any]) -> None:
    report = parse_url(row["input"])
    expected = _browser_host(row["host"])
    refused = not report.valid or not report.attributable
    if report.valid and report.host == expected:
        return
    assert refused, (row["input"], report.host, expected)
    if expected is None:
        return
    # A refused URL a browser would open is still checked: it never counts as a company's.
    assert not report.attributable


def test_every_ascii_host_a_browser_reads_is_read_exactly() -> None:
    """Refusal is the exception: written in ASCII, the host is read exactly, except for the
    two forms a DNS name cannot have (an empty label, a character outside LDH and "_")."""
    refused_by_design = {"https://a..b.com/", "https://a!b.com/"}
    for row in ROWS:
        expected = _browser_host(row["host"])
        if not row["input"].isascii() or expected is None or row["input"] in refused_by_design:
            continue
        report = parse_url(row["input"])
        assert report.valid, row["input"]
        assert report.host == expected, row["input"]


def test_a_host_written_outside_ascii_is_never_attributable() -> None:
    for row in ROWS:
        report = parse_url(row["input"])
        if report.valid and report.non_ascii:
            assert not report.attributable, row["input"]
