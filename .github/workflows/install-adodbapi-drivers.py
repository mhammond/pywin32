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
import winreg
from pathlib import Path
from urllib.request import urlretrieve

ACE_URL = "https://download.microsoft.com/download/3/5/C/35C84C36-661A-44E6-9324-8786B8DBE231/accessdatabaseengine_X64.exe"
ACE_SHA256 = "04e96c9f1a1f7d251a88aececf1dc10ff65950392787427c00814a43308003de"
ACE_PROVIDERS = ("Microsoft.ACE.OLEDB.16.0", "Microsoft.ACE.OLEDB.12.0")

MYSQL_ODBC_32_URL = "https://cdn.mysql.com/archives/mysql-connector-odbc-8.0/mysql-connector-odbc-8.0.46-win32.msi"
MYSQL_ODBC_32_SHA256 = (
    "710bd00850a67f07ebb5249142d872468352bfdd0878277e2bf39ea0129facc0"
)


def download(url: str, sha256: str) -> Path:
    path = Path(os.environ.get("RUNNER_TEMP", ".")) / url.rpartition("/")[2]
    print("Downloading", url)
    urlretrieve(url, path)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != sha256:
        raise RuntimeError(f"{path.name}: SHA-256 {actual}, expected {sha256}")
    return path


def registered_ace_provider() -> str | None:
    for provider in ACE_PROVIDERS:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, provider))
        except OSError:
            continue
        return provider
    return None


def install_ace() -> None:
    subprocess.check_call((download(ACE_URL, ACE_SHA256), "/quiet", "/norestart"))
    provider = registered_ace_provider()
    if provider is None:
        raise RuntimeError("No Microsoft.ACE.OLEDB provider is registered")
    print("Using Access provider:", provider)
    github_env = os.environ.get("GITHUB_ENV")
    if github_env:
        with open(github_env, "a", encoding="utf-8") as file:
            file.write(f"ADODBAPI_ACCESS_PROVIDER={provider}\n")


def install_mysql_odbc_32() -> None:
    msi = download(MYSQL_ODBC_32_URL, MYSQL_ODBC_32_SHA256)
    subprocess.check_call(("msiexec", "/i", msi, "/quiet", "/norestart"))


if __name__ == "__main__":
    if struct.calcsize("P") == 8:
        install_ace()
    else:
        install_mysql_odbc_32()
