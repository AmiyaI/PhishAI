"""CONTENT_RULES is pinned to the fingerprint of everything stored-scenario validation reads
(phishai.domain.content_rules), so a rule or fact change cannot ship without the bump that
makes every pooled item be judged again."""

import ast
import hashlib
import importlib.util
from collections.abc import Mapping
from pathlib import Path

from phishai.domain import content_rules

ROOT = "phishai.domain.generation"
DATA = Path(importlib.util.find_spec("phishai.data").origin or "").parent  # type: ignore[union-attr]


def _path(module: str) -> Path:
    spec = importlib.util.find_spec(module)
    assert spec is not None, module
    assert spec.origin is not None, module
    return Path(spec.origin)


def _is_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:  # a name imported from a module, not a module
        return False


def _imports(module: str, tree: ast.Module) -> set[str]:
    """The phishai modules a module imports (a package's __init__ included)."""
    found: set[str] = set()
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
        for name in names:
            parts = name.split(".")
            for end in range(1, len(parts) + 1):
                candidate = ".".join(parts[:end])
                if candidate.startswith("phishai") and _is_module(candidate):
                    found.add(candidate)
    found.discard(module)
    return found


def _without_docstrings(tree: ast.Module) -> ast.Module:
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
    return tree


def closure(sources: Mapping[str, str] | None = None) -> dict[str, ast.Module]:
    """Every phishai module the root imports, directly or not, parsed. `sources` replaces a
    module's text (to show what moves the fingerprint)."""
    sources = sources or {}
    seen: dict[str, ast.Module] = {}
    todo = [ROOT]
    while todo:
        module = todo.pop()
        if module in seen or module == content_rules.__name__:
            continue
        text = sources.get(module, _path(module).read_text(encoding="utf-8"))
        tree = ast.parse(text)
        seen[module] = tree
        todo += sorted(_imports(module, tree))
    return seen


def _data_files(trees: Mapping[str, ast.Module]) -> list[Path]:
    """The phishai.data files the modules name (a string constant naming one)."""
    names = {
        node.value
        for tree in trees.values()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    return sorted(p for p in DATA.iterdir() if p.is_file() and p.name in names)


def fingerprint(sources: Mapping[str, str] | None = None) -> str:
    trees = closure(sources)
    digest = hashlib.sha256()
    for module in sorted(trees):
        dumped = ast.dump(_without_docstrings(trees[module]), include_attributes=False)
        digest.update(f"{module}\0{dumped}\0".encode())
    for path in _data_files(trees):
        digest.update(f"{path.name}\0".encode() + path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def test_content_rules_is_pinned_to_the_fingerprint_of_what_validation_reads() -> None:
    found = fingerprint()
    assert found == content_rules.CONTENT_RULES, (
        "a rule or fact that stored-scenario validation reads changed: set CONTENT_RULES in "
        f"src/phishai/domain/content_rules.py to {found!r}; after that deploy the owner runs "
        "seed_practice_pool.py --backfill (infra/README.md), which judges every pooled item "
        "again"
    )


def test_the_fingerprint_covers_the_library_facts_hosts_and_rules() -> None:
    covered = set(closure())
    assert {
        "phishai.domain.generation",
        "phishai.domain.pretext_library",
        "phishai.domain.pretext_model",
        "phishai.domain.pretexts",
        "phishai.domain.organization_facts",
        "phishai.domain.organizations",
        "phishai.domain.call_statements",
        "phishai.domain.lookalikes",
        "phishai.domain.models",
        "phishai.domain.analyzer.urls",
    } <= covered
    assert not any(m.startswith("phishai.domain.progression") for m in covered)
    assert "registered_attacker_domains.txt" in {p.name for p in _data_files(closure())}


def test_a_fact_moves_the_fingerprint_and_a_comment_or_docstring_does_not() -> None:
    module = "phishai.domain.organization_facts"
    text = _path(module).read_text(encoding="utf-8")
    base = fingerprint()
    commented = text.replace(
        "\nclass Capability(StrEnum):", "\n# a note\nclass Capability(StrEnum):"
    )
    assert commented != text
    assert fingerprint({module: commented}) == base
    redocumented = text.replace('"""What each company', '"""What every company', 1)
    assert redocumented != text
    assert fingerprint({module: redocumented}) == base
    fact = text.replace("https://www.chase.com/personal/zelle", "https://www.chase.com/zelle")
    assert fact != text
    assert fingerprint({module: fact}) != base
