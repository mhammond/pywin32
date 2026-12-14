"""Cross-compiles a win-amd64 pywin32 wheel on Linux, with mingw-w64.

Run with the Python version to build for, eg: `uv run build_linux.py`.
Needs uv, tar with zstd support, and the distro's mingw-w64 g++ and binutils (x86_64-w64-mingw32-*).
On Windows, use MSYS2 for native MinGW builds instead.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.request import urlopen, urlretrieve

MSYS2_REPO_URL = "https://repo.msys2.org/mingw/mingw64/"
PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"

MSYS2_PYTHON_DIR = Path("/tmp/msys2-python")
WIN_PYTHON_LIBRARY = MSYS2_PYTHON_DIR / f"mingw64/lib/libpython{PYTHON_VERSION}.dll.a"
WIN_PYTHON_INCLUDE = MSYS2_PYTHON_DIR / f"mingw64/include/python{PYTHON_VERSION}"

# Distros mingw-w64 headers lag behind upstream (missing constants pywin32 uses),
# so use the same headers MSYS2 ships, like the native MinGW CI job does.
MSYS2_HEADERS_DIR = Path("/tmp/msys2-headers")
WIN_HEADERS_INCLUDE = MSYS2_HEADERS_DIR / "mingw64/include"

CXX = "x86_64-w64-mingw32-g++"
BUILD_DIR = Path("build/meson-win-amd64")


def msys2_package_list() -> str:
    with urlopen(MSYS2_REPO_URL) as response:
        content: bytes = response.read()
    return content.decode()


def extract(package: str, destination: Path, *members: str) -> None:
    print(f"Downloading {package} ...", flush=True)
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / package
    urlretrieve(MSYS2_REPO_URL + package, archive)
    subprocess.run(
        ("tar", "-x", "--zstd", "-f", archive.name, *members),
        cwd=destination,
        check=True,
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
        WIN_PYTHON_LIBRARY.relative_to(MSYS2_PYTHON_DIR).as_posix(),
        f"{WIN_PYTHON_INCLUDE.relative_to(MSYS2_PYTHON_DIR).as_posix()}/",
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
        # Pick the newest snapshot, versions look like 14.0.0.r569.g<commit>
        packages = re.findall(
            rf'href="(mingw-w64-x86_64-{package_kind}-(\d+)\.(\d+)\.(\d+)\.r(\d+)\.[^"]*\.pkg\.tar\.zst)"',
            package_list,
        )
        if not packages:
            sys.exit(
                f"No MSYS2 mingw-w64 {package_kind} package found at {MSYS2_REPO_URL}"
            )
        newest = max(packages, key=lambda match: tuple(map(int, match[1:])))
        extract(newest[0], MSYS2_HEADERS_DIR, "mingw64/include/")


def system_include_flags() -> list[str]:
    """Swap the distro mingw-w64 headers for the MSYS2 ones in the compiler's own search list.

    Prepending with -I mixes both trees: libstdc++'s #include_next <stdlib.h> skips past it.
    """
    lines = subprocess.run(
        (CXX, "-xc++", "-E", "-v", "-"),
        input="",
        capture_output=True,
        text=True,
        check=True,
    ).stderr.splitlines()
    start = lines.index("#include <...> search starts here:") + 1
    end = lines.index("End of search list.")
    directories = [
        PurePosixPath(os.path.normpath(line.strip())) for line in lines[start:end]
    ]
    if not any(
        directory.match("*/x86_64-w64-mingw32/include") for directory in directories
    ):
        sys.exit(
            f"Couldn't find the mingw-w64 system header dir in {CXX}'s search list: {directories}"
        )
    flags = ["-nostdinc"]
    for directory in directories:
        if directory.match("*/x86_64-w64-mingw32/include"):
            directory = PurePosixPath(WIN_HEADERS_INCLUDE)
        flags += ("-isystem", directory.as_posix())
    return flags


def write_cross_file() -> Path:
    """Meson reads the toolchain from a cross file.

    CC, CXX and the like would configure the build machine instead.
    """
    cross_file = BUILD_DIR.with_suffix(".ini").absolute()
    cross_file.parent.mkdir(parents=True, exist_ok=True)
    cross_file.write_text(
        f"""\
[binaries]
cpp = {[CXX, *system_include_flags()]!r}
ar = 'x86_64-w64-mingw32-ar'
strip = 'x86_64-w64-mingw32-strip'
windres = 'x86_64-w64-mingw32-windres'
windmc = 'x86_64-w64-mingw32-windmc'

[properties]
python_include_dir = {WIN_PYTHON_INCLUDE.as_posix()!r}
python_library = {WIN_PYTHON_LIBRARY.as_posix()!r}

[host_machine]
system = 'windows'
cpu_family = 'x86_64'
cpu = 'x86_64'
endian = 'little'
""",
        encoding="utf-8",
    )
    return cross_file


def main() -> None:
    if not sys.platform.startswith("linux"):
        sys.exit("Linux required: use MSYS2 on Windows for native MinGW builds")
    download_python()
    download_headers()
    cross_file = write_cross_file()
    # MFC isn't available to MinGW, so Pythonwin is skipped
    subprocess.run(
        (
            "uv",
            "build",
            "--wheel",
            f"--python={sys.executable}",
            # Keeps the build directory, so the next build only rebuilds what changed
            f"--config-setting=build-dir={BUILD_DIR.as_posix()}",
            f"--config-setting=setup-args=--cross-file={cross_file.as_posix()}",
        ),
        # The wheel's platform tag
        env={**os.environ, "_PYTHON_HOST_PLATFORM": "win-amd64"},
        check=True,
    )


if __name__ == "__main__":
    main()
