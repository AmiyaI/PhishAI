"""Checks that the guides for people and coding agents stay true to the repository.

The guides are README.md, CONTRIBUTING.md, SECURITY.md, every AGENTS.md and
CLAUDE.md, and the Markdown files under .claude/. A guide that names a file
that moved, or a command CI no longer runs, sends an agent the wrong way with
full confidence, so:

1. Every relative link in any Markdown file in the repository (Markdown links
   and reference definitions, and the src and srcset of HTML images) names a
   file or directory that exists, and a #fragment names a heading (ATX or
   setext) of the Markdown file it points to. A reference link needs its
   definition.
2. Every `@path` import in a CLAUDE.md names a file that exists.
3. Every code span in a guide that is a repository path names a file or
   directory that exists, or one git ignores (local or generated files such
   as CLAUDE.local.md). A span is read as a path when it has no spaces or
   placeholders and either ends in "/" or its last segment has a known file
   extension. It is resolved from the repository root, then from the guide's
   own directory.
4. Every line of a ```sh ci block in an AGENTS.md is, whole and with all its
   flags, a command that a run step in .github/workflows/ci.yml runs (comment
   lines in the workflow do not run), after the workflow's env values are
   substituted and quotes removed on both sides, and the lines of a block
   appear in the workflow in the block's order.
5. Every `pnpm <script>` in a guide names a script in frontend/package.json or
   a pnpm command.
6. No guide holds a home directory path, an email address outside the
   reserved example domains (the domain itself or a subdomain), or a twelve digit number (an AWS account id).
7. Each AGENTS.md and CLAUDE.md is under 200 lines, the size Claude Code's
   memory documentation recommends, and the AGENTS.md files Codex
   concatenates from the root down to any directory stay under its default
   project_doc_max_bytes of 32 KiB.

Run from the repository root: python .github/scripts/check_docs.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml

MAX_INSTRUCTION_LINES = 200
CODEX_MAX_BYTES = 32 * 1024
EXTENSIONS = frozenset(
    "css hcl html js json lock md png py sh tf toml ts tsx txt yaml yml".split()
)
PNPM_COMMANDS = frozenset(
    "add audit config dlx exec install list outdated remove run store update why".split()
)
# Reserved by RFC 2606 and 6761: the name itself or any subdomain of it.
EXAMPLE_DOMAINS = ("example.com", "example.org", "example.net", "invalid", "test")

FENCE = re.compile(r"^(```|~~~)([^\n]*)\n(.*?)^\1[ \t]*$", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"`([^`\n]+)`")
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
HTML_SOURCE = re.compile(r"""\b(?:src|srcset)\s*=\s*["']([^"']+)["']""")
REFERENCE_LINK = re.compile(r"!?\[([^\]]*)\]\[([^\]]*)\]")
REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[([^\]]+)\]:[ \t]*<?([^\s>]+)>?", re.MULTILINE)
HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
# A paragraph line underlined with === or --- is a setext heading.
SETEXT_HEADING = re.compile(r"^(?![ \t]*(?:[#>`|*+-]|\d+[.)]))([^\n]*\S[^\n]*)\n {0,3}(?:=+|-+)[ \t]*$", re.MULTILINE)
IMPORT = re.compile(r"(?:^|\s)@([^\s`]+)")
PNPM = re.compile(r"\bpnpm\s+(?:run\s+)?([a-z][\w:-]*)")
EMAIL = re.compile(r"[\w.+-]+@((?:[\w-]+\.)+[A-Za-z]{2,})\b")
HOME_PATH = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)")
ACCOUNT_ID = re.compile(r"(?<![\w.-])\d{12}(?![\w.-])")
ENV_REFERENCE = re.compile(r"\$\{(\w+)\}|\$(\w+)")


def markdown_files(root: Path) -> list[Path]:
    """Markdown files git tracks or would track (new files count, ignored ones do not)."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", "*.md"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    return sorted({root / name for name in listed if (root / name).is_file()})


def guides(root: Path) -> list[Path]:
    names = {"AGENTS.md", "CLAUDE.md"}
    found = [p for p in markdown_files(root) if p.name in names]
    found += [root / n for n in ("README.md", "CONTRIBUTING.md", "SECURITY.md") if (root / n).is_file()]
    found += [p for p in markdown_files(root) if p.relative_to(root).parts[0] == ".claude"]
    return sorted(set(found))


def _without_fences(text: str) -> str:
    """The text with fenced code blocks blanked, keeping line count."""
    return FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def _prose(text: str) -> str:
    """The text with fenced blocks and code spans removed, where links are read."""
    return CODE_SPAN.sub("", _without_fences(text))


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = text.replace("`", "").strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    found: set[str] = set()
    text = _without_fences(path.read_text())
    headings = sorted(
        (m.start(), m.group(1)) for pattern in (HEADING, SETEXT_HEADING) for m in pattern.finditer(text)
    )
    for _, heading in headings:
        base = slug(heading.strip())
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    return found


def _is_external(target: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE)) or target.startswith("//")


def _link_targets(text: str) -> Iterator[str]:
    prose = _prose(text)
    for match in MARKDOWN_LINK.finditer(prose):
        yield match.group(1)
    for match in REFERENCE_DEFINITION.finditer(prose):
        yield match.group(2)
    for match in HTML_SOURCE.finditer(prose):
        for candidate in match.group(1).split(","):
            if candidate.strip():
                yield candidate.strip().split()[0]


def _label(label: str) -> str:
    return " ".join(label.split()).lower()


def _undefined_references(text: str) -> list[str]:
    prose = _prose(text)
    defined = {_label(m.group(1)) for m in REFERENCE_DEFINITION.finditer(prose)}
    used = [_label(m.group(2) or m.group(1)) for m in REFERENCE_LINK.finditer(prose)]
    return sorted({label for label in used if label and label not in defined})


def link_problems(root: Path, path: Path) -> list[str]:
    where = path.relative_to(root).as_posix()
    found = [
        f"{where}: reference link [{label}] has no [{label}]: definition"
        for label in _undefined_references(path.read_text())
    ]
    for target in _link_targets(path.read_text()):
        if _is_external(target):
            continue
        file_part, _, fragment = target.partition("#")
        resolved = path if not file_part else (
            (root / file_part.lstrip("/")) if file_part.startswith("/") else (path.parent / file_part)
        )
        if not resolved.exists():
            found.append(f"{where}: link {target!r} names {file_part!r}, which does not exist")
        elif fragment and resolved.suffix == ".md" and fragment.lower() not in anchors(resolved):
            found.append(f"{where}: link {target!r} names a heading #{fragment} that {file_part or where} does not have")
    return found


def import_problems(root: Path, path: Path) -> list[str]:
    if path.name != "CLAUDE.md":
        return []
    where = path.relative_to(root).as_posix()
    found = []
    for match in IMPORT.finditer(_prose(path.read_text())):
        target = match.group(1).rstrip(".,;:)")
        if target.startswith("~"):
            continue
        if not (path.parent / target).is_file():
            found.append(f"{where}: import @{target} does not name a file")
    return found


def _looks_like_path(span: str) -> bool:
    if re.search(r"[\s<>{}*$|'\"]", span) or "://" in span or span.startswith(("/", "~", "-", "@", "#")):
        return False
    if span.endswith("/"):
        return True
    last = span.rsplit("/", 1)[-1]
    return bool(re.fullmatch(r"\.?[\w-][\w.-]*\.(\w+)", last)) and last.rsplit(".", 1)[-1] in EXTENSIONS


def _ignored(root: Path, relative: str) -> bool:
    result = subprocess.run(["git", "check-ignore", "-q", "--no-index", relative], cwd=root, check=False)
    return result.returncode == 0


def path_problems(root: Path, path: Path) -> list[str]:
    where = path.relative_to(root).as_posix()
    found = []
    for match in CODE_SPAN.finditer(_without_fences(path.read_text())):
        span = match.group(1)
        if not _looks_like_path(span):
            continue
        candidates = [root / span, path.parent / span]
        if any(c.exists() for c in candidates):
            continue
        relative = [c.resolve().relative_to(root.resolve()).as_posix() for c in candidates if c.resolve().is_relative_to(root.resolve())]
        if any(_ignored(root, r) for r in relative):
            continue
        found.append(f"{where}: `{span}` is not a file or directory in the repository")
    return found


def _substitute(command: str, env: Mapping[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2)
        return env.get(name, match.group(0))

    command = ENV_REFERENCE.sub(replace, command)
    return " ".join(command.replace('"', "").replace("'", "").split())


def _normalized(command: str) -> str:
    """The command as compared: its program named by basename (a tool CI installs
    under $RUNNER_TEMP is run by path, a guide says its name)."""
    program, _, arguments = command.partition(" ")
    return f"{program.rsplit('/', 1)[-1]} {arguments}".strip()


def _load_workflow(root: Path) -> Mapping[str, Any]:
    return yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())


def ci_commands(root: Path) -> list[str]:
    """Every command line of every run step in ci.yml, in file order, with the workflow
    and job env substituted. Comment lines are not commands."""
    workflow = _load_workflow(root)
    top = {k: str(v) for k, v in (workflow.get("env") or {}).items()}
    lines = []
    for job in (workflow.get("jobs") or {}).values():
        env = top | {k: str(v) for k, v in (job.get("env") or {}).items()}
        for step in job.get("steps") or []:
            step_env = env | {k: str(v) for k, v in (step.get("env") or {}).items()}
            for line in str(step.get("run") or "").splitlines():
                if line.strip() and not line.strip().startswith("#"):
                    lines.append(_normalized(_substitute(line, step_env)))
    return lines


def ci_block_problems(root: Path, path: Path) -> list[str]:
    if path.name != "AGENTS.md":
        return []
    where = path.relative_to(root).as_posix()
    blocks = [m.group(3) for m in FENCE.finditer(path.read_text()) if m.group(2).split() == ["sh", "ci"]]
    if not blocks:
        return []
    lines = ci_commands(root)
    env = {k: str(v) for k, v in (_load_workflow(root).get("env") or {}).items()}
    found = []
    for block in blocks:
        position = -1
        for raw in block.splitlines():
            if not raw.strip() or raw.strip().startswith("#"):
                continue
            command = _normalized(_substitute(raw, env))
            if command not in lines:
                found.append(f"{where}: {raw.strip()!r} is in a `sh ci` block but .github/workflows/ci.yml does not run it, as written")
                continue
            later = [i for i, line in enumerate(lines) if line == command and i > position]
            if later:
                position = later[0]
            else:
                found.append(f"{where}: {raw.strip()!r} is in a `sh ci` block in a different order than .github/workflows/ci.yml runs it")
    return found


def pnpm_problems(root: Path, path: Path) -> list[str]:
    package = root / "frontend" / "package.json"
    scripts = set(json.loads(package.read_text()).get("scripts", {})) if package.is_file() else set()
    where = path.relative_to(root).as_posix()
    text = path.read_text()
    code = [m.group(3) for m in FENCE.finditer(text)] + [m.group(1) for m in CODE_SPAN.finditer(_without_fences(text))]
    found = []
    for snippet in code:
        for match in PNPM.finditer(snippet):
            name = match.group(1)
            if name not in scripts and name not in PNPM_COMMANDS:
                found.append(f"{where}: `pnpm {name}` is neither a frontend/package.json script nor a pnpm command")
    return found


def private_data_problems(root: Path, path: Path) -> list[str]:
    where = path.relative_to(root).as_posix()
    text = path.read_text()
    found = [f"{where}: home directory path {m.group(0)!r}" for m in HOME_PATH.finditer(text)]
    for match in EMAIL.finditer(text):
        domain = match.group(1).lower()
        if not any(domain == name or domain.endswith("." + name) for name in EXAMPLE_DOMAINS):
            found.append(f"{where}: email address on {domain!r}; use an example domain")
    found += [f"{where}: {m.group(0)} looks like an AWS account id" for m in ACCOUNT_ID.finditer(text)]
    return found


def size_problems(root: Path) -> list[str]:
    found = []
    instruction_files = [p for p in markdown_files(root) if p.name in {"AGENTS.md", "CLAUDE.md"}]
    for path in instruction_files:
        lines = len(path.read_text().splitlines())
        if lines >= MAX_INSTRUCTION_LINES:
            found.append(f"{path.relative_to(root).as_posix()}: {lines} lines; keep it under {MAX_INSTRUCTION_LINES}")
    for path in (p for p in instruction_files if p.name == "AGENTS.md"):
        chain = [d / "AGENTS.md" for d in [path.parent, *path.parent.parents] if d.is_relative_to(root)]
        size = sum(p.stat().st_size for p in chain if p.is_file())
        if size > CODEX_MAX_BYTES:
            found.append(f"{path.relative_to(root).as_posix()}: {size} bytes with its parents; Codex reads {CODEX_MAX_BYTES}")
    return found


def problems(root: Path) -> list[str]:
    found: list[str] = []
    for path in markdown_files(root):
        found += link_problems(root, path)
    for path in guides(root):
        found += import_problems(root, path)
        found += path_problems(root, path)
        found += ci_block_problems(root, path)
        found += pnpm_problems(root, path)
        found += private_data_problems(root, path)
    return found + size_problems(root)


def main(root: Path) -> int:
    found = problems(root)
    for problem in found:
        print(f"::error::{problem}")
    print(f"checked {len(markdown_files(root))} Markdown files, {len(guides(root))} guides: {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
