"""Checks what the sharded end to end run executed against what the suite selects.

CI splits the Playwright suite across machines (.github/workflows/ci.yml, jobs
frontend-e2e and frontend-e2e-report). A shard that never reported, a matrix
that names fewer shards than the split, or a test that quietly started to skip
would leave assertions unrun while every shard that did run passes. So the
report job checks, from Playwright JSON reports:

1. Every shard reported. Each shard uploads its own listing (`playwright test
   --list` with its E2E_SHARD) beside its blob report; the report job merges
   each blob alone. Shards 1 to N of one N must all be there, once, each must
   select at least one test, and each must have run exactly the tests it
   selected.
2. The merged run is the whole suite, once: every test the unsharded listing
   selects (project, file, line, column, title path) is in it exactly once,
   with a result, and nothing else is.
3. The tests that skipped are exactly the ones expected to:
   frontend/e2e/expected-skips.json lists them per project, by file and title
   path. A test that skipped and is not listed fails, and so does a listed
   test that ran or is no longer in the suite. A change to what skips is
   therefore a reviewed change to that file. Regenerate it from a merged run
   with the `expected-skips` command (frontend/README.md).

Counts per project (listed, executed, skipped) and per shard go to the log
and, in CI, the job summary.

Run:
  python3 check_e2e_coverage.py check --listed L --ran R --shards DIR --expected-skips M
  python3 check_e2e_coverage.py expected-skips --ran R --out M
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# A test's identity in the comparison of listing and run. Not the spec id: the
# JSON reporter groups a spec's tests from every project under the id of
# whichever test it saw first, which differs between a listing and a merged run.
TestKey = tuple[str, str, int, int, str]  # project, file, line, column, title path

ABOUT = [
    "The end to end tests CI expects to skip, per project, as file › describe blocks › title.",
    "The frontend-e2e-report job fails when a test skips that is not here, or one here runs or is gone",
    "(.github/scripts/check_e2e_coverage.py). Regenerate it from a merged run (frontend/README.md); never by hand.",
]


@dataclass(frozen=True)
class Test:
    key: TestKey
    status: str  # expected, unexpected, flaky, skipped
    results: int

    @property
    def project(self) -> str:
        return self.key[0]

    @property
    def skip_id(self) -> str:
        """file › describe › title: stable across edits elsewhere in the file."""
        return f"{self.key[1]} › {self.key[4]}"

    @property
    def label(self) -> str:
        project, file, line, _, title = self.key
        return f"[{project}] {file}:{line} {title}"


def _walk(suite: Mapping[str, Any], titles: tuple[str, ...]) -> Iterator[Test]:
    for spec in suite.get("specs") or []:
        title = " › ".join((*titles, str(spec.get("title"))))
        for test in spec.get("tests") or []:
            key = (str(test.get("projectName")), str(spec.get("file")), int(spec.get("line") or 0), int(spec.get("column") or 0), title)
            yield Test(key=key, status=str(test.get("status")), results=len(test.get("results") or []))
    for child in suite.get("suites") or []:
        yield from _walk(child, (*titles, str(child.get("title"))))


def tests_in(report: Mapping[str, Any]) -> list[Test]:
    return [test for suite in report.get("suites") or [] for test in _walk(suite, ())]


def coverage_problems(listed: Mapping[str, Any], ran: Mapping[str, Any], where: str = "") -> list[str]:
    """Every listed test ran exactly once, with a result, and nothing else ran."""
    prefix = f"{where}: " if where else ""
    expected = Counter(t.key for t in tests_in(listed))
    run = tests_in(ran)
    seen = Counter(t.key for t in run)
    labels = {t.key: t.label for t in [*tests_in(listed), *run]}
    found: list[str] = []
    if not expected:
        found.append(f"{prefix}the listing selects no tests")
    found += [f"{prefix}{labels[k]} is listed {n} times" for k, n in expected.items() if n != 1]
    found += [f"{prefix}{labels[k]} is listed but did not run" for k in expected if k not in seen]
    for key, count in seen.items():
        if key not in expected:
            found.append(f"{prefix}{labels[key]} ran but is not listed")
        elif count != 1:
            found.append(f"{prefix}{labels[key]} ran {count} times")
    found += [f"{prefix}{t.label} has no result" for t in run if t.results == 0]
    return found


def _shard_of(listed: Mapping[str, Any]) -> tuple[int, int] | None:
    shard = (listed.get("config") or {}).get("shard")
    if not isinstance(shard, Mapping):
        return None
    current, total = shard.get("current"), shard.get("total")
    if not (isinstance(current, int) and isinstance(total, int) and 1 <= current <= total):
        return None
    return current, total


def shard_problems(shards: Mapping[str, tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]]) -> list[str]:
    """name -> (that shard's listing, that shard's own run). Shards 1..N of one N, each present once, none empty."""
    found: list[str] = []
    if not shards:
        return ["no shard reported"]
    numbers: Counter[int] = Counter()
    totals: set[int] = set()
    for name, (listed, ran) in sorted(shards.items()):
        if listed is None or ran is None:
            found.append(f"shard {name}: {'its listing' if listed is None else 'its report'} is missing")
            continue
        shard = _shard_of(listed)
        if shard is None:
            found.append(f"shard {name}: its listing names no shard")
            continue
        numbers[shard[0]] += 1
        totals.add(shard[1])
        found += coverage_problems(listed, ran, f"shard {shard[0]}/{shard[1]}")
    if len(totals) > 1:
        found.append(f"the shards disagree on how many there are: {sorted(totals)}")
    elif totals:
        (total,) = totals
        found += [f"shard {n}/{total} did not report" for n in range(1, total + 1) if n not in numbers]
        found += [f"shard {n}/{total} reported {c} times" for n, c in sorted(numbers.items()) if c != 1]
    return found


def skipped_in(ran: Mapping[str, Any]) -> dict[str, list[str]]:
    """project -> sorted skip ids of the tests that skipped, as expected-skips.json holds them."""
    found: dict[str, set[str]] = {}
    for test in tests_in(ran):
        if test.status == "skipped":
            found.setdefault(test.project, set()).add(test.skip_id)
    return {project: sorted(ids) for project, ids in sorted(found.items())}


def render_expected_skips(skipped: Mapping[str, list[str]]) -> str:
    document = {"about": ABOUT, "skipped": {project: sorted(ids) for project, ids in sorted(skipped.items())}}
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def skip_problems(ran: Mapping[str, Any], expected_skips: Mapping[str, Any]) -> list[str]:
    expected = {(project, skip_id) for project, ids in (expected_skips.get("skipped") or {}).items() for skip_id in ids}
    run = tests_in(ran)
    skipped = {(t.project, t.skip_id) for t in run if t.status == "skipped"}
    executed = {(t.project, t.skip_id) for t in run if t.status != "skipped"}
    found = [f"[{p}] {i} skipped but is not in frontend/e2e/expected-skips.json" for p, i in sorted(skipped - expected)]
    found += [f"[{p}] {i} is an expected skip in frontend/e2e/expected-skips.json but ran" for p, i in sorted(expected & executed)]
    found += [f"[{p}] {i} is an expected skip in frontend/e2e/expected-skips.json but is not in the run" for p, i in sorted(expected - skipped - executed)]
    return found


def summary(listed: Mapping[str, Any], ran: Mapping[str, Any], expected_skips: Mapping[str, Any], shards: Mapping[str, tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]]) -> str:
    listed_count = Counter(t.project for t in tests_in(listed))
    run = tests_in(ran)
    executed = Counter(t.project for t in run if t.status != "skipped")
    skipped = Counter(t.project for t in run if t.status == "skipped")
    expected = {project: len(ids) for project, ids in (expected_skips.get("skipped") or {}).items()}
    rows = ["| Project | Listed | Executed | Skipped | Expected skips |", "| --- | ---: | ---: | ---: | ---: |"]
    for project in sorted(listed_count.keys() | executed.keys() | skipped.keys() | expected.keys()):
        rows.append(f"| {project} | {listed_count[project]} | {executed[project]} | {skipped[project]} | {expected.get(project, 0)} |")
    rows.append(f"| **total** | **{sum(listed_count.values())}** | **{sum(executed.values())}** | **{sum(skipped.values())}** | **{sum(expected.values())}** |")
    rows += ["", "| Shard | Listed | Executed | Skipped |", "| --- | ---: | ---: | ---: |"]
    for name, (shard_listed, shard_ran) in sorted(shards.items()):
        number = _shard_of(shard_listed) if shard_listed else None
        tests = tests_in(shard_ran) if shard_ran else []
        label = f"{number[0]}/{number[1]}" if number else name
        listed_n = len(tests_in(shard_listed)) if shard_listed else 0
        rows.append(f"| {label} | {listed_n} | {sum(t.status != 'skipped' for t in tests)} | {sum(t.status == 'skipped' for t in tests)} |")
    return "\n".join(rows) + "\n"


def _load(path: Path) -> Mapping[str, Any] | None:
    return json.loads(path.read_text()) if path.is_file() else None


def load_shards(directory: Path) -> dict[str, tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]]:
    """Each subdirectory is one shard's artifact: listed.json (its listing) and ran.json (its blob, merged alone)."""
    if not directory.is_dir():
        return {}
    return {d.name: (_load(d / "listed.json"), _load(d / "ran.json")) for d in sorted(directory.iterdir()) if d.is_dir()}


def check(listed_path: Path, ran_path: Path, shards_dir: Path, expected_skips_path: Path, write_skips: Path | None = None) -> int:
    listed = json.loads(listed_path.read_text())
    ran = json.loads(ran_path.read_text())
    expected_skips = json.loads(expected_skips_path.read_text())
    shards = load_shards(shards_dir)
    table = summary(listed, ran, expected_skips, shards)
    print(table)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write("### End to end coverage\n\n" + table)
    found = shard_problems(shards) + coverage_problems(listed, ran) + skip_problems(ran, expected_skips)
    if render_expected_skips(expected_skips.get("skipped") or {}) != expected_skips_path.read_text():
        found.append(f"{expected_skips_path.name} is not in the form the expected-skips command writes; regenerate it")
    if write_skips is not None:
        # What this run skipped, in the file's form: the file to commit if the change is intended.
        write_skips.write_text(render_expected_skips(skipped_in(ran)))
    for problem in found:
        print(f"::error::{problem}")
    print(f"{len(found)} problems")
    return 1 if found else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="check a sharded run")
    check_parser.add_argument("--listed", type=Path, required=True, help="the unsharded --list JSON")
    check_parser.add_argument("--ran", type=Path, required=True, help="the JSON of every shard merged")
    check_parser.add_argument("--shards", type=Path, required=True, help="one subdirectory per shard: listed.json, ran.json")
    check_parser.add_argument("--expected-skips", type=Path, required=True)
    check_parser.add_argument("--write-skips", type=Path, help="also write this run's skips, in expected-skips.json form, here")
    write_parser = commands.add_parser("expected-skips", help="write expected-skips.json from a merged run")
    write_parser.add_argument("--ran", type=Path, required=True)
    write_parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(args.listed, args.ran, args.shards, args.expected_skips, args.write_skips)
    args.out.write_text(render_expected_skips(skipped_in(json.loads(args.ran.read_text()))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
