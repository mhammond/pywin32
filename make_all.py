"""Builds the docs and every release wheel, with Microsoft Visual C++.

Check /build_env.md#build-environment to make sure you have all the required components installed,
and /build_env.md#cross-compiling-for-arm64-microsoft-visual-c-141-and-up for the ARM64 ones.

Pass --quick to keep the build directory from previous runs.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from build_tools.msvc_env import vcvarsall_environment

PYTHON_VERSIONS = ("3.9", "3.10", "3.11", "3.12", "3.13", "3.14", "3.15")
ARM64_PYTHON_VERSIONS = PYTHON_VERSIONS[1:]
WHEEL_TAGS = ("uvx", "--from", "wheel==0.48.0", "wheel", "tags")

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"


def run(*args: str | os.PathLike[str], env: dict[str, str] | None = None) -> None:
    print(">", *args, flush=True)
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Keep the build directory")
    if not parser.parse_args().quick and BUILD.exists():
        shutil.rmtree(BUILD)

    run(sys.executable, "AutoDuck/make.py")

    # Each architecture builds from its own MSVC environment, see /build_env.md#build
    env = vcvarsall_environment("x64_x86")
    for version in PYTHON_VERSIONS:
        run("py", f"-{version}-32", "-m", "build", "--wheel", env=env)

    env = vcvarsall_environment("x64")
    for version in PYTHON_VERSIONS:
        run("py", f"-{version}", "-m", "build", "--wheel", env=env)

    env = vcvarsall_environment("x64_arm64")
    for version in ARM64_PYTHON_VERSIONS:
        libs = BUILD / "arm64libs" / version
        # Out of dist, as it's named like the x64 wheel until retagged
        outdir = BUILD / "arm64-dist" / version
        run("py", f"-{version}", ".github/workflows/download-arm64-libs.py", libs)
        run(
            "py",
            f"-{version}",
            "-m",
            "build",
            "--wheel",
            f"--outdir={outdir}",
            f"--config-setting=setup-args=--cross-file={libs / 'cross-arm64.ini'}",
            env=env,
        )
        # On Windows, sysconfig ignores _PYTHON_HOST_PLATFORM, so meson-python tags the wheel for the build machine
        for wheel in outdir.glob("*.whl"):
            run(*WHEEL_TAGS, "--platform-tag=win_arm64", "--remove", wheel)
        DIST.mkdir(exist_ok=True)
        for wheel in outdir.glob("*.whl"):
            shutil.move(wheel, DIST / wheel.name)


if __name__ == "__main__":
    main()
