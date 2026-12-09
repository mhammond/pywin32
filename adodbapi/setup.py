"""adodbapi - A pure Python package implementing PEP 249 DB-API using Microsoft ADO."""

from pathlib import Path
from setuptools import setup

NAME, DESCRIPTION = (__doc__ or "").split(" - ", 1)

with open("adodbapi.py") as a:  # find the version string in the source code
    line = next(line for line in a if line.startswith("__version__"))
    VERSION = line.split('"')[1]
    print(f'adodbapi version="{VERSION}"')

setup(
    name=NAME,
    maintainer="Vernon Cole",
    maintainer_email="vernondcole@gmail.com",
    description=DESCRIPTION,
    url="https://sourceforge.net/projects/adodbapi",
    keywords="database ado odbc dbapi db-api Microsoft SQL",
    long_description=Path("README.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    license="LGPL",
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: GNU Library or Lesser General Public License (LGPL)",
        "Operating System :: Microsoft :: Windows",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3",
        "Programming Language :: SQL",
        "Topic :: Software Development",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Database",
    ],
    author="Henrik Ekelund, Vernon Cole, et.al.",
    author_email="vernondcole@gmail.com",
    platforms=["Windows", "Linux"],
    version=VERSION,
    python_requires=">=3.9",
    package_dir={"adodbapi": ""},
    packages=["adodbapi"],
)
