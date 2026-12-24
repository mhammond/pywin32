"""
Test configuration, imported by adodbapitest.py

TESTERS: no need to edit this file.
Choose engines with command-line switches and servers with ADODBAPI_* environment variables.
Run with --help to list both. The defaults are the original author's test servers.
.github/workflows/adodbapi_test.yaml is a working setup of every engine on one machine.
"""

from __future__ import annotations

import os
import platform
import random
import sys
import threading

import setuptestframework
import tryconnection

if "--help" in sys.argv:
    print("""Valid command-line switches are:
    --package - create a temporary test package
    --all - run all possible tests
    --time - do time format test
    --nojet - do not test against an ACCESS database file
    --mssql - test against Microsoft SQL server
    --pg - test against PostgreSQL
    --mysql - test against MariaDB
    --strict - fail (exit 1) if a requested database engine cannot be connected
    --threads[=N] - run the tests in N threads at once, by default one per CPU

    Server locations and credentials may be overridden with environment variables:
    ADODBAPI_ACCESS_PROVIDER
    ADODBAPI_MSSQL_HOST, _DATABASE, _USER, _PASSWORD, _PROVIDER  (empty _USER = Windows security)
    ADODBAPI_MYSQL_HOST, _PORT, _DATABASE, _USER, _PASSWORD, _DRIVER
    ADODBAPI_PG_HOST, _PORT, _DATABASE, _USER, _PASSWORD, _DRIVER
    """)
    exit()

# create a random name for temporary table names
_alphabet = "PYFGCRLAOEUIDHTNSQJKXBMWVZ"  # why, yes, I (vernondcole) do happen to use a dvorak keyboard


class _ThreadName(threading.local):
    def __init__(self):
        # Called again in every thread that uses the instance
        self.name = "".join([random.choice(_alphabet) for x in range(9)])

    def __str__(self):
        return self.name

    def __radd__(self, other: str):
        return other + self.name


tmp = _ThreadName()
"""A random name, different in every thread. Append it to a string, or use it in an f-string."""
mdb_name = "xx_" + tmp + ".mdb"  # generate a non-colliding name for the temporary .mdb
testfolder = setuptestframework.maketemp()

if "--package" in sys.argv:
    #  create a new adodbapi module
    pth = setuptestframework.makeadopackage(testfolder)
else:
    #  use the adodbapi module in which this file appears
    pth = setuptestframework.find_ado_path()
if pth not in sys.path:
    #  look here _first_ to find modules
    sys.path.insert(1, pth)

import adodbapi  # will (hopefully) be imported using the "pth" discovered above
from adodbapi import is64bit

# show versions
print(f"{sys.version=}, {platform.node()=}, {is64bit.os()=}, {is64bit.Python()=}")
print(adodbapi.version)

verbose: int | bool = False
for a in sys.argv:
    if a.startswith("--verbose"):
        arg: int | bool = True
        try:
            arg = int(a.split("=")[1])
        except IndexError:
            pass
        adodbapi.adodbapi.verbose = arg
        verbose = arg

threads = 1
for a in sys.argv:
    if a == "--threads" or a.startswith("--threads="):
        threads = max(1, int(a.partition("=")[2] or os.cpu_count() or 1))

doAllTests = "--all" in sys.argv
doAccessTest = not ("--nojet" in sys.argv)
doSqlServerTest = "--mssql" in sys.argv or doAllTests
doMySqlTest = "--mysql" in sys.argv or doAllTests
doPostgresTest = "--pg" in sys.argv or doAllTests
doTimeTest = ("--time" in sys.argv or doAllTests) and sys.platform == "win32"
strict = "--strict" in sys.argv
# The engines asked for on the command line. Each do...Test flag is reassigned below
# to whether its connection succeeded, so --strict compares the two.
requested = {
    "ACCESS": doAccessTest,
    "MS-SQL": doSqlServerTest,
    "MySQL": doMySqlTest,
    "PostgreSQL": doPostgresTest,
}


def env(name: str, default: str) -> str:
    """Read a test setting from environment variable ADODBAPI_<name>, else use default."""
    return os.environ.get("ADODBAPI_" + name, default)


# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
# # Connection settings, each overridable by its ADODBAPI_* variable
SQL_HOST_NODE = env("MSSQL_HOST", "testsql.2txt.us,1430")

if doAccessTest:
    c: dict[str, str | list[str] | None] = {
        "mdb": setuptestframework.makemdb(testfolder, mdb_name),
        # macro definition for keyword "provider" using macro "is64bit" -- see documentation
        # is64bit will return true for 64 bit versions of Python, so the macro will select the ACE provider
        "macro_is64bit": [
            "provider",
            "Microsoft.ACE.OLEDB.12.0",  # 64 bit provider
            "Microsoft.Jet.OLEDB.4.0",  # 32 bit provider
        ],
    }
    access_provider = env("ACCESS_PROVIDER", "")
    if access_provider:
        del c["macro_is64bit"]
        c["provider"] = access_provider

    # ;Mode=ReadWrite;Persist Security Info=False;Jet OLEDB:Bypass UserInfo Validation=True"
    connStrAccess = "Provider=%(provider)s;Data Source=%(mdb)s"
    print("    ...Testing ACCESS connection to {} file...".format(c["mdb"]))
    doAccessTest, connStrAccess, dbAccessconnect = tryconnection.try_connection(
        verbose, connStrAccess, 10, **c
    )

if doSqlServerTest:
    c = {
        "host": SQL_HOST_NODE,  # name of computer with SQL Server
        "database": env("MSSQL_DATABASE", "adotest"),
        # blank implies Windows security
        "user": env("MSSQL_USER", "adotestuser"),
        "password": env("MSSQL_PASSWORD", "Sq1234567"),
        # macro definition for keyword "security" using macro "auto_security"
        "macro_auto_security": "security",
        "provider": env("MSSQL_PROVIDER", "MSOLEDBSQL") + "; MARS Connection=True",
    }
    connStr = "Provider=%(provider)s; Initial Catalog=%(database)s; Data Source=%(host)s; %(security)s;"
    print(
        "    ...Testing MS-SQL login to {}...".format(c.get("host", "local SQLEXPRESS"))
    )
    (
        doSqlServerTest,
        connStrSQLServer,
        dbSqlServerconnect,
    ) = tryconnection.try_connection(verbose, connStr, 30, **c)

if doMySqlTest:
    c = {
        "host": env("MYSQL_HOST", "testmysql.2txt.us"),
        "database": env("MYSQL_DATABASE", "adodbapitest"),
        "user": env("MYSQL_USER", "adotest"),
        "password": env("MYSQL_PASSWORD", "12345678"),
        # note the nonstandard port for obfuscation
        "port": env("MYSQL_PORT", "3330"),
        "driver": env("MYSQL_DRIVER", "MySQL ODBC 5.1 Driver"),
        # turn on the 64 bit ODBC adapter only if needed
        "macro_is64bit": ["provider", "Provider=MSDASQL;"],
    }
    cs = (
        "%(provider)sDriver={%(driver)s};Server=%(host)s;Port=%(port)s;"
        + "Database=%(database)s;user=%(user)s;password=%(password)s;Option=3;"
    )
    print("    ...Testing MySql login to {}...".format(c["host"]))
    doMySqlTest, connStrMySql, dbMySqlconnect = tryconnection.try_connection(
        verbose, cs, 5, **c
    )


if doPostgresTest:
    _computername = env("PG_HOST", "testpg.2txt.us")
    _databasename = env("PG_DATABASE", "adotest")
    _username = env("PG_USER", "adotestuser")
    _password = env("PG_PASSWORD", "12345678")
    _pg_driver = env("PG_DRIVER", "")
    # note nonstandard port
    kws = {"timeout": 4, "port": env("PG_PORT", "5430")}
    if _pg_driver:
        kws["prov_drv"] = f"Provider=MSDASQL;Driver={{{_pg_driver}}}"
    else:
        kws["macro_is64bit"] = [
            "prov_drv",
            "Provider=MSDASQL;Driver={PostgreSQL Unicode(x64)}",
            "Driver=PostgreSQL Unicode",
        ]
    # get driver from https://www.postgresql.org/ftp/odbc/releases/
    # test using positional and keyword arguments (bad example for real code)
    print(f"    ...Testing PostgreSQL login to {_computername}...")
    doPostgresTest, connStrPostgres, dbPostgresConnect = tryconnection.try_connection(
        verbose,
        "%(prov_drv)s;Server=%(host)s;Database=%(database)s;uid=%(user)s;pwd=%(password)s;port=%(port)s;",
        _username,
        _password,
        _computername,
        _databasename,
        **kws,
    )

if strict:
    # The do...Test flags now say whether each connection succeeded (see `requested` above)
    connected = {
        "ACCESS": doAccessTest,
        "MS-SQL": doSqlServerTest,
        "MySQL": doMySqlTest,
        "PostgreSQL": doPostgresTest,
    }
    missing = [k for k, wanted in requested.items() if wanted and not connected[k]]
    if missing:
        print("*** --strict: could not connect to requested engine(s):", missing)
        setuptestframework.cleanup(testfolder, mdb_name)
        sys.exit(1)

if not (doAccessTest or doSqlServerTest or doMySqlTest or doPostgresTest):
    raise RuntimeError("No database engine found for testing")
