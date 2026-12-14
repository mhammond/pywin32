"""Downloads the matching ARM64 Python libs for the running version of Python.

These libs are used for cross-compiling to ARM64. The directory is passed as
the only argument to this script. It also gets a Meson cross file, cross-arm64.ini,
to pass to the build with `--config-setting=setup-args=--cross-file=<dir>/cross-arm64.ini`
from a shell set up by `vcvarsall.bat x64_arm64`.
"""

import pathlib
import sys
import sysconfig
from urllib.request import urlretrieve
from zipfile import ZipFile

try:
    dest = pathlib.Path(sys.argv[1])
except IndexError:
    print("ERROR: Requires destination directory as sole argument")
    sys.exit(1)

dest = dest.absolute()
dest.mkdir(parents=True, exist_ok=True)

VERSION = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
if sys.version_info.releaselevel == "alpha":
    VERSION += f"-a{sys.version_info.serial}"  # pyright: ignore[reportConstantRedefinition]
if sys.version_info.releaselevel == "beta":
    VERSION += f"-b{sys.version_info.serial}"  # pyright: ignore[reportConstantRedefinition]
if sys.version_info.releaselevel == "candidate":
    VERSION += f"-rc{sys.version_info.serial}"  # pyright: ignore[reportConstantRedefinition]

PACKAGE = "pythonarm64" + (
    "-freethreaded" if sysconfig.get_config_var("Py_GIL_DISABLED") else ""
)
URL = f"https://www.nuget.org/api/v2/package/{PACKAGE}/{VERSION}"
DEST_PATH = dest / f"{PACKAGE}.{VERSION}.zip"

if DEST_PATH.is_file():
    print("Skipping download because", DEST_PATH, "exists")
else:
    print("Downloading", URL)
    urlretrieve(URL, DEST_PATH)
    print("Downloaded", DEST_PATH)

with ZipFile(DEST_PATH, "r") as zf:
    for name in zf.namelist():
        zip_path = pathlib.PurePath(name)
        if zip_path.parts[:2] == ("tools", "libs"):
            out_path = dest.joinpath(*zip_path.parts[2:])
            print("-", zip_path, "->", out_path)
            data = zf.read(name)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(data)

print("Download and extract complete")

LIBRARY = dest / (
    f"python{sys.version_info.major}{sys.version_info.minor}"
    + ("t" if sysconfig.get_config_var("Py_GIL_DISABLED") else "")
    + ".lib"
)
if not LIBRARY.is_file():
    print("ERROR:", LIBRARY, "wasn't in the package")
    sys.exit(1)
CROSS_FILE = dest / "cross-arm64.ini"
# The headers don't depend on the architecture, the running Python's do
CROSS_FILE.write_text(
    f"""\
[binaries]
c = 'cl'
cpp = 'cl'
ar = 'lib'
windres = 'rc'

[properties]
python_include_dir = {pathlib.Path(sysconfig.get_path("include")).as_posix()!r}
python_library = {LIBRARY.as_posix()!r}

[host_machine]
system = 'windows'
cpu_family = 'aarch64'
cpu = 'aarch64'
endian = 'little'
""",
    encoding="utf-8",
)
print("Wrote", CROSS_FILE)
