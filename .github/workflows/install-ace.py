"""Installs the 64-bit Microsoft Access Database Engine 2016 redistributable (the ACE OLE DB provider).

32-bit Python can use Microsoft.Jet.OLEDB.4.0, which ships with Windows, but 64-bit Python needs ACE.
The registered provider name is exported to later workflow steps as ADODBAPI_ACCESS_PROVIDER.
The download is direct because the Chocolatey package's link is dead.
"""

from __future__ import annotations

import os
import subprocess
import sys
import winreg
from pathlib import Path
from urllib.request import urlretrieve

URL = "https://download.microsoft.com/download/3/5/C/35C84C36-661A-44E6-9324-8786B8DBE231/accessdatabaseengine_X64.exe"
PROVIDERS = ("Microsoft.ACE.OLEDB.16.0", "Microsoft.ACE.OLEDB.12.0")


def registered_provider() -> str | None:
    for provider in PROVIDERS:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, provider))
        except OSError:
            continue
        return provider
    return None


def main() -> int:
    installer = (
        Path(os.environ.get("RUNNER_TEMP", ".")) / "accessdatabaseengine_X64.exe"
    )
    print("Downloading", URL)
    urlretrieve(URL, installer)
    result = subprocess.run([str(installer), "/quiet", "/norestart"], check=False)
    if result.returncode != 0:
        print("Access Database Engine installer exited with", result.returncode)
        return 1

    provider = registered_provider()
    if provider is None:
        print("No Microsoft.ACE.OLEDB provider is registered")
        return 1
    print("Using Access provider:", provider)
    github_env = os.environ.get("GITHUB_ENV")
    if github_env:
        with open(github_env, "a", encoding="utf-8") as f:
            f.write(f"ADODBAPI_ACCESS_PROVIDER={provider}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
