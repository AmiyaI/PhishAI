"""Layering rules enforced on the source tree."""

import ast
import tomllib
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "phishai"
MODULES = sorted(SRC.rglob("*.py"))


def _runtime_imports(path: Path) -> set[str]:
    """Top level module names imported outside `if TYPE_CHECKING:` blocks."""
    tree = ast.parse(path.read_text())
    guarded: set[int] = set()
    for node in ast.walk(tree):
        is_name = isinstance(node, ast.If) and isinstance(node.test, ast.Name)
        if is_name and node.test.id == "TYPE_CHECKING":  # type: ignore[attr-defined]
            guarded |= {id(child) for child in ast.walk(node)}
    names: set[str] = set()
    for node in ast.walk(tree):
        if id(node) in guarded:
            continue
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_source_tree_is_found() -> None:
    assert len(MODULES) > 10


@pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(SRC)))
def test_type_stub_packages_are_never_imported_at_runtime(path: Path) -> None:
    stubs = {n for n in _runtime_imports(path) if n.startswith(("mypy_boto3", "types_"))}
    assert not stubs, "stub packages are dev-only; import them under TYPE_CHECKING"


@pytest.mark.parametrize("path", [p for p in MODULES if "domain" in p.parts], ids=lambda p: p.name)
def test_domain_imports_no_aws_sdk_or_outer_layers(path: Path) -> None:
    imports = _runtime_imports(path)
    assert not imports & {"boto3", "botocore", "aws_lambda_powertools"}
    source = path.read_text()
    for layer in ("phishai.adapters", "phishai.api", "phishai.service", "phishai.wiring"):
        assert layer not in source


def test_package_metadata_names_the_repository_licence() -> None:
    """The wheel's License-Expression must match the repository LICENSE, not a stock licence."""
    backend = SRC.parents[1]
    licence_title = (backend.parent / "LICENSE").read_text().splitlines()[0].strip()
    declared = tomllib.loads((backend / "pyproject.toml").read_text())["project"]["license"]
    assert licence_title == "PhishAI Source-Available License"
    assert declared == "LicenseRef-" + licence_title.removesuffix(" License").replace(" ", "-")


def test_the_lambda_package_ships_the_time_zone_database() -> None:
    """zoneinfo reads the system database, which Lambda runtime images lack, then the
    tzdata package: it must be a runtime dependency, not only a development one."""
    backend = SRC.parents[1]
    declared = tomllib.loads((backend / "pyproject.toml").read_text())["project"]["dependencies"]
    assert any(d.split("==")[0] == "tzdata" for d in declared)
