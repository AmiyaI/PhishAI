"""The check that the end to end shards ran the whole listed suite (check_e2e_coverage.py).

Run: pytest .github/scripts/test_check_e2e_coverage.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import check_e2e_coverage


def _test(project: str, ran: bool) -> dict[str, Any]:
    return {"projectName": project, "results": [{"status": "passed"}] if ran else []}


def _report(tests: dict[tuple[str, int, str], list[str]], ran: bool, describe: str | None = None) -> dict[str, Any]:
    """A Playwright JSON report: (file, line, title) -> the projects that hold that test."""
    files: dict[str, list[dict[str, Any]]] = {}
    for (file, line, title), projects in tests.items():
        spec = {"title": title, "file": file, "line": line, "column": 1, "id": f"{file}-{line}-{projects[0]}", "tests": [_test(p, ran) for p in projects]}
        files.setdefault(file, []).append(spec)
    suites = []
    for file, specs in files.items():
        if describe:
            suites.append({"title": file, "file": file, "specs": [], "suites": [{"title": describe, "file": file, "specs": specs}]})
        else:
            suites.append({"title": file, "file": file, "specs": specs})
    return {"suites": suites}


SUITE = {("a.spec.ts", 3, "one"): ["desktop", "phone"], ("b.spec.ts", 5, "two"): ["desktop"]}


def test_a_run_of_every_listed_test_passes() -> None:
    assert check_e2e_coverage.problems(_report(SUITE, ran=False), _report(SUITE, ran=True)) == []


def test_a_test_no_shard_ran_is_caught() -> None:
    ran = {("a.spec.ts", 3, "one"): ["desktop"], ("b.spec.ts", 5, "two"): ["desktop"]}
    assert check_e2e_coverage.problems(_report(SUITE, ran=False), _report(ran, ran=True)) == [
        "[phone] a.spec.ts:3 one is listed but no shard ran it"
    ]


def test_a_test_two_shards_ran_is_caught() -> None:
    merged = _report(SUITE, ran=True)
    merged["suites"].append(_report({("b.spec.ts", 5, "two"): ["desktop"]}, ran=True)["suites"][0])
    assert check_e2e_coverage.problems(_report(SUITE, ran=False), merged) == ["[desktop] b.spec.ts:5 two ran in 2 shards"]


def test_a_test_outside_the_listed_suite_is_caught() -> None:
    ran = {**SUITE, ("c.spec.ts", 1, "extra"): ["desktop"]}
    assert check_e2e_coverage.problems(_report(SUITE, ran=False), _report(ran, ran=True)) == [
        "[desktop] c.spec.ts:1 extra ran but is not in the listed suite"
    ]


def test_a_test_with_no_result_is_caught() -> None:
    assert "[desktop] b.spec.ts:5 two is in the merged report with no result" in check_e2e_coverage.problems(
        _report(SUITE, ran=False), _report(SUITE, ran=False)
    )


def test_an_empty_listing_is_caught() -> None:
    assert check_e2e_coverage.problems({"suites": []}, {"suites": []}) == ["the listed suite holds no tests"]


def test_describe_blocks_are_part_of_a_tests_identity() -> None:
    listed = _report(SUITE, ran=False, describe="group")
    assert check_e2e_coverage.problems(listed, _report(SUITE, ran=True, describe="group")) == []
    assert len(check_e2e_coverage.problems(listed, _report(SUITE, ran=True, describe="other"))) == 6


def test_spec_ids_are_not_compared() -> None:
    # The JSON reporter names a spec by whichever project's test it saw first.
    merged = _report(SUITE, ran=True)
    for suite in merged["suites"]:
        for spec in suite["specs"]:
            spec["id"] = "different"
    assert check_e2e_coverage.problems(_report(SUITE, ran=False), merged) == []


def test_main_prints_the_counts_per_project_and_fails_on_a_gap(tmp_path: Path, capsys) -> None:
    listed, merged = tmp_path / "listed.json", tmp_path / "merged.json"
    listed.write_text(json.dumps(_report(SUITE, ran=False)))
    merged.write_text(json.dumps(_report(SUITE, ran=True)))
    assert check_e2e_coverage.main(listed, merged) == 0
    out = capsys.readouterr().out
    assert "desktop" in out and "total                                  3       3" in out
    merged.write_text(json.dumps(_report({("a.spec.ts", 3, "one"): ["desktop"]}, ran=True)))
    assert check_e2e_coverage.main(listed, merged) == 1
