"""List the pure Python and data files pywin32 installs, for meson.build.

Meson has no globbing, and listing every file by hand would be a maintenance burden.
meson.build runs this script at configure time. It prints one tab-separated "<destination> <source>"
line per file, destination relative to site-packages and source relative to the repository root.

Meson doesn't know which directories this reads: run `meson setup --reconfigure`
(or use a fresh build directory, as `pip install` does) after adding or removing files.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent

# Each package installs the .py files directly in its directory (subpackages are listed too)
PACKAGE_DIRS = {
    "win32com": "com/win32com",
    "win32com/client": "com/win32com/client",
    "win32com/demos": "com/win32com/demos",
    "win32com/makegw": "com/win32com/makegw",
    "win32com/server": "com/win32com/server",
    "win32com/servers": "com/win32com/servers",
    "win32com/test": "com/win32com/test",
    "win32comext/adsi": "com/win32comext/adsi",
    "win32comext/axscript": "com/win32comext/axscript",
    "win32comext/axscript/client": "com/win32comext/axscript/client",
    "win32comext/axscript/server": "com/win32comext/axscript/server",
    "win32comext/axdebug": "com/win32comext/axdebug",
    "win32comext/propsys": "com/win32comext/propsys",
    "win32comext/shell": "com/win32comext/shell",
    "win32comext/mapi": "com/win32comext/mapi",
    "win32comext/ifilter": "com/win32comext/ifilter",
    "win32comext/internet": "com/win32comext/internet",
    "win32comext/axcontrol": "com/win32comext/axcontrol",
    "win32comext/taskscheduler": "com/win32comext/taskscheduler",
    "win32comext/directsound": "com/win32comext/directsound",
    "win32comext/directsound/test": "com/win32comext/directsound/test",
    "win32comext/authorization": "com/win32comext/authorization",
    "win32comext/bits": "com/win32comext/bits",
    "pythonwin/pywin": "pythonwin/pywin",
    "pythonwin/pywin/debugger": "pythonwin/pywin/debugger",
    "pythonwin/pywin/dialogs": "pythonwin/pywin/dialogs",
    "pythonwin/pywin/docking": "pythonwin/pywin/docking",
    "pythonwin/pywin/framework": "pythonwin/pywin/framework",
    "pythonwin/pywin/framework/editor": "pythonwin/pywin/framework/editor",
    "pythonwin/pywin/framework/editor/color": "pythonwin/pywin/framework/editor/color",
    "pythonwin/pywin/idle": "pythonwin/pywin/idle",
    "pythonwin/pywin/mfc": "pythonwin/pywin/mfc",
    "pythonwin/pywin/scintilla": "pythonwin/pywin/scintilla",
    "pythonwin/pywin/tools": "pythonwin/pywin/tools",
    "isapi": "isapi",
    "adodbapi": "adodbapi",
    # Top-level modules, imported through the paths pywin32.pth adds
    "win32/lib": "win32/Lib",
}

# Installed to the same relative directory, with the leading "com/" dropped.
# A wildcard pattern matches its file name pattern in its directory and below.
DATA_PATTERNS = [
    "pythonwin/start_pythonwin.pyw",
    "pythonwin/pywin/*.cfg",
    "pythonwin/pywin/Demos/*.py",
    "win32/scripts/*.py",
    "win32/test/*.py",
    "win32/test/win32rcparser/test.rc",
    "win32/test/win32rcparser/test.h",
    "win32/test/win32rcparser/python.ico",
    "win32/test/win32rcparser/python.bmp",
    "win32/Demos/*.py",
    "win32/Demos/images/*.bmp",
    "win32/winxpgui.py",
    "com/win32com/readme.html",
    # Licenses
    "com/win32comext/mapi/NOTICE.md",
    "pythonwin/License.txt",
    "pythonwin/pywin/idle/*.txt",
    "win32/License.txt",
    # win32com test utility files
    "com/win32com/test/*.idl",
    "com/win32com/test/*.js",
    "com/win32com/test/*.sct",
    "com/win32com/test/*.txt",
    "com/win32com/test/*.vbs",
    "com/win32com/test/*.xsl",
    # win32com docs
    "com/win32com/HTML/*.html",
    "com/win32com/HTML/image/*.gif",
    "com/win32comext/adsi/demos/*.py",
    # Active Scripting test and demos
    "com/win32comext/axscript/test/*.py",
    "com/win32comext/axscript/test/*.pys",
    "com/win32comext/axscript/test/*.vbs",
    "com/win32comext/axscript/demos/*.pys",
    "com/win32comext/axscript/demos/*.htm*",
    "com/win32comext/axscript/demos/*.gif",
    "com/win32comext/axscript/demos/*.asp",
    "com/win32comext/mapi/demos/*.py",
    "com/win32comext/propsys/test/*.py",
    "com/win32comext/shell/test/*.py",
    "com/win32comext/shell/demos/*.py",
    "com/win32comext/taskscheduler/test/*.py",
    "com/win32comext/ifilter/demos/*.py",
    "com/win32comext/authorization/demos/*.py",
    "com/win32comext/bits/test/*.py",
    # ISAPI
    "isapi/*.txt",
    "isapi/samples/*.py",
    "isapi/doc/*.html",
    "isapi/test/*.py",
    # adodbapi
    "adodbapi/*.txt",
    "adodbapi/test/*.py",
    "adodbapi/examples/*.py",
]

# Installed under another name or into another directory
EXTRA_FILES = {
    "com/pythoncom.py": "",
    "pywin32.pth": "",
    # Also installed to win32comext by meson.build
    "com/License.txt": "win32com",
    "win32/src/PyWinTypes.h": "win32/include",
    "com/win32com/src/include/PythonCOM.h": "win32com/include",
    "com/win32com/src/include/PythonCOMRegister.h": "win32com/include",
    "com/win32com/src/include/PythonCOMServer.h": "win32com/include",
}

# Only there when the docs were built (AutoDuck/make.py)
OPTIONAL_FILES = {"PyWin32.chm": ""}


def package_files() -> Iterator[tuple[str, Path]]:
    for destination, source in PACKAGE_DIRS.items():
        for path in sorted((ROOT / source).glob("*.py")):
            yield destination, path


def data_files() -> Iterator[tuple[str, Path]]:
    for pattern in DATA_PATTERNS:
        pattern_path = PurePosixPath(pattern)
        if "*" in pattern_path.name:
            paths = sorted(
                path
                for path in (ROOT / pattern_path.parent).rglob(pattern_path.name)
                if "__pycache__" not in path.parts and path.is_file()
            )
        else:
            paths = [ROOT / pattern_path] if (ROOT / pattern_path).is_file() else []
        if not paths:
            raise SystemExit(f"Nothing matches {pattern!r}")
        for path in paths:
            relative = PurePosixPath(path.relative_to(ROOT).as_posix())
            parts = relative.parent.parts
            if parts[:1] == ("com",):
                parts = parts[1:]
            yield "/".join(parts), path


def extra_files() -> Iterator[tuple[str, Path]]:
    for source, destinations in EXTRA_FILES.items():
        for destination in (
            (destinations,) if isinstance(destinations, str) else destinations
        ):
            yield destination, ROOT / source
    for source, destination in OPTIONAL_FILES.items():
        if (ROOT / source).is_file():
            yield destination, ROOT / source


def unique(files: Iterable[tuple[str, Path]]) -> Iterator[tuple[str, Path]]:
    # Meson's install plan holds a single destination per source file, a second one would be dropped
    seen: dict[Path, str] = {}
    for destination, path in files:
        if path not in seen:
            seen[path] = destination
            yield destination, path
        elif seen[path] != destination:
            raise SystemExit(
                f"{path.relative_to(ROOT)} is installed to both {seen[path]!r} and {destination!r}. "
                + "Install the second copy with fs.copyfile in meson.build."
            )


def main() -> None:
    lines = [
        f"{destination}\t{path.relative_to(ROOT).as_posix()}"
        for destination, path in unique(
            (*package_files(), *data_files(), *extra_files())
        )
    ]
    sys.stdout.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
