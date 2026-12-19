"""This module depends on the dbapi20 compliance tests created by Stuart Bishop
(see db-sig mailing list history for info)"""

from __future__ import annotations

import os
import platform
import random
import sys
import threading
import unittest

import dbapi20
import setuptestframework

print(__doc__)

_alphabet = "PYFGCRLAOEUIDHTNSQJKXBMWVZ"  # why, yes, I (vernondcole) do happen to use a dvorak keyboard
tmp = "".join([random.choice(_alphabet) for x in range(9)])
mdb_name = "xx_" + tmp + ".mdb"  # generate a non-colliding name for the temporary .mdb
testfolder = setuptestframework.maketemp()
if "--package" in sys.argv:
    pth = setuptestframework.makeadopackage(testfolder)
    sys.argv.remove("--package")
else:
    pth = setuptestframework.find_ado_path()
if pth not in sys.path:
    sys.path.insert(1, pth)

import adodbapi
from adodbapi import is64bit

db = adodbapi

if "--verbose" in sys.argv:
    db.adodbapi.verbose = 3

print(adodbapi.version)
print("Tested with dbapi20", dbapi20.__version__)

conn_kws = {
    "host": os.environ.get("ADODBAPI_MSSQL_HOST", "testsql.2txt.us,1430"),
    "name": os.environ.get("ADODBAPI_MSSQL_DATABASE", "adotest"),
    # blank implies Windows security
    "user": os.environ.get("ADODBAPI_MSSQL_USER", "adotestuser"),
    "password": os.environ.get("ADODBAPI_MSSQL_PASSWORD", "Sq1234567"),
    # macro definition for keyword "security" using macro "auto_security"
    "macro_auto_security": "security",
    "provider": (
        "Provider={};DataTypeCompatibility=80;MARS Connection=True;".format(
            os.environ.get("ADODBAPI_MSSQL_PROVIDER", "MSOLEDBSQL")
        )
    ),
}

connStr = "%(provider)s; %(security)s; Initial Catalog=%(name)s;Data Source=%(host)s"

# TODO: Set the database target from command line rather than using the PC name
node = platform.node()

if sys.platform == "win32" and node != "z-PC":
    pass  # default should make a local SQL Server connection
elif node == "xxx":  # try Postgres database
    connStr = "Driver={PostgreSQL Unicode};Server=25.223.161.222;Database=adotest;uid=adotestuser;pwd=12345678;"
elif node == "yyy":  # ACCESS data base is known to fail some tests.
    if is64bit.Python():
        driver = "Microsoft.ACE.OLEDB.12.0"
    else:
        driver = "Microsoft.Jet.OLEDB.4.0"
    testmdb = setuptestframework.makemdb(testfolder, mdb_name)
    connStr = rf"Provider={driver};Data Source={testmdb}"

print(f"Using Connection String like={connStr}")
print(f"Keywords={conn_kws!r}")


class test_adodbapi(dbapi20.DatabaseAPI20Test):
    driver = db
    connect_args = (connStr,)
    connect_kw_args = conn_kws

    def __init__(self, arg):
        dbapi20.DatabaseAPI20Test.__init__(self, arg)
        self._used_prefixes = set()

    # pytest-run-parallel runs the same test in several threads at once, between a single setUp and tearDown.
    # Each thread needs its own tables, so these can't be constants like in the base class.
    @property
    def table_prefix(self):
        prefix = f"dbapi20test_{threading.get_ident()}_"
        self._used_prefixes.add(prefix)
        return prefix

    @property
    def ddl1(self):
        return f"create table {self.table_prefix}booze (name varchar(20))"

    @property
    def ddl2(self):
        return f"create table {self.table_prefix}barflys (name varchar(20), drink varchar(30))"

    def getTestMethodName(self):
        return self.id().split(".")[-1]

    def setUp(self):
        # Call superclass setUp in case this does something in the future
        dbapi20.DatabaseAPI20Test.setUp(self)
        if self.getTestMethodName() == "test_callproc":
            con = self._connect()
            engine = con.dbms_name
            # print(f"Using database Engine={engine}")
            if engine != "MS Jet":
                sql = """
                    create procedure templower
                        @theData varchar(50)
                    as
                        select lower(@theData)
                """
            else:  # Jet
                sql = """
                    create procedure templower
                        (theData varchar(50))
                    as
                        select lower(theData);
                """
            cur = con.cursor()
            try:
                cur.execute(sql)
                con.commit()
            except:
                pass
            cur.close()
            con.close()
            self.lower_func = "templower"

    def tearDown(self):
        if self.getTestMethodName() == "test_callproc":
            con = self._connect()
            cur = con.cursor()
            try:
                cur.execute("drop procedure templower")
            except:
                pass
            con.commit()
        for prefix in self._used_prefixes:
            self.xddl1 = f"drop table {prefix}booze"
            self.xddl2 = f"drop table {prefix}barflys"
            dbapi20.DatabaseAPI20Test.tearDown(self)

    def help_nextset_setUp(self, cur):
        """Should create a procedure called deleteme, after the table prefix,
        that returns two result sets, first the number of rows in booze then "name from booze"
        """
        sql = f"""
            create procedure {self.table_prefix}deleteme as
            begin
                select count(*) from {self.table_prefix}booze
                select name from {self.table_prefix}booze
            end
        """
        cur.execute(sql)

    def help_nextset_tearDown(self, cur):
        """If cleaning up is needed after nextSetTest"""
        try:
            cur.execute(f"drop procedure {self.table_prefix}deleteme")
        except:
            pass

    def test_nextset(self):
        con = self._connect()
        try:
            cur = con.cursor()

            stmts = [self.ddl1] + self._populate()
            for sql in stmts:
                cur.execute(sql)

            self.help_nextset_setUp(cur)

            cur.callproc(f"{self.table_prefix}deleteme")
            numberofrows = cur.fetchone()
            assert isinstance(numberofrows, adodbapi.apibase.SQLrow)  # noqa: S101 # For type-checking purposes
            self.assertEqual(numberofrows[0], 6)
            self.assertTrue(cur.nextset())
            names = cur.fetchall()
            self.assertEqual(len(names), len(self.samples))
            s = cur.nextset()
            self.assertIsNone(s, "No more return sets, should return None")
        finally:
            try:
                self.help_nextset_tearDown(cur)
            finally:
                con.close()

    def test_setoutputsize(self):
        pass


if __name__ == "__main__":
    unittest.main()
    setuptestframework.cleanup(testfolder, None)
