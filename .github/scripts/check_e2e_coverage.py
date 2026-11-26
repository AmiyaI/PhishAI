"""Checks that the sharded end to end run covered the whole suite, once.

CI splits the Playwright suite across machines (.github/workflows/ci.yml, jobs
frontend-e2e and frontend-e2e-report). A shard that never reported, a matrix
that names fewer shards than the split, or a change to how tests are split
would leave tests unrun while every shard that did run passes. So the report
job compares two Playwright JSON reports:

- the listed suite: `playwright test --list --reporter=json`, the tests the
  config selects, with no shard;
- the merged run: `playwright merge-reports --reporter=json` over every
  shard's blob report.

Every listed test (spec id and project) must be in the merged run exactly once
with at least one result, and the merged run must hold nothing the list does
not. It prints the count per project so the log shows what ran.

Run: python3 check_e2e_coverage.py <listed.json> <merged.json>
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

# project, file, line, column, title path (describe blocks then the test). Not the spec id:
# the JSON reporter groups a spec's tests from every project under the id of whichever test
# it saw first, which differs between a listing and a merged run.
TestKey = tuple[str, str, int, int, str]


def _tests(suite: Mapping[str, Any], titles: tuple[str, ...]) -> Iterator[tuple[TestKey, Mapping[str, Any]]]:
    for spec in suite.get("specs") or []:
        title = " › ".join((*titles, str(spec.get("title"))))
        for test in spec.get("tests") or []:
            yield (str(test.get("projectName")), str(spec.get("file")), int(spec.get("line") or 0), int(spec.get("column") or 0), title), test
    for child in suite.get("suites") or []:
        yield from _tests(child, (*titles, str(child.get("title"))))


def _label(key: TestKey) -> str:
    project, file, line, _, title = key
    return f"[{project}] {file}:{line} {title}"


def tests_in(report: Mapping[str, Any]) -> list[tuple[TestKey, Mapping[str, Any]]]:
    return [entry for suite in report.get("suites") or [] for entry in _tests(suite, ())]


def problems(listed: Mapping[str, Any], merged: Mapping[str, Any]) -> list[str]:
    expected = Counter(key for key, _ in tests_in(listed))
    ran = tests_in(merged)
    seen = Counter(key for key, _ in ran)
    found: list[str] = []
    if not expected:
        found.append("the listed suite holds no tests")
    for key, count in expected.items():
        if count != 1:
            found.append(f"{_label(key)} is listed {count} times")
    for key in expected:
        if key not in seen:
            found.append(f"{_label(key)} is listed but no shard ran it")
    for key, count in seen.items():
        if key not in expected:
            found.append(f"{_label(key)} ran but is not in the listed suite")
        elif count != 1:
            found.append(f"{_label(key)} ran in {count} shards")
    for key, test in ran:
        if not test.get("results"):
            found.append(f"{_label(key)} is in the merged report with no result")
    return found


def per_project(report: Mapping[str, Any]) -> Counter[str]:
    return Counter(key[0] for key, _ in tests_in(report))


def main(listed_path: Path, merged_path: Path) -> int:
    listed = json.loads(listed_path.read_text())
    merged = json.loads(merged_path.read_text())
    expected, ran = per_project(listed), per_project(merged)
    print(f"{'project':<32} {'listed':>7} {'ran':>7}")
    for project in sorted(expected.keys() | ran.keys()):
        print(f"{project:<32} {expected[project]:>7} {ran[project]:>7}")
    print(f"{'total':<32} {sum(expected.values()):>7} {sum(ran.values()):>7}")
    found = problems(listed, merged)
    for problem in found:
        print(f"::error::{problem}")
    return 1 if found else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
