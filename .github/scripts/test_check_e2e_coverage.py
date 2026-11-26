"""The check of a sharded end to end run against the suite (check_e2e_coverage.py).

Run: pytest .github/scripts/test_check_e2e_coverage.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import check_e2e_coverage as cov

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_SKIPS = REPO_ROOT / "frontend" / "e2e" / "expected-skips.json"

# (file, line, title) -> {project: status in a run}; "skipped" is a test that skipped.
Suite = dict[tuple[str, int, str], dict[str, str]]

SUITE: Suite = {
    ("a.spec.ts", 3, "one"): {"desktop": "expected", "phone": "expected"},
    ("a.spec.ts", 9, "desktop only"): {"desktop": "expected", "phone": "skipped"},
    ("b.spec.ts", 5, "two"): {"desktop": "flaky"},
}


def _report(suite: Suite, ran: bool, describe: str | None = None, shard: tuple[int, int] | None = None) -> dict[str, Any]:
    """A Playwright JSON report: a listing (no results) or a run."""
    files: dict[str, list[dict[str, Any]]] = {}
    for (file, line, title), projects in suite.items():
        tests = [
            {
                "projectName": project,
                "status": status if ran else "skipped",
                "results": [{"status": "skipped" if status == "skipped" else "passed"}] if ran else [],
            }
            for project, status in projects.items()
        ]
        files.setdefault(file, []).append({"title": title, "file": file, "line": line, "column": 1, "id": f"{file}-{line}", "tests": tests})
    suites = []
    for file, specs in files.items():
        if describe:
            suites.append({"title": file, "file": file, "specs": [], "suites": [{"title": describe, "file": file, "specs": specs}]})
        else:
            suites.append({"title": file, "file": file, "specs": specs})
    config = {"shard": {"current": shard[0], "total": shard[1]} if shard else None}
    return {"config": config, "suites": suites}


def _skips(suite: Suite) -> dict[str, Any]:
    return json.loads(cov.render_expected_skips(cov.skipped_in(_report(suite, ran=True))))


def _without(suite: Suite, *keys: tuple[str, int, str]) -> Suite:
    return {k: v for k, v in suite.items() if k not in keys}


# --- the merged run against the unsharded listing ---


def test_a_run_of_every_listed_test_passes() -> None:
    assert cov.coverage_problems(_report(SUITE, ran=False), _report(SUITE, ran=True)) == []


def test_a_test_that_did_not_run_is_caught() -> None:
    ran = {**SUITE, ("a.spec.ts", 3, "one"): {"desktop": "expected"}}
    assert cov.coverage_problems(_report(SUITE, ran=False), _report(ran, ran=True)) == ["[phone] a.spec.ts:3 one is listed but did not run"]


def test_a_test_that_ran_twice_is_caught() -> None:
    merged = _report(SUITE, ran=True)
    merged["suites"].append(_report({("b.spec.ts", 5, "two"): {"desktop": "expected"}}, ran=True)["suites"][0])
    assert cov.coverage_problems(_report(SUITE, ran=False), merged) == ["[desktop] b.spec.ts:5 two ran 2 times"]


def test_a_test_outside_the_listing_is_caught() -> None:
    ran = {**SUITE, ("c.spec.ts", 1, "extra"): {"desktop": "expected"}}
    assert cov.coverage_problems(_report(SUITE, ran=False), _report(ran, ran=True)) == ["[desktop] c.spec.ts:1 extra ran but is not listed"]


def test_a_test_with_no_result_is_caught() -> None:
    assert "[desktop] b.spec.ts:5 two has no result" in cov.coverage_problems(_report(SUITE, ran=False), _report(SUITE, ran=False))


def test_an_empty_listing_is_caught() -> None:
    assert cov.coverage_problems({"suites": []}, {"suites": []}) == ["the listing selects no tests"]


def test_describe_blocks_are_part_of_a_tests_identity() -> None:
    listed = _report(SUITE, ran=False, describe="group")
    assert cov.coverage_problems(listed, _report(SUITE, ran=True, describe="group")) == []
    assert len(cov.coverage_problems(listed, _report(SUITE, ran=True, describe="other"))) == 10


def test_spec_ids_are_not_compared() -> None:
    # The JSON reporter names a spec by whichever project's test it saw first.
    merged = _report(SUITE, ran=True)
    for suite in merged["suites"]:
        for spec in suite["specs"]:
            spec["id"] = "different"
    assert cov.coverage_problems(_report(SUITE, ran=False), merged) == []


# --- skips against frontend/e2e/expected-skips.json ---


def test_the_expected_skips_pass() -> None:
    assert cov.skip_problems(_report(SUITE, ran=True), _skips(SUITE)) == []


def test_a_test_whose_only_result_is_a_skip_fails_unless_it_is_expected() -> None:
    # It is listed, ran once and has a result, so coverage alone would accept it.
    ran = {**SUITE, ("a.spec.ts", 3, "one"): {"desktop": "skipped", "phone": "expected"}}
    assert cov.coverage_problems(_report(SUITE, ran=False), _report(ran, ran=True)) == []
    assert cov.skip_problems(_report(ran, ran=True), _skips(SUITE)) == [
        "[desktop] a.spec.ts › one skipped but is not in frontend/e2e/expected-skips.json"
    ]


def test_an_expected_skip_that_ran_fails() -> None:
    ran = {**SUITE, ("a.spec.ts", 9, "desktop only"): {"desktop": "expected", "phone": "expected"}}
    assert cov.skip_problems(_report(ran, ran=True), _skips(SUITE)) == [
        "[phone] a.spec.ts › desktop only is an expected skip in frontend/e2e/expected-skips.json but ran"
    ]


def test_an_expected_skip_that_is_gone_fails() -> None:
    ran = _without(SUITE, ("a.spec.ts", 9, "desktop only"))
    assert cov.skip_problems(_report(ran, ran=True), _skips(SUITE)) == [
        "[phone] a.spec.ts › desktop only is an expected skip in frontend/e2e/expected-skips.json but is not in the run"
    ]


def test_a_flaky_or_failed_test_counts_as_executed() -> None:
    ran = {**SUITE, ("b.spec.ts", 5, "two"): {"desktop": "unexpected"}}
    assert cov.skip_problems(_report(ran, ran=True), _skips(SUITE)) == []


def test_skips_are_named_by_title_path_not_line() -> None:
    moved = {("a.spec.ts", 40, "desktop only") if k == ("a.spec.ts", 9, "desktop only") else k: v for k, v in SUITE.items()}
    assert cov.skip_problems(_report(moved, ran=True), _skips(SUITE)) == []
    assert _skips(SUITE)["skipped"] == {"phone": ["a.spec.ts › desktop only"]}


def test_the_rendered_file_is_sorted_and_stable() -> None:
    first = cov.render_expected_skips({"b": ["z", "a"], "a": ["m"]})
    assert first == cov.render_expected_skips({"a": ["m"], "b": ["a", "z"]})
    assert list(json.loads(first)["skipped"]) == ["a", "b"]
    assert first.endswith("}\n")


def test_the_committed_expected_skips_file_is_in_the_generated_form() -> None:
    text = EXPECTED_SKIPS.read_text()
    document = json.loads(text)
    assert cov.render_expected_skips(document["skipped"]) == text
    assert document["about"] == cov.ABOUT
    # Every file it names is a spec in the suite.
    files = {skip_id.split(" › ", 1)[0] for ids in document["skipped"].values() for skip_id in ids}
    assert files and all((REPO_ROOT / "frontend" / "e2e" / f).is_file() for f in files)


# --- one receipt per shard ---


SHARD_1: Suite = {("a.spec.ts", 3, "one"): SUITE[("a.spec.ts", 3, "one")]}
SHARD_2: Suite = _without(SUITE, ("a.spec.ts", 3, "one"))


def _shards(*parts: tuple[str, Suite | None, Suite | None, tuple[int, int] | None]) -> dict[str, Any]:
    return {
        name: (None if listed is None else _report(listed, ran=False, shard=shard), None if ran is None else _report(ran, ran=True))
        for name, listed, ran, shard in parts
    }


def test_every_shard_reporting_its_own_tests_passes() -> None:
    shards = _shards(("playwright-blob-1", SHARD_1, SHARD_1, (1, 2)), ("playwright-blob-2", SHARD_2, SHARD_2, (2, 2)))
    assert cov.shard_problems(shards) == []


def test_a_missing_shard_is_caught_even_when_the_others_cover_the_suite() -> None:
    shards = _shards(("playwright-blob-1", SUITE, SUITE, (1, 2)))
    assert cov.shard_problems(shards) == ["shard 2/2 did not report"]


def test_a_shard_that_selected_nothing_is_caught() -> None:
    shards = _shards(("playwright-blob-1", SUITE, SUITE, (1, 2)), ("playwright-blob-2", {}, {}, (2, 2)))
    assert cov.shard_problems(shards) == ["shard 2/2: the listing selects no tests"]


def test_a_shard_whose_report_lacks_its_tests_is_caught() -> None:
    shards = _shards(("playwright-blob-1", SHARD_1, SHARD_1, (1, 2)), ("playwright-blob-2", SHARD_2, {}, (2, 2)))
    found = cov.shard_problems(shards)
    assert "shard 2/2: [desktop] b.spec.ts:5 two is listed but did not run" in found


@pytest.mark.parametrize(
    ("parts", "problem"),
    [
        ((("playwright-blob-1", SHARD_1, None, (1, 2)), ("playwright-blob-2", SHARD_2, SHARD_2, (2, 2))), "shard playwright-blob-1: its report is missing"),
        ((("playwright-blob-1", None, SHARD_1, (1, 2)), ("playwright-blob-2", SHARD_2, SHARD_2, (2, 2))), "shard playwright-blob-1: its listing is missing"),
        ((("playwright-blob-1", SHARD_1, SHARD_1, None), ("playwright-blob-2", SHARD_2, SHARD_2, (2, 2))), "shard playwright-blob-1: its listing names no shard"),
        ((("x", SHARD_1, SHARD_1, (1, 2)), ("y", SHARD_1, SHARD_1, (1, 2)), ("z", SHARD_2, SHARD_2, (2, 2))), "shard 1/2 reported 2 times"),
        ((("x", SHARD_1, SHARD_1, (1, 2)), ("y", SHARD_2, SHARD_2, (2, 3))), "the shards disagree on how many there are: [2, 3]"),
    ],
)
def test_a_bad_receipt_is_caught(parts: tuple[Any, ...], problem: str) -> None:
    assert problem in cov.shard_problems(_shards(*parts))


def test_no_shards_at_all_is_caught() -> None:
    assert cov.shard_problems({}) == ["no shard reported"]


# --- the command ---


def _write(tmp_path: Path, ran: Suite, skips: Suite = SUITE) -> list[str]:
    (tmp_path / "listed.json").write_text(json.dumps(_report(SUITE, ran=False)))
    (tmp_path / "ran.json").write_text(json.dumps(_report(ran, ran=True)))
    (tmp_path / "skips.json").write_text(cov.render_expected_skips(cov.skipped_in(_report(skips, ran=True))))
    for number, part in ((1, SHARD_1), (2, SHARD_2)):
        shard = tmp_path / "shards" / f"playwright-blob-{number}"
        shard.mkdir(parents=True, exist_ok=True)
        (shard / "listed.json").write_text(json.dumps(_report(part, ran=False, shard=(number, 2))))
        (shard / "ran.json").write_text(json.dumps(_report(part, ran=True)))
    return ["check", "--listed", str(tmp_path / "listed.json"), "--ran", str(tmp_path / "ran.json"), "--shards", str(tmp_path / "shards"), "--expected-skips", str(tmp_path / "skips.json")]


def test_the_check_command_passes_and_writes_the_counts_to_the_job_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    assert cov.main(_write(tmp_path, SUITE)) == 0
    summary = (tmp_path / "summary.md").read_text()
    assert "| desktop | 3 | 3 | 0 | 0 |" in summary
    assert "| phone | 2 | 1 | 1 | 1 |" in summary
    assert "| **total** | **5** | **4** | **1** | **1** |" in summary
    assert "| 1/2 | 2 | 2 | 0 |" in summary and "| 2/2 | 3 | 2 | 1 |" in summary
    assert "0 problems" in capsys.readouterr().out


def test_the_check_command_fails_on_an_unexpected_skip_and_writes_the_skips_it_saw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    ran = {**SUITE, ("a.spec.ts", 3, "one"): {"desktop": "skipped", "phone": "expected"}}
    args = _write(tmp_path, ran)
    assert cov.main([*args, "--write-skips", str(tmp_path / "seen.json")]) == 1
    assert json.loads((tmp_path / "seen.json").read_text())["skipped"] == {"desktop": ["a.spec.ts › one"], "phone": ["a.spec.ts › desktop only"]}


def test_the_check_command_fails_on_a_hand_edited_expected_skips_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    args = _write(tmp_path, SUITE)
    skips = tmp_path / "skips.json"
    skips.write_text(json.dumps(json.loads(skips.read_text())))  # same content, not the generated form
    assert cov.main(args) == 1


def test_the_expected_skips_command_writes_the_file(tmp_path: Path) -> None:
    (tmp_path / "ran.json").write_text(json.dumps(_report(SUITE, ran=True)))
    assert cov.main(["expected-skips", "--ran", str(tmp_path / "ran.json"), "--out", str(tmp_path / "out.json")]) == 0
    assert json.loads((tmp_path / "out.json").read_text())["skipped"] == {"phone": ["a.spec.ts › desktop only"]}
