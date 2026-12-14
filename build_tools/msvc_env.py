"""Sets up the MSVC environment for a target architecture, like vcvarsall.bat does in a shell.

Meson only sets it up on its own when it finds no other compiler on PATH
(GitHub-hosted runners have MinGW's), and only for the machine's own architecture.

As a script, takes vcvarsall.bat's architecture argument (eg: x64, x64_x86, x64_arm64, arm64),
and exports the environment to the following steps of a GitHub Actions job, through $GITHUB_ENV.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def vcvarsall_environment(arch: str) -> dict[str, str]:
    """The environment vcvarsall.bat sets up for this architecture."""
    vswhere = Path(
        os.environ["ProgramFiles(x86)"], "Microsoft Visual Studio/Installer/vswhere.exe"
    )
    vs_install_path = subprocess.check_output(
        (
            vswhere,
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ),
        text=True,
    ).strip()
    if not vs_install_path:
        sys.exit("Could not find Visual Studio's C++ tools!")
    vcvarsall = Path(vs_install_path, "VC/Auxiliary/Build/vcvarsall.bat")
    # `set` lists the environment once vcvarsall.bat is done with it
    output = subprocess.check_output(
        f'cmd /s /c ""{vcvarsall}" {arch} >nul && set"', text=True
    )
    environment: dict[str, str] = {}
    for line in output.splitlines():
        name, separator, value = line.partition("=")
        if separator:
            environment[name] = value
    return environment


def main() -> None:
    try:
        (arch,) = sys.argv[1:]
    except ValueError:
        sys.exit("ERROR: Requires vcvarsall.bat's architecture as sole argument")
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as github_env:
        for name, value in vcvarsall_environment(arch).items():
            if os.environ.get(name) != value:
                print(name)
                github_env.write(f"{name}={value}\n")


if __name__ == "__main__":
    main()
