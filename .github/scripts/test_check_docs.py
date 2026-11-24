"""Tests for check_docs.py. Run: pytest .github/scripts"""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

import check_docs

REPO_ROOT = Path(__file__).resolve().parents[2]

CI = """
env:
  TOOL: 1.2.3
jobs:
  backend:
    defaults:
      run:
        working-directory: backend
    steps:
      - run: uv run pytest
      - run: uvx "tool@${TOOL}" --flag
      - run: '"$RUNNER_TEMP/actionlint" -color'
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repository with a CI workflow, a frontend package and a backend folder."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(CI)
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "package.json").write_text(json.dumps({"scripts": {"check": "x", "test:e2e": "y"}}))
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "app.py").write_text("")
    (tmp_path / ".gitignore").write_text("CLAUDE.local.md\n")
    return tmp_path


def write(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


def test_the_repository_guides_pass() -> None:
    assert check_docs.main(REPO_ROOT) == 0


def test_the_repository_guides_are_found() -> None:
    names = {p.relative_to(REPO_ROOT).as_posix() for p in check_docs.guides(REPO_ROOT)}
    assert {"AGENTS.md", "CLAUDE.md", "README.md", "CONTRIBUTING.md", "SECURITY.md"} <= names
    assert {"backend/AGENTS.md", "frontend/AGENTS.md", "infra/AGENTS.md"} <= names


def test_every_root_ci_block_line_is_checked() -> None:
    """The root guide's command blocks are read, so a drift there cannot pass unseen."""
    text = (REPO_ROOT / "AGENTS.md").read_text()
    blocks = [m for m in check_docs.FENCE.finditer(text) if m.group(2).split() == ["sh", "ci"]]
    assert len(blocks) >= 4


def test_a_clean_guide_passes(repo: Path) -> None:
    write(repo, "README.md", "See [the app](backend/app.py) and [usage](#usage).\n\n## Usage\n\nRun `pnpm check`.\n")
    write(repo, "AGENTS.md", "Code is in `backend/` and `backend/app.py`.\n\n```sh ci\nuv run pytest\n```\n")
    write(repo, "CLAUDE.md", "@AGENTS.md\n\nNotes go in `CLAUDE.local.md`.\n")
    assert check_docs.problems(repo) == []


def test_a_broken_link_is_caught(repo: Path) -> None:
    write(repo, "README.md", "See [the app](backend/missing.py).\n")
    assert any("backend/missing.py" in p for p in check_docs.problems(repo))


def test_a_link_to_a_missing_heading_is_caught(repo: Path) -> None:
    write(repo, "docs/guide.md", "# Guide\n\n## Set up\n")
    write(repo, "README.md", "[ok](docs/guide.md#set-up) [broken](docs/guide.md#deploy)\n")
    found = check_docs.problems(repo)
    assert len(found) == 1
    assert "#deploy" in found[0]


def test_a_missing_image_is_caught(repo: Path) -> None:
    write(repo, "README.md", '<picture><source srcset="docs/dark.png"><img src="docs/light.png"></picture>\n')
    found = check_docs.problems(repo)
    assert len(found) == 2


def test_links_inside_code_are_not_read(repo: Path) -> None:
    write(repo, "README.md", "```md\n[x](nowhere.md)\n```\n\nAnd `[y](nowhere.md)`.\n")
    assert check_docs.problems(repo) == []


def test_a_broken_import_is_caught(repo: Path) -> None:
    write(repo, "CLAUDE.md", "@AGENTS.md\n")
    assert any("@AGENTS.md" in p for p in check_docs.problems(repo))


def test_a_path_that_does_not_exist_is_caught(repo: Path) -> None:
    write(repo, "AGENTS.md", "Read `backend/gone.py` and `docs/`.\n")
    found = check_docs.problems(repo)
    assert {p.split("`")[1] for p in found} == {"backend/gone.py", "docs/"}


def test_a_path_relative_to_the_guide_is_found(repo: Path) -> None:
    write(repo, "backend/AGENTS.md", "Edit `app.py`.\n")
    assert check_docs.problems(repo) == []


def test_commands_and_branch_names_are_not_read_as_paths(repo: Path) -> None:
    write(repo, "CONTRIBUTING.md", "Branch `feat/x`, run `uv run pytest tests/a.py`, see `origin/dev` and `/v1/demo/`.\n")
    assert check_docs.problems(repo) == []


def test_a_ci_block_line_that_ci_does_not_run_is_caught(repo: Path) -> None:
    write(repo, "AGENTS.md", "```sh ci\nuv run pytest\nuv run mypy\n```\n")
    found = check_docs.problems(repo)
    assert len(found) == 1
    assert "uv run mypy" in found[0]


def test_ci_block_lines_match_after_env_and_quotes(repo: Path) -> None:
    write(repo, "AGENTS.md", "```sh ci\nuvx tool@1.2.3 --flag\nactionlint -color\n# a comment\n```\n")
    assert check_docs.problems(repo) == []


def test_a_ci_block_line_must_match_whole_words(repo: Path) -> None:
    write(repo, "AGENTS.md", "```sh ci\nuv run py\n```\n")
    assert len(check_docs.problems(repo)) == 1


def test_an_unknown_pnpm_script_is_caught(repo: Path) -> None:
    write(repo, "AGENTS.md", "Run `pnpm test:e2e`, `pnpm exec playwright test` and `pnpm verify`.\n")
    found = check_docs.problems(repo)
    assert len(found) == 1
    assert "pnpm verify" in found[0]


@pytest.mark.parametrize(
    "text",
    ["Clone into /Users/someone/code.", "Mail owner@gmail.com.", "Account 123456789012 owns it."],
)
def test_private_data_is_caught(repo: Path, text: str) -> None:
    write(repo, "AGENTS.md", text + "\n")
    assert len(check_docs.problems(repo)) == 1


def test_example_addresses_and_versions_pass(repo: Path) -> None:
    write(repo, "AGENTS.md", "Use you@example.com, `uvx tool@1.2.3` and `checkov@3.4.7`.\n")
    assert check_docs.problems(repo) == []


def test_an_instruction_file_over_the_length_limit_is_caught(repo: Path) -> None:
    write(repo, "AGENTS.md", "line\n" * check_docs.MAX_INSTRUCTION_LINES)
    assert any("lines" in p for p in check_docs.problems(repo))


def test_a_nested_agents_chain_over_the_codex_limit_is_caught(repo: Path) -> None:
    write(repo, "AGENTS.md", ("x" * 199 + "\n") * 100)
    write(repo, "backend/AGENTS.md", ("y" * 199 + "\n") * 70)
    found = check_docs.problems(repo)
    assert [p for p in found if "bytes" in p] == [
        f"backend/AGENTS.md: 34000 bytes with its parents; Codex reads {check_docs.CODEX_MAX_BYTES}"
    ]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_ignored_markdown_is_not_checked(repo: Path) -> None:
    write(repo, "CLAUDE.local.md", "[x](nowhere.md)\n")
    assert check_docs.problems(repo) == []
