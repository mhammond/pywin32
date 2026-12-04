"""Installs the database drivers the adodbapi tests need for the running Python's bitness,
beyond those Chocolatey provides (MSOLEDBSQL, psqlODBC and the 64-bit MySQL Connector/ODBC).

64-bit Python: the Access Database Engine 2016 redistributable (the ACE OLE DB provider),
    downloaded directly because the Chocolatey package's link is dead. The registered provider
    name is exported to later workflow steps as ADODBAPI_ACCESS_PROVIDER.
32-bit Python: Access uses Microsoft.Jet.OLEDB.4.0, which ships with Windows. MySQL Connector/ODBC
    8.0 is the last series with a 32-bit build; Chocolatey's mysql.odbc package is 64-bit only.
"""

from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import sys
import winreg
from pathlib import Path
from urllib.request import urlretrieve

ACE_URL = "https://download.microsoft.com/download/3/5/C/35C84C36-661A-44E6-9324-8786B8DBE231/accessdatabaseengine_X64.exe"
ACE_PROVIDERS = ("Microsoft.ACE.OLEDB.16.0", "Microsoft.ACE.OLEDB.12.0")

MYSQL_ODBC_32_URL = "https://cdn.mysql.com/archives/mysql-connector-odbc-8.0/mysql-connector-odbc-8.0.46-win32.msi"
MYSQL_ODBC_32_SHA256 = (
    "710bd00850a67f07ebb5249142d872468352bfdd0878277e2bf39ea0129facc0"
)


def download(url: str, sha256: str | None = None) -> Path:
    path = Path(os.environ.get("RUNNER_TEMP", ".")) / url.rpartition("/")[2]
    print("Downloading", url)
    urlretrieve(url, path)
    if sha256 is not None:
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != sha256:
            raise RuntimeError(f"{path.name}: SHA-256 {actual}, expected {sha256}")
    return path


def run(*args: str) -> None:
    result = subprocess.run(args, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} exited with {result.returncode}")


def registered_ace_provider() -> str | None:
    for provider in ACE_PROVIDERS:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, provider))
        except OSError:
            continue
        return provider
    return None


def install_ace() -> None:
    run(str(download(ACE_URL)), "/quiet", "/norestart")
    provider = registered_ace_provider()
    if provider is None:
        raise RuntimeError("No Microsoft.ACE.OLEDB provider is registered")
    print("Using Access provider:", provider)
    github_env = os.environ.get("GITHUB_ENV")
    if github_env:
        with open(github_env, "a", encoding="utf-8") as f:
            f.write(f"ADODBAPI_ACCESS_PROVIDER={provider}\n")


def install_mysql_odbc_32() -> None:
    msi = download(MYSQL_ODBC_32_URL, MYSQL_ODBC_32_SHA256)
    run("msiexec", "/i", str(msi), "/quiet", "/norestart")


def main() -> int:
    try:
        if struct.calcsize("P") == 8:
            install_ace()
        else:
            install_mysql_odbc_32()
    except RuntimeError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
