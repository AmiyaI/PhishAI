import importlib.util
import os
import zipfile
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "zip_reproducible.py"


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("zip_reproducible", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(root: Path, mtime: int) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "b.py").write_text("B = 2\n")
    (root / "a.txt").write_text("a\n")
    for path in root.rglob("*"):
        os.utime(path, (mtime, mtime))
    return root


def test_same_content_gives_identical_bytes_regardless_of_mtime(tmp_path: Path) -> None:
    zipper = _module()
    first, second = tmp_path / "1.zip", tmp_path / "2.zip"
    assert zipper.main([str(_tree(tmp_path / "x", 1_000_000_000)), str(first)]) == 0
    assert zipper.main([str(_tree(tmp_path / "y", 1_700_000_000)), str(second)]) == 0
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as zf:
        assert zf.namelist() == ["a.txt", "pkg/b.py"]
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zf.infolist())


def test_bad_arguments_fail(tmp_path: Path) -> None:
    zipper = _module()
    assert zipper.main([]) == 2
    assert zipper.main([str(tmp_path / "missing"), str(tmp_path / "out.zip")]) == 2
