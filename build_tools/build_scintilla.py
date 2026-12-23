"""Build Scintilla.dll with its own nmake makefile, for meson.build.

Usage: build_scintilla.py <output directory> [--debug]

The vendored Scintilla makefiles must run from pythonwin/Scintilla, and break on paths with spaces.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path

SCINTILLA_DIR = Path(__file__).resolve().parent.parent / "pythonwin" / "Scintilla"


def short_path(path: Path) -> str:
    """The 8.3 form of an existing path, which has no spaces."""
    size = ctypes.windll.kernel32.GetShortPathNameW(str(path), None, 0)
    buffer = ctypes.create_unicode_buffer(size)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, size)
    return buffer.value


def main() -> int:
    out_dir = Path(sys.argv[1]).resolve()
    debug = "--debug" in sys.argv[2:]
    temp_dir = out_dir / "scintilla-objects"
    temp_dir.mkdir(parents=True, exist_ok=True)
    args = [
        "nmake.exe",
        "/nologo",
        "/C",  # Suppress output messages
        "/f",
        "makefile_pythonwin",
        "QUIET=1",
        f"SUB_DIR_O={short_path(temp_dir)}",
        f"SUB_DIR_BIN={short_path(out_dir)}",
    ]
    if debug:
        args.append("DEBUG=1")
    return subprocess.call(args, cwd=SCINTILLA_DIR)


if __name__ == "__main__":
    sys.exit(main())
