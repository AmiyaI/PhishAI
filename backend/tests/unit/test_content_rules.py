"""CONTENT_RULES is pinned to the fingerprint of everything stored-scenario validation reads
(phishai.domain.content_rules), so a rule or fact change cannot ship without the bump that
makes every pooled item be judged again: phishai's own modules, the data files they name,
and the third-party distributions they import (publicsuffixlist decides which part of a
host is its registrable domain), by version and by the files the lockfile installed."""

import ast
import hashlib
import importlib.metadata
import importlib.util
import sys
from collections.abc import Callable, Mapping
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


def _imported(module: str, tree: ast.Module) -> list[str]:
    """Every name a module imports, absolute: a relative import is resolved against the
    module's package, so a target reached by one is followed like any other."""
    is_package = _path(module).name == "__init__.py"
    package = module if is_package else module.rpartition(".")[0]
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = (
                importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                if node.level
                else node.module or ""
            )
            names += [base, *(f"{base}.{a.name}" for a in node.names)]
    return names


def _imports(module: str, tree: ast.Module) -> set[str]:
    """The phishai modules a module imports (a package's __init__ included)."""
    found: set[str] = set()
    for name in _imported(module, tree):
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


def dependencies(trees: Mapping[str, ast.Module]) -> list[str]:
    """The installed distributions the modules import that are neither phishai nor the
    standard library, by distribution name."""
    owners = importlib.metadata.packages_distributions()
    tops = {
        name.split(".")[0] for module, tree in trees.items() for name in _imported(module, tree)
    }
    found: set[str] = set()
    for top in tops - set(sys.stdlib_module_names) - {"phishai", ""}:
        assert top in owners, f"{top} is imported by validation but no distribution provides it"
        found.update(owners[top])
    return sorted(found)


def installed(distribution: str) -> str:
    """A distribution as the lockfile installed it: its version and the hash of every file
    it installed into the environment (RECORD), so its code and its data both count. Files
    under its .dist-info (who installed it) and outside site-packages (scripts, whose first
    line names this machine's interpreter) are left out, so the result is the same on every
    machine that installs the same wheel."""
    dist = importlib.metadata.distribution(distribution)
    record = dist.read_text("RECORD") or ""
    files = sorted(
        line
        for line in record.splitlines()
        if line and not line.startswith("..") and ".dist-info/" not in line.split(",")[0]
    )
    return f"{distribution}=={dist.version}\0" + "\n".join(files)


def fingerprint(
    sources: Mapping[str, str] | None = None, dependency: Callable[[str], str] = installed
) -> str:
    trees = closure(sources)
    digest = hashlib.sha256()
    for module in sorted(trees):
        dumped = ast.dump(_without_docstrings(trees[module]), include_attributes=False)
        digest.update(f"{module}\0{dumped}\0".encode())
    for path in _data_files(trees):
        digest.update(f"{path.name}\0".encode() + path.read_bytes() + b"\0")
    for distribution in dependencies(trees):
        digest.update(dependency(distribution).encode() + b"\0")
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


def test_the_fingerprint_covers_what_validation_imports_from_elsewhere() -> None:
    """A lockfile bump that changes validation (new suffix data in publicsuffixlist makes a
    genuine host foreign) must make every pooled item unverified until revalidated."""
    assert {"publicsuffixlist", "pydantic"} <= set(dependencies(closure()))
    assert "public_suffix_list.dat" in installed("publicsuffixlist")
    base = fingerprint()

    def bumped(distribution: str) -> str:
        found = installed(distribution)
        if distribution != "publicsuffixlist":
            return found
        return found.replace("public_suffix_list.dat,sha256=", "public_suffix_list.dat,sha256=x")

    assert fingerprint(dependency=bumped) != base
    newer = lambda d: installed(d).replace("==", "==9", 1)  # noqa: E731 (a one-line stand-in)
    assert fingerprint(dependency=newer) != base


def test_a_relative_import_is_followed() -> None:
    module = "phishai.domain.call_statements"
    text = _path(module).read_text(encoding="utf-8")
    assert "phishai.domain.grading" not in closure()
    relative = f"from . import grading\n{text}"
    assert "phishai.domain.grading" in closure({module: relative})
    assert fingerprint({module: relative}) != fingerprint()
