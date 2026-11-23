"""Zip a directory reproducibly: sorted entries, fixed timestamps and permissions.

Usage: python zip_reproducible.py <source dir> <output zip>
"""

import sys
import zipfile
from pathlib import Path

# 1980-01-01, the earliest timestamp the zip format can store.
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)
_FILE_MODE = 0o100644 << 16


def zip_directory(source: Path, output: Path) -> int:
    files = sorted(p for p in source.rglob("*") if p.is_file())
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(source).as_posix(), date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = _FILE_MODE
            info.create_system = 3  # Unix, so the mode bits are honoured
            zf.writestr(info, path.read_bytes())
    return len(files)


def main(argv: list[str]) -> int:
    if len(argv) != 2:  # noqa: PLR2004
        sys.stderr.write(__doc__ or "")
        return 2
    source, output = Path(argv[0]), Path(argv[1])
    if not source.is_dir():
        sys.stderr.write(f"not a directory: {source}\n")
        return 2
    count = zip_directory(source, output)
    sys.stdout.write(f"wrote {output} with {count} files\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
