"""Cross-compiles a win-amd64 pywin32 wheel on Linux, with mingw-w64.

Run with the Python version to build for, eg: `uv run build_linux.py`.
Needs uv, wine (runs swig.exe), tar with zstd support,
and the distro's mingw-w64 gcc, g++ and binutils (x86_64-w64-mingw32-*).
On Windows, use MSYS2 for native MinGW builds instead.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.request import urlopen, urlretrieve

ROOT = Path(__file__).resolve().parent

MSYS2_REPO_URL = "https://repo.msys2.org/mingw/mingw64/"
PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"

MSYS2_PYTHON_DIR = Path("/tmp/msys2-python")
WIN_PYTHON_LIB = MSYS2_PYTHON_DIR / "mingw64/lib"
WIN_PYTHON_INCLUDE = MSYS2_PYTHON_DIR / f"mingw64/include/python{PYTHON_VERSION}"

# Distros mingw-w64 headers lag behind upstream (missing constants pywin32 uses),
# so use the same headers MSYS2 ships, like the native MinGW CI job does.
MSYS2_HEADERS_DIR = Path("/tmp/msys2-headers")
WIN_HEADERS_INCLUDE = MSYS2_HEADERS_DIR / "mingw64/include"

TOOL_PREFIX = "x86_64-w64-mingw32-"


def msys2_package_list() -> str:
    with urlopen(MSYS2_REPO_URL) as response:
        content: bytes = response.read()
    return content.decode()


def extract(package: str, destination: Path, *members: str) -> None:
    print(f"Downloading {package} ...", flush=True)
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / package
    urlretrieve(MSYS2_REPO_URL + package, archive)
    subprocess.check_call(
        ("tar", "-x", "--zstd", "-f", archive.name, *members), cwd=destination
    )


def download_python() -> None:
    if (WIN_PYTHON_INCLUDE / "Python.h").is_file():
        print(f"{WIN_PYTHON_INCLUDE} already extracted, skipping download", flush=True)
        return
    package = next(
        (
            name
            for name in re.findall(
                rf'href="([^"]*python-{re.escape(PYTHON_VERSION)}\.[^"]*)"',
                msys2_package_list(),
            )
            if not re.search("docs|test|tkinter|pyc|pip|setuptools", name)
        ),
        None,
    )
    if not package:
        sys.exit(
            f"No MSYS2 package found for Python {PYTHON_VERSION} at {MSYS2_REPO_URL}. "
            + "Run 'uv python pin <ver>' to match an available MSYS2 Python version."
        )
    extract(
        package,
        MSYS2_PYTHON_DIR,
        f"mingw64/lib/libpython{PYTHON_VERSION}.dll.a",
        f"mingw64/include/python{PYTHON_VERSION}/",
    )


def download_headers() -> None:
    if (WIN_HEADERS_INCLUDE / "windows.h").is_file() and (
        WIN_HEADERS_INCLUDE / "pthread_time.h"
    ).is_file():
        print(f"{WIN_HEADERS_INCLUDE} already extracted, skipping download", flush=True)
        return
    package_list = msys2_package_list()
    # Distros ship winpthreads headers alongside the others (time.h includes pthread_time.h), MSYS2 splits them
    for package_kind in ("headers", "winpthreads"):
        # Pick the newest snapshot, versions look like 14.0.0.r569.g<commit>-1
        packages = re.findall(
            rf'href="(mingw-w64-x86_64-{package_kind}-(\d+)\.(\d+)\.(\d+)\.r(\d+)\.[^"]*-(\d+)-any\.pkg\.tar\.zst)"',
            package_list,
        )
        if not packages:
            sys.exit(
                f"No MSYS2 mingw-w64 {package_kind} package found at {MSYS2_REPO_URL}"
            )
        newest = max(packages, key=lambda match: tuple(map(int, match[1:])))
        extract(newest[0], MSYS2_HEADERS_DIR, "mingw64/include/")


def compiler_command(compiler: str, language: str) -> str:
    """Swap the distro mingw-w64 headers for the MSYS2 ones in the compiler's own search list.

    Prepending with -I mixes both trees: libstdc++'s #include_next <stdlib.h> skips past it.
    """
    lines = subprocess.check_output(
        (compiler, f"-x{language}", "-E", "-v", "-"),
        # The start and end markers are translated otherwise
        env={**os.environ, "LC_ALL": "C"},
        input="",
        # Where the search list is printed
        stderr=subprocess.STDOUT,
        text=True,
    ).splitlines()
    start = lines.index("#include <...> search starts here:") + 1
    end = lines.index("End of search list.")
    directories = [
        PurePosixPath(os.path.normpath(line.strip())) for line in lines[start:end]
    ]
    if not any(
        directory.match("*/x86_64-w64-mingw32/include") for directory in directories
    ):
        sys.exit(
            f"Couldn't find the mingw-w64 system header dir in {compiler}'s search list: {directories}"
        )
    # No warnings, to keep actual errors more visible in local builds. CI still shows them
    command = [compiler, "-w", "-nostdinc"]
    for directory in directories:
        if directory.match("*/x86_64-w64-mingw32/include"):
            directory = PurePosixPath(WIN_HEADERS_INCLUDE)
        command += ("-isystem", str(directory))
    return " ".join(command)


def main() -> None:
    if not sys.platform.startswith("linux"):
        sys.exit("Linux required: use MSYS2 on Windows for native MinGW builds")
    download_python()
    download_headers()
    # MFC isn't available to MinGW, so Pythonwin is skipped
    subprocess.check_call(
        (
            "uv",
            "build",
            "--wheel",
            f"--python={sys.executable}",
            "--config-setting=--build-option=build_ext --plat-name=win-amd64",
        ),
        cwd=ROOT,
        env={
            **os.environ,
            # Read by setuptools
            "CC": compiler_command(f"{TOOL_PREFIX}gcc", "c"),
            "CXX": compiler_command(f"{TOOL_PREFIX}g++", "c++"),
            "AR": f"{TOOL_PREFIX}ar",
            "RANLIB": f"{TOOL_PREFIX}ranlib",
            "LDSHARED": f"{TOOL_PREFIX}gcc -shared",
            "LDFLAGS": "-Wl,--allow-shlib-undefined",
            # The wheel's platform tag
            "_PYTHON_HOST_PLATFORM": "win-amd64",
            # Read by setup.py
            "WIN_PYTHON_LIB": str(WIN_PYTHON_LIB),
            "WIN_PYTHON_INC": str(WIN_PYTHON_INCLUDE),
            "WINDRES": f"{TOOL_PREFIX}windres",
            "WINDMC": f"{TOOL_PREFIX}windmc",
            "SWIG": str(ROOT / "SWIG/swig.sh"),
        },
    )


if __name__ == "__main__":
    main()
