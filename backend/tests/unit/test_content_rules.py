"""CONTENT_RULES is pinned to the fingerprint of everything stored-scenario validation reads
(phishai.domain.content_rules), so a rule or fact change cannot ship without the bump that
makes every pooled item be judged again: phishai's own modules, the data files they name,
and the third-party distributions they import and everything those depend on
(publicsuffixlist decides which part of a host is its registrable domain; pydantic runs on
pydantic-core), each by its locked version and artifact hashes in backend/uv.lock, and by
the content of the data files it installed (the suffix list). Nothing an installer
generates (bytecode, RECORD, a native build for this machine) counts, so the fingerprint is
the same on macOS, Linux CI and the Lambda build."""

import ast
import hashlib
import importlib.metadata
import importlib.util
import re
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from phishai.domain import content_rules

ROOT = "phishai.domain.generation"
DATA = Path(importlib.util.find_spec("phishai.data").origin or "").parent  # type: ignore[union-attr]
LOCK = Path(__file__).resolve().parents[2] / "uv.lock"
# Installed files that are not data: code the lockfile's artifact hashes already identify,
# bytecode an installer may write, and native builds that differ by platform.
_NOT_DATA = frozenset({".py", ".pyi", ".pyc", ".pyo", ".so", ".pyd", ".dylib", ".dll"})
type Lock = Mapping[str, Mapping[str, Any]]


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


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_lock(path: Path = LOCK) -> dict[str, dict[str, Any]]:
    """backend/uv.lock's packages by normalised name."""
    with path.open("rb") as file:
        return {_normal(p["name"]): p for p in tomllib.load(file)["package"]}


def locked_closure(direct: Iterable[str], lock: Lock) -> list[str]:
    """The distributions validation imports and everything they depend on, as the lockfile
    resolves them: every dependency whatever its environment marker (so the set is the same
    on every platform) and those of the extras a dependency names."""
    todo = [_normal(d) for d in direct]
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        assert name in lock, f"{name} is imported by validation but not in backend/uv.lock"
        seen.add(name)
        for dependency in lock[name].get("dependencies", []):
            target = _normal(dependency["name"])
            todo.append(target)
            optional = lock.get(target, {}).get("optional-dependencies", {})
            for extra in dependency.get("extra", []):
                todo += [_normal(d["name"]) for d in optional.get(extra, [])]
    return sorted(seen)


def locked(package: Mapping[str, Any]) -> str:
    """A distribution as the lockfile pins it: its version and the hashes the lockfile
    records for its source and every wheel, for all platforms alike."""
    artifacts = [w["hash"] for w in package.get("wheels", [])]
    if "sdist" in package:
        artifacts.append(package["sdist"]["hash"])
    return f"{_normal(package['name'])}=={package['version']}\0" + "\n".join(sorted(artifacts))


def installed_data(
    distribution: str, files: Iterable[importlib.metadata.PackagePath] | None = None
) -> str:
    """The content of the data files a distribution installed (publicsuffixlist's suffix
    list), by path: not its code, which locked() identifies, nor anything an installer
    generates or builds for this platform (_NOT_DATA, its .dist-info, scripts outside
    site-packages). `files` replaces what it installed (to show what does not count)."""
    if files is None:
        files = importlib.metadata.distribution(distribution).files or []
    return "\n".join(
        f"{f}\0{hashlib.sha256(f.read_binary()).hexdigest()}"
        for f in sorted(files, key=str)
        if not str(f).startswith("..") and ".dist-info/" not in str(f) and f.suffix not in _NOT_DATA
    )


def fingerprint(
    sources: Mapping[str, str] | None = None,
    lock: Lock | None = None,
    data: Callable[[str], str] = installed_data,
) -> str:
    trees = closure(sources)
    lock = read_lock() if lock is None else lock
    digest = hashlib.sha256()
    for module in sorted(trees):
        dumped = ast.dump(_without_docstrings(trees[module]), include_attributes=False)
        digest.update(f"{module}\0{dumped}\0".encode())
    for path in _data_files(trees):
        digest.update(f"{path.name}\0".encode() + path.read_bytes() + b"\0")
    for name in locked_closure(dependencies(trees), lock):
        digest.update(locked(lock[name]).encode() + b"\0" + data(name).encode() + b"\0")
    return digest.hexdigest()[:16]


def test_content_rules_is_pinned_to_the_fingerprint_of_what_validation_reads() -> None:
    found = fingerprint()
    assert found == content_rules.CONTENT_RULES, (
        "a rule or fact that stored-scenario validation reads changed: set CONTENT_RULES in "
        f"src/phishai/domain/content_rules.py to {found!r}; after that deploy the owner runs "
        "seed_practice_pool.py --backfill (infra/README.md), which judges every pooled item "
        "again"
    )


# Exactly the phishai modules stored-scenario validation reads, so a module that holds no
# content rule cannot join the fingerprint unnoticed: a new import in this closure fails
# here until it is listed, with the reason it decides a verdict. Quota kinds, problem
# codes and the errors the API maps are not content: Codex's review of the waitlist found
# that a new quota kind moved the pin through domain.errors, so validation's one shared
# type (SchemaProblem) lives in domain.output_schema, which errors re-exports.
CLOSURE = {
    "phishai": "package root, imported by every module",
    "phishai.domain": "package root",
    "phishai.domain.analyzer": "package root of the URL parser",
    "phishai.domain.analyzer.urls": "the one host parser: which host a link names",
    "phishai.domain.analyzer.uts46": "how a host is normalised before it is compared",
    "phishai.domain.call_statements": "what a company says about calls it never makes",
    "phishai.domain.content_quality": "the exact rules a finished message must meet",
    "phishai.domain.difficulty": "the difficulty a profile asks for",
    "phishai.domain.generation": "the root: build_scenario and check_stored_scenario",
    "phishai.domain.lookalikes": "which attacker hosts may be drawn",
    "phishai.domain.models": "the scenario schema",
    "phishai.domain.organization_facts": "what each company offers",
    "phishai.domain.organizations": "each company's names and true domains",
    "phishai.domain.output_schema": "the schema rules stated to the model",
    "phishai.domain.pretext_library": "what an entry says and requires",
    "phishai.domain.pretext_model": "the entry rules",
    "phishai.domain.pretext_sources": "the public source each entry names",
    "phishai.domain.pretexts": "which premise a scenario follows",
    "phishai.domain.profile": "the learner profile a scenario is aimed at",
}


def test_the_fingerprint_covers_exactly_the_named_modules() -> None:
    covered = set(closure())
    assert covered == set(CLOSURE), (
        f"joined: {sorted(covered - set(CLOSURE))}, left: {sorted(set(CLOSURE) - covered)}. "
        "List a module here only if a stored scenario's verdict can depend on it; otherwise "
        "move what validation needs out of it"
    )
    assert not covered & {"phishai.domain.errors", "phishai.domain.quota"}


def test_a_new_quota_kind_or_error_leaves_the_pin_alone() -> None:
    """Codex's review of the waitlist: a quota kind is not content, yet adding one made
    every pooled item unverified. Validation's shared type moved out of domain.errors."""
    quota = _path("phishai.domain.quota").read_text(encoding="utf-8")
    errors = _path("phishai.domain.errors").read_text(encoding="utf-8")
    kind = quota.replace('    WAITLIST = "waitlist"', '    WAITLIST = "waitlist"\n    NEW = "new"')
    error = f"{errors}\n\nclass NewError(PhishAIError):\n    pass\n"
    assert kind != quota
    base = fingerprint()
    assert fingerprint({"phishai.domain.quota": kind, "phishai.domain.errors": error}) == base
    # Validation's own types still count.
    schema = _path("phishai.domain.output_schema").read_text(encoding="utf-8")
    changed = schema.replace('UNEXPECTED_FIELD = "<unexpected field>"', 'UNEXPECTED_FIELD = "<x>"')
    assert changed != schema
    assert fingerprint({"phishai.domain.output_schema": changed}) != base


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
    """Codex's fifth review: the direct imports alone left pydantic-core and the rest of
    pydantic's dependencies out. The closure the lockfile resolves is covered."""
    direct = dependencies(closure())
    assert {"publicsuffixlist", "pydantic"} <= set(direct)
    covered = set(locked_closure(direct, read_lock()))
    assert {
        "publicsuffixlist",
        "pydantic",
        "pydantic-core",
        "annotated-types",
        "typing-extensions",
        "typing-inspection",
    } <= covered
    assert not covered & {"boto3", "botocore", "aws-lambda-powertools"}


def _bumped(lock: Lock, name: str, **fields: Any) -> dict[str, Any]:
    changed = deepcopy(dict(lock))
    changed[name] = {**changed[name], **fields}
    return changed


def test_any_lockfile_bump_of_a_covered_package_moves_the_fingerprint() -> None:
    lock = read_lock()
    base = fingerprint(lock=lock)
    for name in locked_closure(dependencies(closure()), lock):
        package = lock[name]
        assert fingerprint(lock=_bumped(lock, name, version=package["version"] + "1")) != base
        wheels = [{**w, "hash": w["hash"] + "0"} for w in package["wheels"]]
        assert fingerprint(lock=_bumped(lock, name, wheels=wheels)) != base, name
    # A package validation never reaches does not.
    assert fingerprint(lock=_bumped(lock, "boto3", version="9")) == base


def test_the_fingerprint_is_the_same_on_every_platform_and_install() -> None:
    """Codex's fifth review: an installer-generated bytecode line in RECORD moved the
    fingerprint. It is built from the lockfile, which lists every platform's wheels, and
    from data files only, so no bytecode, native build or installer record counts."""
    pydantic_core = read_lock()["pydantic-core"]
    pinned = locked(pydantic_core)
    tags = {w["url"].rsplit("-", 1)[-1] for w in pydantic_core["wheels"]}
    assert any("linux" in t for t in tags)
    assert any("macosx" in t for t in tags)
    assert all(w["hash"] in pinned for w in pydantic_core["wheels"])
    for name in ("publicsuffixlist", "pydantic-core"):
        files = list(importlib.metadata.distribution(name).files or [])
        package = name.replace("-", "_")
        generated = [
            importlib.metadata.PackagePath(p)
            for p in (
                f"{package}/__pycache__/__init__.cpython-314.pyc",
                f"{package}/_native.cpython-314-x86_64-linux-gnu.so",
                f"{package}/_native.cp314-win_amd64.pyd",
                f"{package}-0.dist-info/INSTALLER",
                "../../bin/tool",
            )
        ]
        assert installed_data(name, [*files, *generated]) == installed_data(name), name
        assert installed_data(name, [f for f in files if f.suffix != ".so"]) == (
            installed_data(name)
        ), name


def test_the_suffix_list_data_moves_the_fingerprint() -> None:
    """New suffix data makes a genuine host foreign: it must make every pooled item
    unverified until revalidated, whether it came with a new release or not."""
    assert "public_suffix_list.dat\0" in installed_data("publicsuffixlist")
    base = fingerprint()

    def edited(name: str) -> str:
        found = installed_data(name)
        if name != "publicsuffixlist":
            return found
        return found.replace("public_suffix_list.dat\0", "public_suffix_list.dat\0x")

    assert fingerprint(data=edited) != base


def test_a_relative_import_is_followed() -> None:
    module = "phishai.domain.call_statements"
    text = _path(module).read_text(encoding="utf-8")
    assert "phishai.domain.grading" not in closure()
    relative = f"from . import grading\n{text}"
    assert "phishai.domain.grading" in closure({module: relative})
    assert fingerprint({module: relative}) != fingerprint()
