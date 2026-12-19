"""Builds the docs and every release wheel, with Microsoft Visual C++.

This is a local fallback: actual releases are published from CI builds, see /README.md#release-process.

On Linux, only builds the wheels that build_linux.py can cross-compile, without the docs.

Check /build_env.md#build-environment to make sure you have all the required components installed,
and /build_env.md#cross-compiling-for-arm64-microsoft-visual-c-141-and-up for the ARM64 ones.

Uses uv if available, which downloads the missing Python versions.
Otherwise, uses the py launcher, and every Python version needs to be installed along with `build`.

Pass --quick to keep the build directory from previous runs.
"""

from __future__ import annotations

import argparse
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Including patch as uv would pick later security releases, which NuGet has no ARM64 libraries for
PYTHON_VERSIONS = ("3.9", "3.10.11", "3.11.9", "3.12.10", "3.13.17", "3.14", "3.15")
ARM64_PYTHON_VERSIONS = PYTHON_VERSIONS[1:]
LINUX_PYTHON_VERSIONS = ("3.12", "3.13", "3.14")
"""The versions MSYS2 hosts, see build_linux.py"""

BUILD = Path("build")


def python_commands(version: str, arch: str) -> tuple[list[str], list[str]]:
    """The commands to run a script, and to build a wheel, with this version of Python."""
    if uv := shutil.which("uv"):
        python = f"--python=cpython-{version}-windows-{arch}"
        return [uv, "run", "--no-project", python], [uv, "build", "--wheel", python]
    # The py launcher only takes major.minor
    version = ".".join(version.split(".")[:2])
    py = ["py", f"-{version}-32" if arch == "x86" else f"-{version}"]
    return py, [*py, "-m", "build", "--wheel"]


def build_on_linux() -> None:
    for version in LINUX_PYTHON_VERSIONS:
        subprocess.check_call(
            ("uv", "run", "--no-project", f"--python={version}", "build_linux.py")
        )


def build_on_windows() -> None:
    # A regular import makes mypy see this file as two modules: AutoDuck is also in its mypy_path
    importlib.import_module("AutoDuck.make").main()

    for version in PYTHON_VERSIONS:
        for arch in ("x86", "x86_64"):
            _, build = python_commands(version, arch)
            subprocess.check_call(build)

    for version in ARM64_PYTHON_VERSIONS:
        run, build = python_commands(version, "x86_64")
        # Relative with forward slashes: setuptools splits --build-option like a POSIX shell,
        # which would mangle backslashes and spaces
        libs = f"build/arm64libs/{version}"
        subprocess.check_call((*run, ".github/workflows/download-arm64-libs.py", libs))
        subprocess.check_call(
            (
                *build,
                "--config-setting=--build-option="
                + f"build_ext -L{libs} --plat-name=win-arm64 "
                + "build --plat-name=win-arm64 "
                + "bdist_wheel --plat-name=win-arm64",
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Keep the build directory")
    args = parser.parse_args()

    if sys.platform == "linux":
        build_all = build_on_linux
    elif sys.platform == "win32":
        build_all = build_on_windows
    else:
        sys.exit(f"Unsupported platform: {sys.platform}")

    # Every path and command in this script is relative to the repository root
    os.chdir(Path(__file__).resolve().parent)
    if not args.quick and BUILD.exists():
        shutil.rmtree(BUILD)
    build_all()


if __name__ == "__main__":
    main()
