# Tests assume query results are not None, and fail anyway if they are.
# pyright: reportOptionalSubscript=false, reportOptionalMemberAccess=false, reportOptionalOperand=false
"""\
Unit tests for adodbapi
-----------------------

adodbapi - A python DB API 2.0 interface to Microsoft ADO

Copyright (C) 2002  Henrik Ekelund

This library is free software; you can redistribute it and/or
modify it under the terms of the GNU Lesser General Public
License as published by the Free Software Foundation; either
version 2.1 of the License, or (at your option) any later version.

This library is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public
License along with this library; if not, write to the Free Software
Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA

Updates by Vernon Cole
"""

import contextlib
import copy
import datetime
import decimal
import io
import os
import random
import runpy
import shutil
import string
import sys
import threading
import time
import unittest
from abc import abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Generic, TypeVar
from unittest import mock

import adodbapitestconfig as config  # run the configuration module. # will set sys.path to find correct version of adodbapi
import setuptestframework
import tryconnection  # in our code below, all our switches are from config.whatever

import adodbapi
import adodbapi.apibase as api


def randomstring(length):
    return "".join([random.choice(string.ascii_letters) for n in range(32)])


class CommonDBTests(unittest.TestCase):
    """Self contained super-simple tests in easy syntax, should work on everything between mySQL and Oracle"""

    def setUp(self):
        self.engine = "unknown"

    def getEngine(self):
        return self.engine

    # This must be set by a subclass
    db: Callable[..., adodbapi.Connection]
    conn: adodbapi.Connection

    @abstractmethod
    def getConnection(self) -> adodbapi.Connection:
        raise NotImplementedError

    @abstractmethod
    def getAnotherConnection(self, addkeys=None) -> adodbapi.Connection:
        raise NotImplementedError

    def getCursor(self):
        return self.getConnection().cursor()

    def testConnection(self):
        crsr = self.getCursor()
        self.assertEqual(crsr.__class__.__name__, "Cursor")

    def testErrorHandlerInherits(self):
        def mycallable(connection, cursor, errorclass, errorvalue):
            return  # does not raise anything

        conn = self.getConnection()
        conn.errorhandler = mycallable
        crsr = conn.cursor()
        self.assertEqual(
            crsr.errorhandler,
            mycallable,
            "Error handler on crsr should be same as on connection",
        )

    def testDefaultErrorHandlerConnection(self):
        conn = self.getConnection()
        del conn.messages[:]
        try:
            conn.close()
            conn.commit()  # Should not be able to use connection after it is closed
        except:
            self.assertEqual(len(conn.messages), 1)
            self.assertEqual(len(conn.messages[0]), 2)
            self.assertEqual(conn.messages[0][0], api.ProgrammingError)

    def testOwnErrorHandlerConnection(self):
        def mycallable(connection, cursor, errorclass, errorvalue):
            return  # does not raise anything

        conn = self.getConnection()
        conn.errorhandler = mycallable
        conn.close()
        conn.commit()  # Should not be able to use connection after it is closed
        self.assertEqual(len(conn.messages), 0)

        conn.errorhandler = None  # This should bring back the standard error handler
        try:
            conn.close()
            conn.commit()  # Should not be able to use connection after it is closed
        except:
            pass
        # The Standard errorhandler appends error to messages attribute
        self.assertGreater(
            len(conn.messages),
            0,
            "Setting errorhandler to None should bring back the standard error handler",
        )

    def testDefaultErrorHandlerCursor(self):
        crsr = self.getConnection().cursor()
        del crsr.messages[:]
        try:
            crsr.execute("SELECT abbtytddrf FROM dasdasd")
        except:
            self.assertEqual(len(crsr.messages), 1)
            self.assertEqual(len(crsr.messages[0]), 2)
            self.assertEqual(crsr.messages[0][0], api.DatabaseError)

    def testOwnErrorHandlerCursor(self):
        def mycallable(connection, cursor, errorclass, errorvalue):
            return  # does not raise anything

        crsr = self.getConnection().cursor()
        crsr.errorhandler = mycallable
        crsr.execute("SELECT abbtytddrf FROM dasdasd")
        self.assertEqual(len(crsr.messages), 0)

        crsr.errorhandler = None  # This should bring back the standard error handler
        try:
            crsr.execute("SELECT abbtytddrf FROM dasdasd")
        except:
            pass
        # The Standard errorhandler appends error to messages attribute
        self.assertGreater(
            len(crsr.messages),
            0,
            "Setting errorhandler to None should bring back the standard error handler",
        )

    # DB-API 2.0's errorhandler receives the argument errorclass is instantiated with,
    # so the raised error's args[0] must be that plain value, not a wrapped exception.
    def testErrorValueIsConstructionArgumentConnection(self):
        conn = self.getConnection()
        del conn.messages[:]
        with self.assertRaises(api.NotSupportedError) as cm:
            conn.paramstyle = "not a paramstyle"  # pyright: ignore[reportAttributeAccessIssue]
        errorvalue = cm.exception.args[0]
        self.assertIsInstance(errorvalue, str)
        self.assertIn("not a paramstyle", errorvalue)
        self.assertEqual(conn.messages, [(api.NotSupportedError, errorvalue)])

    def testErrorValueIsConstructionArgumentCursor(self):
        crsr = self.getConnection().cursor()
        del crsr.messages[:]
        with self.assertRaises(api.DatabaseError) as cm:
            crsr.execute("SELECT abbtytddrf FROM dasdasd")
        errorvalue = cm.exception.args[0]
        self.assertIsInstance(errorvalue, str)
        self.assertEqual(crsr.messages, [(type(cm.exception), errorvalue)])

    def testOwnErrorHandlerReceivesConstructionArgument(self):
        received = []

        def mycallable(connection, cursor, errorclass, errorvalue):
            # does not raise anything
            received.append((connection, cursor, errorclass, errorvalue))

        conn = self.getConnection()
        conn.errorhandler = mycallable
        conn.paramstyle = "not a paramstyle"  # pyright: ignore[reportAttributeAccessIssue]
        self.assertEqual(len(received), 1)
        connection, cursor, errorclass, errorvalue = received[0]
        self.assertIs(connection, conn)
        self.assertIsNone(cursor)
        self.assertIs(errorclass, api.NotSupportedError)
        self.assertIsInstance(errorvalue, str)

    def testUserDefinedConversions(self):
        try:
            duplicatingConverter = lambda aStringField: aStringField * 2
            self.assertEqual(duplicatingConverter("gabba"), "gabbagabba")

            self.helpForceDropOnTblTemp()
            conn = self.getConnection()
            # the variantConversions attribute should not exist on a normal connection object
            self.assertRaises(AttributeError, lambda x: conn.variantConversions[x], [2])
            # create a variantConversions attribute on the connection
            conn.variantConversions = copy.copy(api.variantConversions)
            crsr = conn.cursor()
            tabdef = f"CREATE TABLE xx_{config.tmp} (fldData VARCHAR(100) NOT NULL, fld2 VARCHAR(20))"
            crsr.execute(tabdef)
            crsr.execute(
                f"INSERT INTO xx_{config.tmp}(fldData,fld2) VALUES('gabba','booga')"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp}(fldData,fld2) VALUES('hey','yo')"
            )
            # change converter for ALL adoStringTypes columns
            conn.variantConversions[api.adoStringTypes] = duplicatingConverter
            crsr.execute(f"SELECT fldData,fld2 FROM xx_{config.tmp} ORDER BY fldData")

            rows = crsr.fetchall()
            assert isinstance(rows, api.SQLrows)  # noqa: S101 # For type-checking purposes
            row = rows[0]
            self.assertEqual(row[0], "gabbagabba")
            row = rows[1]
            self.assertEqual(row[0], "heyhey")
            self.assertEqual(row[1], "yoyo")

            upcaseConverter = lambda aStringField: aStringField.upper()
            self.assertEqual(upcaseConverter("upThis"), "UPTHIS")

            # now use a single column converter
            rows.converters[1] = upcaseConverter  # convert second column
            self.assertEqual(row[0], "heyhey")  # first will be unchanged
            self.assertEqual(row[1], "YO")  # second will convert to upper case

        finally:
            try:
                del conn.variantConversions  # Restore the default
            except:
                pass
            self.helpRollbackTblTemp()

    def helpTestDataType(
        self,
        sqlDataTypeString,
        DBAPIDataTypeString,
        pyData,
        pyDataInputAlternatives=None,
        compareAlmostEqual=None,
        allowedReturnValues=None,
    ):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        crsr = conn.cursor()
        tabdef = (
            f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldData """
            + sqlDataTypeString
            + ")\n"
        )

        crsr.execute(tabdef)

        # Test Null values mapped to None
        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldId) VALUES (1)")

        crsr.execute(f"SELECT fldId,fldData FROM xx_{config.tmp}")
        rs = crsr.fetchone()
        self.assertEqual(rs[1], None)  # Null should be mapped to None
        self.assertEqual(rs[0], 1)

        # Test description related
        descTuple = crsr.description[1]
        self.assertIn(descTuple[0], {"fldData", "flddata"})

        if DBAPIDataTypeString == "STRING":
            self.assertEqual(
                descTuple[1], api.STRING, f"expected one of {api.STRING.values}"
            )
        elif DBAPIDataTypeString == "NUMBER":
            self.assertEqual(
                descTuple[1], api.NUMBER, f"expected one of {api.NUMBER.values}"
            )
        elif DBAPIDataTypeString == "BINARY":
            self.assertEqual(
                descTuple[1], api.BINARY, f"expected one of {api.BINARY.values}"
            )
        elif DBAPIDataTypeString == "DATETIME":
            self.assertEqual(
                descTuple[1], api.DATETIME, f"expected one of {api.DATETIME.values}"
            )
        elif DBAPIDataTypeString == "ROWID":
            self.assertEqual(
                descTuple[1], api.ROWID, f"expected one of {api.ROWID.values}"
            )
        elif DBAPIDataTypeString == "UUID":
            self.assertEqual(
                descTuple[1], api.OTHER, f"expected one of {api.OTHER.values}"
            )
        else:
            raise NotImplementedError  # "DBAPIDataTypeString not provided"

        # Test data binding
        inputs = [pyData]
        if pyDataInputAlternatives:
            inputs.extend(pyDataInputAlternatives)
        inputs = set(inputs)  # removes redundant string==unicode tests
        fldId = 1
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    f"INSERT INTO xx_{config.tmp} (fldId,fldData) VALUES (?,?)",
                    (fldId, inParam),
                )
            except:
                conn.printADOerrors()
                raise
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp} WHERE ?=fldID", [fldId])
            rs = crsr.fetchone()
            if allowedReturnValues:
                allowedTypes = tuple([type(aRV) for aRV in allowedReturnValues])
                self.assertIsInstance(rs[0], allowedTypes)
            else:
                self.assertIsInstance(rs[0], type(pyData))

            if compareAlmostEqual and DBAPIDataTypeString == "DATETIME":
                iso1 = adodbapi.dateconverter.DateObjectToIsoFormatString(rs[0])
                iso2 = adodbapi.dateconverter.DateObjectToIsoFormatString(pyData)
                self.assertEqual(iso1, iso2)
            elif compareAlmostEqual:
                s = float(pyData)
                v = rs[0]
                if v is None:
                    self.fail("fldData is unexpectedly NULL")
                self.assertAlmostEqual(float(v), s, delta=abs(s) * 0.00001)
            else:
                if allowedReturnValues:
                    self.assertIn(rs[0], allowedReturnValues)
                else:
                    self.assertEqual(
                        rs[0],
                        pyData,
                        f'Values are not equal recvd="{rs[0]}", expected="{pyData}"',
                    )

    def testDataTypeFloat(self):
        self.helpTestDataType("real", "NUMBER", 3.45, compareAlmostEqual=True)
        self.helpTestDataType("float", "NUMBER", 1.79e37, compareAlmostEqual=True)

    def testDataTypeDecimal(self):
        self.helpTestDataType(
            "decimal(18,2)",
            "NUMBER",
            3.45,
            allowedReturnValues=["3.45", "3,45", decimal.Decimal("3.45")],
        )
        self.helpTestDataType(
            "numeric(18,2)",
            "NUMBER",
            3.45,
            allowedReturnValues=["3.45", "3,45", decimal.Decimal("3.45")],
        )
        self.helpTestDataType(
            "decimal(20,2)",
            "NUMBER",
            444444444444444444,
            allowedReturnValues=[
                "444444444444444444.00",
                "444444444444444444,00",
                decimal.Decimal("444444444444444444"),
            ],
        )
        if self.getEngine() == "MSSQL":
            self.helpTestDataType(
                "uniqueidentifier",
                "UUID",
                "{71A4F49E-39F3-42B1-A41E-48FF154996E6}",
                allowedReturnValues=["{71A4F49E-39F3-42B1-A41E-48FF154996E6}"],
            )

    def testDataTypeMoney(self):  # v2.1 Cole -- use decimal for money
        if self.getEngine() == "MySQL":
            self.helpTestDataType(
                "DECIMAL(20,4)", "NUMBER", decimal.Decimal("-922337203685477.5808")
            )
        elif self.getEngine() == "PostgreSQL":
            self.helpTestDataType(
                "money",
                "NUMBER",
                decimal.Decimal("-922337203685477.5808"),
                compareAlmostEqual=True,
                allowedReturnValues=[
                    -922337203685477.5808,
                    decimal.Decimal("-922337203685477.5808"),
                ],
            )
        else:
            self.helpTestDataType("smallmoney", "NUMBER", decimal.Decimal("214748.02"))
            self.helpTestDataType(
                "money", "NUMBER", decimal.Decimal("-922337203685477.5808")
            )

    def testDataTypeInt(self):
        if self.getEngine() != "PostgreSQL":
            self.helpTestDataType("tinyint", "NUMBER", 115)
        self.helpTestDataType("smallint", "NUMBER", -32768)
        if self.getEngine() not in {"ACCESS", "PostgreSQL"}:
            # Insert True, not 1: MySQL Connector/ODBC sends integer parameters as text,
            # so 1 reaches a BIT(1) column as '1' (0x31), too long. Engines read BIT back as int.
            # Does not work correctly with access
            self.helpTestDataType("bit", "NUMBER", True, allowedReturnValues=[1, True])
        if self.getEngine() in {"MSSQL", "PostgreSQL"}:
            self.helpTestDataType(
                "bigint",
                "NUMBER",
                3000000000,
                allowedReturnValues=[3000000000, 3000000000],
            )
        self.helpTestDataType("int", "NUMBER", 2147483647)

    def testDataTypeChar(self):
        for sqlDataType in ("char(6)", "nchar(6)"):
            self.helpTestDataType(
                sqlDataType,
                "STRING",
                "spam  ",
                allowedReturnValues=["spam", "spam", "spam  ", "spam  "],
            )

    def testDataTypeVarChar(self):
        if self.getEngine() == "MySQL":
            stringKinds = ["varchar(10)", "text"]
        elif self.getEngine() == "PostgreSQL":
            stringKinds = ["varchar(10)", "text", "character varying"]
        else:
            stringKinds = [
                "varchar(10)",
                "nvarchar(10)",
                "text",
                "ntext",
            ]  # ,"varchar(max)"]

        for sqlDataType in stringKinds:
            self.helpTestDataType(sqlDataType, "STRING", "spam", ["spam"])

    def testDataTypeDate(self):
        if self.getEngine() == "PostgreSQL":
            dt = "timestamp"
        else:
            dt = "datetime"
        self.helpTestDataType(
            dt, "DATETIME", adodbapi.Date(2002, 10, 28), compareAlmostEqual=True
        )
        # On ODBC (MySQL, PostgreSQL) the time of day used to be dropped
        self.helpTestDataType(
            dt,
            "DATETIME",
            adodbapi.Timestamp(2002, 10, 28, 12, 15, 1),
            compareAlmostEqual=True,
        )
        if self.getEngine() not in {"MySQL", "PostgreSQL"}:
            self.helpTestDataType(
                "smalldatetime",
                "DATETIME",
                adodbapi.Date(2002, 10, 28),
                compareAlmostEqual=True,
            )

    def testDataTypeBinary(self):
        binfld = b"\x07\x00\xe2\x40*"
        arv = [binfld, adodbapi.Binary(binfld), bytes(binfld)]
        if self.getEngine() == "PostgreSQL":
            self.helpTestDataType(
                "bytea", "BINARY", adodbapi.Binary(binfld), allowedReturnValues=arv
            )
        else:
            self.helpTestDataType(
                "binary(5)", "BINARY", adodbapi.Binary(binfld), allowedReturnValues=arv
            )
            self.helpTestDataType(
                "varbinary(100)",
                "BINARY",
                adodbapi.Binary(binfld),
                allowedReturnValues=arv,
            )
            if self.getEngine() != "MySQL":
                self.helpTestDataType(
                    "image", "BINARY", adodbapi.Binary(binfld), allowedReturnValues=arv
                )

    def helpRollbackTblTemp(self):
        self.helpForceDropOnTblTemp()

    def helpForceDropOnTblTemp(self):
        conn = self.getConnection()
        with conn.cursor() as crsr:
            try:
                crsr.execute(f"DROP TABLE xx_{config.tmp}")
                if not conn.autocommit:
                    conn.commit()
            except:
                pass

    def helpCreateAndPopulateTableTemp(self, crsr):
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldData INTEGER
            )
            """
        try:  # EAFP
            crsr.execute(tabdef)
        except api.DatabaseError:  # was not dropped before
            self.helpForceDropOnTblTemp()  # so drop it now
            crsr.execute(tabdef)
        for i in range(9):  # note: this poor SQL code, but a valid test
            crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES ({i})")
            # NOTE: building the test table without using parameter substitution

    def testFetchAll(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 9)
        # test slice of rows
        i = 3
        for row in rs[3:-2]:  # should have rowid 3..6
            self.assertEqual(row[0], i)
            i += 1
        self.helpRollbackTblTemp()

    def testPreparedStatement(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.prepare(f"SELECT fldData FROM xx_{config.tmp}")
        crsr.execute(crsr.command)  # remember the one that was prepared
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 9)
        self.assertEqual(rs[2][0], 2)
        self.helpRollbackTblTemp()

    def testWrongPreparedStatement(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.prepare("SELECT * FROM nowhere")
        crsr.execute(
            f"SELECT fldData FROM xx_{config.tmp}"
        )  # should execute this one, not the prepared one
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 9)
        self.assertEqual(rs[2][0], 2)
        self.helpRollbackTblTemp()

    def testIterator(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        for i, row in enumerate(
            crsr
        ):  # using cursor as an iterator, rather than fetchxxx
            self.assertEqual(row[0], i)
        self.helpRollbackTblTemp()

    def testExecuteMany(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        seq_of_values = [(111,), (222,)]
        crsr.executemany(
            f"INSERT INTO xx_{config.tmp} (fldData) VALUES (?)", seq_of_values
        )
        if crsr.rowcount == -1:
            print(
                self.getEngine()
                + " Provider does not support rowcount (on .executemany())"
            )
        else:
            self.assertEqual(crsr.rowcount, 2)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 11)
        self.helpRollbackTblTemp()

    def testRowCount(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        if crsr.rowcount == -1:
            # print("provider does not support rowcount on select")
            pass
        else:
            self.assertEqual(crsr.rowcount, 9)
        self.helpRollbackTblTemp()

    def testRowCountNoRecordset(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"DELETE FROM xx_{config.tmp} WHERE fldData >= 5")
        if crsr.rowcount == -1:
            print(self.getEngine() + " Provider does not support rowcount (on DELETE)")
        else:
            self.assertEqual(crsr.rowcount, 4)
        self.helpRollbackTblTemp()

    def testFetchMany(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        rs = crsr.fetchmany(3)
        self.assertEqual(len(rs), 3)
        rs = crsr.fetchmany(5)
        self.assertEqual(len(rs), 5)
        rs = crsr.fetchmany(5)
        self.assertEqual(len(rs), 1)  # Asked for five, but there is only one left
        self.helpRollbackTblTemp()

    def testFetchManyWithArraySize(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
        rs = crsr.fetchmany()
        self.assertEqual(len(rs), 1)  # arraysize Defaults to one
        crsr.arraysize = 4
        rs = crsr.fetchmany()
        self.assertEqual(len(rs), 4)
        rs = crsr.fetchmany()
        self.assertEqual(len(rs), 4)
        rs = crsr.fetchmany()
        self.assertEqual(len(rs), 0)
        self.helpRollbackTblTemp()

    def testErrorConnect(self):
        conn = self.getConnection()
        conn.close()
        self.assertRaises(api.DatabaseError, self.db, "not a valid connect string", {})

    def testRowIterator(self):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        crsr = conn.cursor()
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldTwo integer,
                fldThree integer,
                fldFour integer)
                """
        crsr.execute(tabdef)

        inputs = [(2, 3, 4), (102, 103, 104)]
        fldId = 1
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    f"INSERT INTO xx_{config.tmp} (fldId,fldTwo,fldThree,fldFour) VALUES (?,?,?,?)",
                    (fldId, inParam[0], inParam[1], inParam[2]),
                )
            except:
                conn.printADOerrors()
                raise
            crsr.execute(
                f"SELECT fldTwo,fldThree,fldFour FROM xx_{config.tmp} WHERE ?=fldID",
                [fldId],
            )
            rec = crsr.fetchone()
            assert isinstance(rec, api.SQLrow)  # noqa: S101 # For type-checking purposes
            # check that stepping through an emulated row works
            for j in range(len(inParam)):
                self.assertEqual(rec[j], inParam[j])
            # check that we can get a complete tuple from a row
            self.assertEqual(tuple(rec), inParam)
            # test that slices of rows work
            slice1 = tuple(rec[:-1])
            slice2 = tuple(inParam[0:2])
            self.assertEqual(slice1, slice2)
            # now test named column retrieval
            self.assertEqual(rec["fldTwo"], inParam[0])
            self.assertEqual(rec.fldThree, inParam[1])
            self.assertEqual(rec.fldFour, inParam[2])
            # unknown column names must raise, not return None
            with self.assertRaises(KeyError):
                rec["no_such_column"]
            with self.assertRaises(AttributeError):
                rec.no_such_column
        # test array operation
        # note that the fields vv        vv     vv    are out of order
        crsr.execute(f"select fldThree,fldFour,fldTwo from xx_{config.tmp}")
        recs = crsr.fetchall()
        assert isinstance(recs, api.SQLrows)  # noqa: S101 # For type-checking purposes
        self.assertEqual(recs[1][0], 103)
        self.assertEqual(recs[0][1], 4)
        self.assertEqual(recs[1]["fldFour"], 104)
        self.assertEqual(recs[0, 0], 3)
        self.assertEqual(recs[0, "fldTwo"], 2)
        self.assertEqual(recs[1, 2], 102)
        for i in range(1):
            for j in range(2):
                self.assertEqual(recs[i][j], recs[i, j])

    def testFormatParamstyle(self):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        conn.paramstyle = "format"  # test nonstandard use of paramstyle
        crsr = conn.cursor()
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldData varchar(10),
                fldConst varchar(30))
                """
        crsr.execute(tabdef)

        inputs = ["one", "two", "three"]
        fldId = 2
        for inParam in inputs:
            fldId += 1
            sql = (
                "INSERT INTO xx_"
                + config.tmp
                + " (fldId,fldConst,fldData) VALUES (%s,'thi%s :may cause? trouble', %s)"
            )
            try:
                crsr.execute(sql, (fldId, inParam))
            except:
                conn.printADOerrors()
                raise
            crsr.execute(
                "SELECT fldData, fldConst FROM xx_" + config.tmp + " WHERE %s=fldID",
                [fldId],
            )
            rec = crsr.fetchone()
            self.assertEqual(
                rec[0],
                inParam,
                f'returned value:"{rec[0]}" != test value:"{inParam}"',
            )
            self.assertEqual(rec[1], "thi%s :may cause? trouble")

        # now try an operation with a "%s" as part of a literal
        sel = (
            "insert into xx_" + config.tmp + " (fldId,fldData) VALUES (%s,'four%sfive')"
        )
        params = (20,)
        crsr.execute(sel, params)

        # test the .query implementation
        self.assertIn("(?,", crsr.query)
        # test the .command attribute
        self.assertEqual(crsr.command, sel)

        # test the .parameters attribute
        self.assertEqual(crsr.parameters, params)
        # now make sure the data made it
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=20")
        rec = crsr.fetchone()
        self.assertEqual(rec[0], "four%sfive")

    def testNamedParamstyle(self):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        crsr = conn.cursor()
        crsr.paramstyle = "named"  # test nonstandard use of paramstyle
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldData varchar(10))
                """
        crsr.execute(tabdef)

        inputs = ["four", "five", "six"]
        fldId = 10
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    f"INSERT INTO xx_{config.tmp} (fldId,fldData) VALUES (:Id,:f_Val)",
                    {"f_Val": inParam, "Id": fldId},
                )
            except:
                conn.printADOerrors()
                raise
            crsr.execute(
                f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=:Id", {"Id": fldId}
            )
            rec = crsr.fetchone()
            self.assertEqual(
                rec[0],
                inParam,
                f'returned value:"{rec[0]}" != test value:"{inParam}"',
            )
        # now a test with a ":" as part of a literal
        crsr.execute(
            f"insert into xx_{config.tmp} (fldId,fldData) VALUES (:xyz,'six:five')",
            {"xyz": 30},
        )
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=30")
        rec = crsr.fetchone()
        self.assertEqual(rec[0], "six:five")

    def testPyformatParamstyle(self):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        crsr = conn.cursor()
        crsr.paramstyle = "pyformat"  # test nonstandard use of paramstyle
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldData varchar(10))
                """
        crsr.execute(tabdef)

        inputs = ["four", "five", "six"]
        fldId = 10
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    f"INSERT INTO xx_{config.tmp} (fldId,fldData) VALUES (%(Id)s,%(f_Val)s)",
                    {"f_Val": inParam, "Id": fldId},
                )
            except:
                conn.printADOerrors()
                raise
            crsr.execute(
                f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=%(Id)s",
                {"Id": fldId},
            )
            rec = crsr.fetchone()
            self.assertEqual(
                rec[0],
                inParam,
                f'returned value:"{rec[0]}" != test value:"{inParam}"',
            )
        # now a test with a "%" as part of a literal
        crsr.execute(
            f"insert into xx_{config.tmp} (fldId,fldData) VALUES (%(xyz)s,'six%five')",
            {"xyz": 30},
        )
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=30")
        rec = crsr.fetchone()
        self.assertEqual(rec[0], "six%five")

    def testAutomaticParamstyle(self):
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        conn.paramstyle = "dynamic"  # test nonstandard use of paramstyle
        crsr = conn.cursor()
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                fldId integer NOT NULL,
                fldData varchar(10),
                fldConst varchar(30))
                """
        crsr.execute(tabdef)
        inputs = ["one", "two", "three"]
        fldId = 2
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    "INSERT INTO xx_"
                    + config.tmp
                    + " (fldId,fldConst,fldData) VALUES (?,'thi%s :may cause? troub:1e', ?)",
                    (fldId, inParam),
                )
            except:
                conn.printADOerrors()
                raise
            trouble = "thi%s :may cause? troub:1e"
            crsr.execute(
                "SELECT fldData, fldConst FROM xx_" + config.tmp + " WHERE ?=fldID",
                [fldId],
            )
            rec = crsr.fetchone()
            self.assertEqual(
                rec[0],
                inParam,
                f'returned value:"{rec[0]}" != test value:"{inParam}"',
            )
            self.assertEqual(rec[1], trouble)
        # inputs = ["four", "five", "six"]
        fldId = 10
        for inParam in inputs:
            fldId += 1
            try:
                crsr.execute(
                    f"INSERT INTO xx_{config.tmp} (fldId,fldData) VALUES (:Id,:f_Val)",
                    {"f_Val": inParam, "Id": fldId},
                )
            except:
                conn.printADOerrors()
                raise
            crsr.execute(
                f"SELECT fldData FROM xx_{config.tmp} WHERE :Id=fldID", {"Id": fldId}
            )
            rec = crsr.fetchone()
            self.assertEqual(
                rec[0],
                inParam,
                f'returned value:"{rec[0]}" != test value:"{inParam}"',
            )
        # now a test with a ":" as part of a literal -- and use a prepared query
        ppdcmd = f"insert into xx_{config.tmp} (fldId,fldData) VALUES (:xyz,'six:five')"
        crsr.prepare(ppdcmd)
        crsr.execute(ppdcmd, {"xyz": 30})
        crsr.execute(f"SELECT fldData FROM xx_{config.tmp} WHERE fldID=30")
        rec = crsr.fetchone()
        self.assertEqual(rec[0], "six:five")

    def testRollBack(self):
        conn = self.getConnection()
        crsr = conn.cursor()
        self.assertFalse(crsr.connection.autocommit, "Unexpected beginning condition")
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.connection.commit()  # commit the first bunch

        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES(100)")

        selectSql = f"SELECT fldData FROM xx_{config.tmp} WHERE fldData=100"
        crsr.execute(selectSql)
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 1)
        self.conn.rollback()
        crsr.execute(selectSql)
        self.assertIsNone(
            crsr.fetchone(),
            "cursor.fetchone should return None if a query retrieves no rows",
        )
        crsr.execute(f"SELECT fldData from xx_{config.tmp}")
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 9, "the original records should still be present")
        self.helpRollbackTblTemp()

    def testCommit(self):
        try:
            con2 = self.getAnotherConnection()
        except NotImplementedError:
            return  # should be "SKIP" for ACCESS
        self.assertFalse(con2.autocommit, "default should be manual commit")
        crsr = con2.cursor()
        self.helpCreateAndPopulateTableTemp(crsr)

        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES(100)")
        con2.commit()

        selectSql = f"SELECT fldData FROM xx_{config.tmp} WHERE fldData=100"
        crsr.execute(selectSql)
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 1)
        crsr.close()
        con2.close()
        conn = self.getConnection()
        crsr = self.getCursor()
        with conn.cursor() as crsr:
            crsr.execute(selectSql)
            rs = crsr.fetchall()
            self.assertEqual(len(rs), 1)
            self.assertEqual(rs[0][0], 100)
        self.helpRollbackTblTemp()

    def testAutoRollback(self):
        try:
            con2 = self.getAnotherConnection()
        except NotImplementedError:
            return  # should be "SKIP" for ACCESS
        self.assertFalse(con2.autocommit, "unexpected beginning condition")
        crsr = con2.cursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES(100)")
        selectSql = f"SELECT fldData FROM xx_{config.tmp} WHERE fldData=100"
        crsr.execute(selectSql)
        rs = crsr.fetchall()
        self.assertEqual(len(rs), 1)
        crsr.close()
        con2.close()
        crsr = self.getCursor()
        try:
            crsr.execute(
                selectSql
            )  # closing the connection should have forced rollback
            row = crsr.fetchone()
        except api.DatabaseError:
            row = None  # if the entire table disappeared the rollback was perfect and the test passed
        self.assertIsNone(
            row, "cursor.fetchone should return None if a query retrieves no rows"
        )
        self.helpRollbackTblTemp()

    def testAutoCommit(self):
        try:
            ac_conn = self.getAnotherConnection({"autocommit": True})
        except NotImplementedError:
            return  # should be "SKIP" for ACCESS
        crsr = ac_conn.cursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES(100)")
        crsr.close()
        with self.getCursor() as crsr:
            selectSql = f"SELECT fldData from xx_{config.tmp}"
            crsr.execute(
                selectSql
            )  # closing the connection should _not_ have forced rollback
            rs = crsr.fetchall()
            self.assertEqual(len(rs), 10, "all records should still be present")
        ac_conn.close()
        self.helpRollbackTblTemp()

    def testSwitchedAutoCommit(self):
        try:
            ac_conn = self.getAnotherConnection()
        except NotImplementedError:
            return  # should be "SKIP" for ACCESS
        ac_conn.autocommit = True
        crsr = ac_conn.cursor()
        self.helpCreateAndPopulateTableTemp(crsr)
        crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES(100)")
        crsr.close()
        conn = self.getConnection()
        ac_conn.close()
        with self.getCursor() as crsr:
            selectSql = f"SELECT fldData from xx_{config.tmp}"
            crsr.execute(
                selectSql
            )  # closing the connection should _not_ have forced rollback
            rs = crsr.fetchall()
            self.assertEqual(len(rs), 10, "all records should still be present")
        self.helpRollbackTblTemp()

    def testExtendedTypeHandling(self):
        class XtendString(str):
            pass

        class XtendInt(int):
            pass

        class XtendFloat(float):
            pass

        xs = XtendString(randomstring(30))
        xi = XtendInt(random.randint(-100, 500))
        xf = XtendFloat(random.random())
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        crsr = conn.cursor()
        tabdef = f"""
            CREATE TABLE xx_{config.tmp} (
                s VARCHAR(40) NOT NULL,
                i INTEGER NOT NULL,
                f REAL NOT NULL)"""
        crsr.execute(tabdef)
        crsr.execute(
            f"INSERT INTO xx_{config.tmp} (s, i, f) VALUES (?, ?, ?)", (xs, xi, xf)
        )
        crsr.close()
        conn = self.getConnection()
        with self.getCursor() as crsr:
            selectSql = f"SELECT s, i, f from xx_{config.tmp}"
            crsr.execute(
                selectSql
            )  # closing the connection should _not_ have forced rollback
            row = crsr.fetchone()
            assert isinstance(row, api.SQLrow)  # noqa: S101 # For type-checking purposes
            self.assertEqual(row.s, xs)
            self.assertEqual(row.i, xi)
            self.assertAlmostEqual(row.f, xf)  # pyright: ignore[reportCallIssue, reportArgumentType] # Let it fail if None
        self.helpRollbackTblTemp()

    def helpDatetimeColumnType(self):
        return "timestamp" if self.getEngine() == "PostgreSQL" else "datetime"

    def testEmptyStringParameter(self):
        # An empty string parameter was stored as a single space
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        with conn.cursor() as crsr:
            crsr.execute(
                f"CREATE TABLE xx_{config.tmp} (fldId INTEGER, fldData VARCHAR(10))"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp} (fldId, fldData) VALUES (?, ?)", (1, "")
            )
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
            self.assertEqual(crsr.fetchone()[0], "")
        self.helpRollbackTblTemp()

    def testTimeOfDayParameter(self):
        # A datetime.time parameter raised "ValueError: Unknown timespec value"
        column, as_text = {
            "MSSQL": ("time(0)", "CONVERT(varchar(8), fldData, 108)"),
            "ACCESS": ("datetime", "Format(fldData, 'hh:nn:ss')"),
            "MySQL": ("time", "TIME_FORMAT(fldData, '%H:%i:%s')"),
            "PostgreSQL": ("time", "to_char(fldData, 'HH24:MI:SS')"),
        }[self.getEngine()]
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        with conn.cursor() as crsr:
            crsr.execute(
                f"CREATE TABLE xx_{config.tmp} (fldId INTEGER, fldData {column})"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp} (fldId, fldData) VALUES (?, ?)",
                (1, datetime.time(12, 34, 56)),
            )
            crsr.execute(f"SELECT {as_text} FROM xx_{config.tmp}")
            self.assertEqual(crsr.fetchone()[0], "12:34:56")
        self.helpRollbackTblTemp()

    def testAwareDatetimeParameter(self):
        # A timezone-aware datetime parameter was rejected: "Application uses a value
        # of the wrong type". Into a column without an offset, the clock time is kept.
        if self.getEngine() == "MSSQL":
            self.skipTest(
                "SQL Server gets the offset, for datetimeoffset columns; "
                "a datetime column rejects it. See testDatetimeoffsetParameter."
            )
        tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        with conn.cursor() as crsr:
            crsr.execute(
                f"CREATE TABLE xx_{config.tmp} (fldId INTEGER, fldData {self.helpDatetimeColumnType()})"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp} (fldId, fldData) VALUES (?, ?)",
                (1, datetime.datetime(2014, 7, 10, 12, 34, 56, tzinfo=tz)),
            )
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
            self.assertEqual(
                crsr.fetchone()[0], datetime.datetime(2014, 7, 10, 12, 34, 56)
            )
        self.helpRollbackTblTemp()

    def testDateBefore1900(self):
        # Dates before 1899-12-30 had their time of day subtracted
        value = datetime.datetime(1810, 12, 25, 13, 15, 22)
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        with conn.cursor() as crsr:
            crsr.execute(
                f"CREATE TABLE xx_{config.tmp} (fldId INTEGER, fldData {self.helpDatetimeColumnType()})"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp} (fldId, fldData) VALUES (?, ?)",
                (1, value),
            )
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
            self.assertEqual(crsr.fetchone()[0], value)
        self.helpRollbackTblTemp()

    def testDatetimeParameterWithMilliseconds(self):
        # A datetime parameter with a sub-second part raised an error
        value = datetime.datetime(2014, 7, 10, 12, 34, 56, 789000)
        self.helpForceDropOnTblTemp()
        conn = self.getConnection()
        with conn.cursor() as crsr:
            crsr.execute(
                f"CREATE TABLE xx_{config.tmp} (fldId INTEGER, fldData {self.helpDatetimeColumnType()})"
            )
            crsr.execute(
                f"INSERT INTO xx_{config.tmp} (fldId, fldData) VALUES (?, ?)",
                (1, value),
            )
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
            got = crsr.fetchone()[0]
            # column precision differs by engine, from whole seconds up
            self.assertLess(abs(got - value), datetime.timedelta(seconds=1))
        self.helpRollbackTblTemp()

    def testAutocommitOffStartsTransaction(self):
        # Setting autocommit = False did not begin a transaction
        try:
            conn = self.getAnotherConnection({"autocommit": True})
        except NotImplementedError:
            return  # should be "SKIP" for ACCESS
        conn.autocommit = False
        with conn.cursor() as crsr:
            self.helpCreateAndPopulateTableTemp(crsr)
            conn.commit()  # raised "No transaction is active"
            crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES (100)")
            conn.rollback()
            crsr.execute(f"SELECT fldData FROM xx_{config.tmp}")
            self.assertEqual(
                len(crsr.fetchall()), 9, "the INSERT should be rolled back"
            )
        conn.close()
        self.helpRollbackTblTemp()


class TestADOwithSQLServer(CommonDBTests):
    def setUp(self):
        self.conn = config.dbSqlServerconnect(
            *config.connStrSQLServer[0], **config.connStrSQLServer[1]
        )
        self.conn.timeout = 30  # turn timeout back up
        self.engine = "MSSQL"
        self.db = config.dbSqlServerconnect

    def tearDown(self):
        try:
            self.conn.rollback()
        except:
            pass
        try:
            self.conn.close()
        except:
            pass
        # Pretend conn can't be None during tests, but still cleanup
        self.conn = None  # pyright: ignore[reportAttributeAccessIssue]

    def getConnection(self):
        return self.conn

    def getAnotherConnection(self, addkeys=None):
        keys = config.connStrSQLServer[1].copy()
        if addkeys:
            keys.update(addkeys)
        return config.dbSqlServerconnect(*config.connStrSQLServer[0], **keys)

    def testCallprocMissingProcedure(self):
        # "You must supply -1 parameters" instead of the server's error
        crsr = self.conn.cursor()
        with self.assertRaises(api.DatabaseError) as cm:
            crsr.callproc("dbo.sp_NoSuchProcedureForTesting", [1])
        self.assertIn("sp_NoSuchProcedureForTesting", str(cm.exception))
        self.assertNotIn("You must supply", str(cm.exception))

    def testDatetimeoffsetParameter(self):
        # A timezone-aware datetime keeps its offset in a datetimeoffset column
        tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        value = datetime.datetime(2014, 7, 10, 12, 34, 56, 789012, tzinfo=tz)
        crsr = self.conn.cursor()
        crsr.execute("CREATE TABLE #dto (d datetimeoffset(6))")
        crsr.execute("INSERT INTO #dto VALUES (?)", [value])
        crsr.execute(
            "SELECT CONVERT(varchar(26), CONVERT(datetime2(6), d), 121),"
            " DATEPART(TZOFFSET, d) FROM #dto"
        )
        row = crsr.fetchone()
        self.assertEqual((row[0], row[1]), ("2014-07-10 12:34:56.789012", 330))

    def testDatetime2Milliseconds(self):
        # Milliseconds are kept exactly in a datetime2(3) column
        value = datetime.datetime(2014, 7, 10, 12, 34, 56, 789000)
        crsr = self.conn.cursor()
        crsr.execute("CREATE TABLE #dt2ms (d datetime2(3))")
        crsr.execute("INSERT INTO #dt2ms VALUES (?)", [value])
        crsr.execute("SELECT CONVERT(varchar(30), d, 121) FROM #dt2ms")
        self.assertEqual(crsr.fetchone()[0], "2014-07-10 12:34:56.789")

    def testVariableReturningStoredProcedure(self):
        crsr = self.conn.cursor()
        spdef = f"""
            CREATE PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}
                @theInput varchar(50),
                @theOtherInput varchar(50),
                @theOutput varchar(100) OUTPUT
            AS
                SET @theOutput=@theInput+@theOtherInput
                    """
        try:
            crsr.execute(f"DROP PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}")
            self.conn.commit()
        except:  # Make sure it is empty
            pass
        crsr.execute(spdef)

        retvalues = crsr.callproc(
            f"sp_DeleteMeOnlyForTesting_{config.tmp}",
            ("Dodsworth", "Anne", "              "),
        )
        self.assertEqual(retvalues[0], "Dodsworth")
        self.assertEqual(retvalues[1], "Anne")
        self.assertEqual(retvalues[2], "DodsworthAnne")
        self.conn.rollback()

    def testMultipleSetReturn(self):
        crsr = self.getCursor()
        self.helpCreateAndPopulateTableTemp(crsr)

        spdef = f"""
            CREATE PROCEDURE sp_DeleteMe_OnlyForTesting_{config.tmp}
            AS
                SELECT fldData FROM xx_{config.tmp} ORDER BY fldData ASC
                SELECT fldData From xx_{config.tmp} where fldData = -9999
                SELECT fldData FROM xx_{config.tmp} ORDER BY fldData DESC
                    """
        try:
            crsr.execute(f"DROP PROCEDURE sp_DeleteMe_OnlyForTesting_{config.tmp}")
            self.conn.commit()
        except:  # Make sure it is empty
            pass
        crsr.execute(spdef)

        retvalues = crsr.callproc(f"sp_DeleteMe_OnlyForTesting_{config.tmp}")
        row = crsr.fetchone()
        self.assertEqual(row[0], 0)
        self.assertTrue(crsr.nextset(), "Operation should succeed")
        self.assertFalse(crsr.fetchall(), "Should be an empty second set")
        self.assertTrue(crsr.nextset(), "third set should be present")
        rowdesc = crsr.fetchall()
        self.assertEqual(rowdesc[0][0], 8)
        self.assertIsNone(crsr.nextset(), "No more return sets, should return None")

        self.helpRollbackTblTemp()

    def testDatetimeProcedureParameter(self):
        crsr = self.conn.cursor()
        spdef = f"""
            CREATE PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}
                @theInput DATETIME,
                @theOtherInput varchar(50),
                @theOutput varchar(100) OUTPUT
            AS
                SET @theOutput = CONVERT(CHARACTER(20), @theInput, 0) + @theOtherInput
                    """
        try:
            crsr.execute(f"DROP PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}")
            self.conn.commit()
        except:  # Make sure it is empty
            pass
        crsr.execute(spdef)

        result = crsr.callproc(
            f"sp_DeleteMeOnlyForTesting_{config.tmp}",
            [adodbapi.Timestamp(2014, 12, 25, 0, 1, 0), "Beep", " " * 30],
        )

        self.assertEqual(result[2], "Dec 25 2014 12:01AM Beep")
        self.conn.rollback()

    def testIncorrectStoredProcedureParameter(self):
        crsr = self.conn.cursor()
        spdef = f"""
            CREATE PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}
                @theInput DATETIME,
                @theOtherInput varchar(50),
                @theOutput varchar(100) OUTPUT
            AS
                SET @theOutput = CONVERT(CHARACTER(20), @theInput) + @theOtherInput
                    """
        try:
            crsr.execute(f"DROP PROCEDURE sp_DeleteMeOnlyForTesting_{config.tmp}")
            self.conn.commit()
        except:  # Make sure it is empty
            pass
        crsr.execute(spdef)

        # calling the sproc with a string for the first parameter where a DateTime is expected
        result = tryconnection.try_operation_with_expected_exception(
            (api.DataError, api.DatabaseError),
            crsr.callproc,
            [f"sp_DeleteMeOnlyForTesting_{config.tmp}"],
            {"parameters": ["this is wrong", "Anne", "not Alice"]},
        )
        if result[0]:  # the expected exception was raised
            self.assertTrue(
                "@theInput" in str(result[1]) or "DatabaseError" in str(result),
                "Identifies the wrong erroneous parameter",
            )
        else:
            self.fail(result[1])  # incorrect or no exception
        self.conn.rollback()


class TestADOwithAccessDB(CommonDBTests):
    def setUp(self):
        # Jet can't handle several connections creating tables in one database, so each thread uses a copy.
        # In the main thread this is the original.
        mdb = os.path.join(config.testfolder, f"xx_{config.tmp}.mdb")
        if not os.path.exists(mdb):
            shutil.copy(os.path.join(config.testfolder, config.mdb_name), mdb)
        self.kwargs = {**config.connStrAccess[1], "mdb": mdb}
        self.conn = config.dbAccessconnect(*config.connStrAccess[0], **self.kwargs)
        self.conn.timeout = 30  # turn timeout back up
        self.engine = "ACCESS"
        self.db = config.dbAccessconnect

    def tearDown(self):
        try:
            self.conn.rollback()
        except:
            pass
        try:
            self.conn.close()
        except:
            pass
        # Pretend conn can't be None during tests, but still cleanup
        self.conn = None  # pyright: ignore[reportAttributeAccessIssue]

    def getConnection(self):
        return self.conn

    def getAnotherConnection(self, addkeys=None):
        raise NotImplementedError("Jet cannot use a second connection to the database")

    def testOkConnect(self):
        c = self.db(*config.connStrAccess[0], **self.kwargs)
        self.assertIsNotNone(c)
        c.close()

    def testFailedConnectHidesPassword(self):
        """gh-1474: the error from a failed connect() doesn't show the password"""
        args = list(config.connStrAccess[0])
        args[0] += ";Jet OLEDB:Database Password=s3cret"
        kwargs = {**self.kwargs, "mdb": os.path.join(config.testfolder, "no_such.mdb")}
        with self.assertRaises(api.OperationalError) as cm:
            adodbapi.connect(*args, **kwargs)
        self.assertNotIn("s3cret", str(cm.exception))
        self.assertIn("Password=***", str(cm.exception))

    def helpRunDbPrintExample(self):
        """Run examples/db_print.py on the temp table, return its DispSize column."""
        example = str(
            Path(__file__).resolve().parent.parent / "examples" / "db_print.py"
        )
        argv = [
            example,
            f"filename={self.kwargs['mdb']}",
            f"table_name=xx_{config.tmp}",
        ]
        connections = []
        connect = adodbapi.connect

        def recordingConnect(*args, **kwargs):
            connections.append(connect(*args, **kwargs))
            return connections[-1]

        output = io.StringIO()
        try:
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(adodbapi, "connect", recordingConnect),
                contextlib.redirect_stdout(output),
            ):
                runpy.run_path(example)
        except Exception:
            # The example only closes its connection on its last line, and the traceback
            # keeps it alive, which would lock the table for helpDropTblTempOnNewConnection.
            for conn in connections:
                conn.close()
            raise
        for line in output.getvalue().splitlines():
            fields = line.split()
            if fields and fields[0].lower() == "flddata":
                return fields[2]
        self.fail(f"No fldData row in the description table:\n{output.getvalue()}")

    def helpDropTblTempOnNewConnection(self):
        conn = self.db(*config.connStrAccess[0], **self.kwargs)
        try:
            with conn.cursor() as crsr:
                crsr.execute(f"DROP TABLE xx_{config.tmp}")
            conn.commit()
        finally:
            conn.close()

    # A limitation of the test, not of adodbapi: threads would replace each other's patches.
    # Running the example in a subprocess would avoid that, but then no threads would share adodbapi.
    @unittest.skipIf(
        config.threads > 1,
        "Test patches process-wide state: sys.argv, sys.stdout and adodbapi.connect",
    )
    def testDbPrintExample(self):
        # The example opens its own connection to the database,
        # so ours commits and closes first, leaving nothing unflushed or locked.
        self.helpForceDropOnTblTemp()
        with self.conn.cursor() as crsr:
            crsr.execute(f"CREATE TABLE xx_{config.tmp} (fldData INTEGER)")
        self.conn.commit()
        self.conn.close()
        self.addCleanup(self.helpDropTblTempOnNewConnection)

        # display_size is None for an empty result set
        self.assertEqual(self.helpRunDbPrintExample(), "None")

        self.conn = self.db(*config.connStrAccess[0], **self.kwargs)
        with self.conn.cursor() as crsr:
            crsr.execute(f"INSERT INTO xx_{config.tmp} (fldData) VALUES (1)")
        self.conn.commit()
        self.conn.close()

        # and the column's actual size once there is a current record
        self.assertTrue(self.helpRunDbPrintExample().isdigit())


class TestADOwithMySql(CommonDBTests):
    def setUp(self):
        self.conn = config.dbMySqlconnect(
            *config.connStrMySql[0], **config.connStrMySql[1]
        )
        self.conn.timeout = 30  # turn timeout back up
        self.engine = "MySQL"
        self.db = config.dbMySqlconnect

    def tearDown(self):
        try:
            self.conn.rollback()
        except:
            pass
        try:
            self.conn.close()
        except:
            pass
        # Pretend conn can't be None during tests, but still cleanup
        self.conn = None  # pyright: ignore[reportAttributeAccessIssue]

    def getConnection(self):
        return self.conn

    def getAnotherConnection(self, addkeys=None):
        keys = config.connStrMySql[1].copy()
        if addkeys:
            keys.update(addkeys)
        return config.dbMySqlconnect(*config.connStrMySql[0], **keys)

    def testOkConnect(self):
        c = self.db(*config.connStrMySql[0], **config.connStrMySql[1])
        self.assertIsNotNone(c)

    # def testStoredProcedure(self):
    #     crsr = self.conn.cursor()
    #     try:
    #         crsr.execute("DROP PROCEDURE DeleteMeOnlyForTesting")
    #         self.conn.commit()
    #     except:  # Make sure it is empty
    #         pass
    #     spdef = """
    #             DELIMITER $$
    #             CREATE PROCEDURE DeleteMeOnlyForTesting (onein CHAR(10), twoin CHAR(10), OUT theout CHAR(20))
    #             DETERMINISTIC
    #              BEGIN
    #                 SET theout = onein //|| twoin;
    #                 /* (SELECT 'a small string' as result; */
    #                 END $$
    #             """
    #     crsr.execute(spdef)
    #     retvalues = crsr.callproc(
    #         "DeleteMeOnlyForTesting", ("Dodsworth", "Anne", "              ")
    #     )
    #     # print(f"return value (mysql)={crsr.returnValue!r}")
    #     self.assertEqual(retvalues[0], "Dodsworth")
    #     self.assertEqual(retvalues[1], "Anne")
    #     self.assertEqual(retvalues[2], "DodsworthAnne")
    #     try:
    #         crsr.execute("DROP PROCEDURE, DeleteMeOnlyForTesting")
    #         self.conn.commit()
    #     except:  # Make sure it is empty
    #         pass


class TestADOwithPostgres(CommonDBTests):
    def setUp(self):
        self.conn = config.dbPostgresConnect(
            *config.connStrPostgres[0], **config.connStrPostgres[1]
        )
        self.conn.timeout = 30  # turn timeout back up
        self.engine = "PostgreSQL"
        self.db = config.dbPostgresConnect

    def tearDown(self):
        try:
            self.conn.rollback()
        except:
            pass
        try:
            self.conn.close()
        except:
            pass
        # Pretend conn can't be None during tests, but still cleanup
        self.conn = None  # pyright: ignore[reportAttributeAccessIssue]

    def getConnection(self):
        return self.conn

    def getAnotherConnection(self, addkeys=None):
        keys = config.connStrPostgres[1].copy()
        if addkeys:
            keys.update(addkeys)
        return config.dbPostgresConnect(*config.connStrPostgres[0], **keys)

    def testOkConnect(self):
        c = self.db(*config.connStrPostgres[0], **config.connStrPostgres[1])
        self.assertIsNotNone(c)

    # def testStoredProcedure(self):
    #     crsr = self.conn.cursor()
    #     spdef = """
    #         CREATE OR REPLACE FUNCTION DeleteMeOnlyForTesting (text, text)
    #         RETURNS text AS $funk$
    #         BEGIN
    #           RETURN $1 || $2;
    #         END;
    #         $funk$
    #         LANGUAGE SQL;
    #         """

    #     crsr.execute(spdef)
    #     retvalues = crsr.callproc(
    #         "DeleteMeOnlyForTesting", ("Dodsworth", "Anne", "              ")
    #     )
    #     # print(f"return value (pg)={crsr.returnValue!r}")
    #     self.assertEqual(retvalues[0], "Dodsworth")
    #     self.assertEqual(retvalues[1], "Anne")
    #     self.assertEqual(retvalues[2], "DodsworthAnne")
    #     self.conn.rollback()
    #     try:
    #         crsr.execute("DROP PROCEDURE, DeleteMeOnlyForTesting")
    #         self.conn.commit()
    #     except:  # Make sure it is empty
    #         pass


_TimeConverterT = TypeVar("_TimeConverterT", bound=api.TimeConverter)


class TimeConverterInterfaceTest(unittest.TestCase, Generic[_TimeConverterT]):
    # Must be set by subclasses
    tc: _TimeConverterT

    def testIDate(self):
        self.assertTrue(self.tc.Date(1990, 2, 2))

    def testITime(self):
        self.assertTrue(self.tc.Time(13, 2, 2))

    def testITimestamp(self):
        self.assertTrue(self.tc.Timestamp(1990, 2, 2, 13, 2, 1))

    def testIDateObjectFromCOMDate(self):
        self.assertTrue(self.tc.DateObjectFromCOMDate(37435.7604282))

    def testICOMDate(self):
        self.assertTrue(hasattr(self.tc, "COMDate"))

    def testExactDate(self):
        d = self.tc.Date(1994, 11, 15)
        comDate = self.tc.COMDate(d)
        correct = 34653.0
        self.assertEqual(comDate, correct)

    def testExactTimestamp(self):
        d = self.tc.Timestamp(1994, 11, 15, 12, 0, 0)
        comDate = self.tc.COMDate(d)
        correct = 34653.5
        self.assertEqual(comDate, correct)

        d = self.tc.Timestamp(2003, 5, 6, 14, 15, 17)
        comDate = self.tc.COMDate(d)
        correct = 37747.593946759262
        self.assertEqual(comDate, correct)

    def testIsoFormat(self):
        d = self.tc.Timestamp(1994, 11, 15, 12, 3, 10)
        iso = self.tc.DateObjectToIsoFormatString(d)
        self.assertEqual(str(iso[:19]), "1994-11-15 12:03:10")

        dt = self.tc.Date(2003, 5, 2)
        iso = self.tc.DateObjectToIsoFormatString(dt)
        self.assertEqual(str(iso[:10]), "2003-05-02")


class TestPythonTimeConverter(TimeConverterInterfaceTest[api.pythonTimeConverter]):
    def setUp(self):
        self.tc = api.pythonTimeConverter()

    def testCOMDate(self):
        mk = time.mktime((2002, 6, 28, 18, 15, 1, 4, 31 + 28 + 31 + 30 + 31 + 28, -1))
        t = time.localtime(mk)
        # Fri, 28 Jun 2002 18:15:01 +0000
        cmd = self.tc.COMDate(t)
        self.assertAlmostEqual(
            cmd, 37435.7604282, delta=1.0 / 24, msg="more than an hour wrong"
        )

    def testDateObjectFromCOMDate(self):
        cmd = self.tc.DateObjectFromCOMDate(37435.7604282)
        t1 = time.gmtime(
            time.mktime((2002, 6, 28, 0, 14, 1, 4, 31 + 28 + 31 + 30 + 31 + 28, -1))
        )
        # there are errors in the implementation of gmtime which we ignore
        t2 = time.gmtime(
            time.mktime((2002, 6, 29, 12, 14, 2, 4, 31 + 28 + 31 + 30 + 31 + 28, -1))
        )
        self.assertGreater(cmd, t1)
        self.assertLess(cmd, t2)

    def testDate(self):
        t1 = time.mktime((2002, 6, 28, 18, 15, 1, 4, 31 + 28 + 31 + 30 + 31 + 30, 0))
        t2 = time.mktime((2002, 6, 30, 18, 15, 1, 4, 31 + 28 + 31 + 30 + 31 + 28, 0))
        obj = self.tc.Date(2002, 6, 29)
        self.assertGreater(time.mktime(obj), t1)
        self.assertLess(time.mktime(obj), t2)

    def testTime(self):
        self.assertEqual(
            self.tc.Time(18, 15, 2), time.gmtime(18 * 60 * 60 + 15 * 60 + 2)
        )

    def testTimestamp(self):
        t1 = time.localtime(
            time.mktime((2002, 6, 28, 18, 14, 1, 4, 31 + 28 + 31 + 30 + 31 + 28, -1))
        )
        t2 = time.localtime(
            time.mktime((2002, 6, 28, 18, 16, 1, 4, 31 + 28 + 31 + 30 + 31 + 28, -1))
        )
        obj = self.tc.Timestamp(2002, 6, 28, 18, 15, 2)
        self.assertGreater(obj, t1)
        self.assertLess(obj, t2)


class TestRedactConnectionString(unittest.TestCase):
    """Passwords stay out of messages: gh-1474"""

    def testPasswordForms(self):
        cases = {
            "Provider=p;User ID=sa;Password=s3cret;Initial Catalog=db": "Provider=p;User ID=sa;Password=***;Initial Catalog=db",
            "Provider=p;PWD=s3cret": "Provider=p;PWD=***",
            "Provider=p;password = s3cret;Data Source=d": "Provider=p;password = ***;Data Source=d",
            'Provider=p;Password="s3;cr""et";Data Source=d': "Provider=p;Password=***;Data Source=d",
            "Provider=p;Password='s3;cr''et';Data Source=d": "Provider=p;Password=***;Data Source=d",
            "Driver={SQL Server};UID=u;PWD={s3;cr}}et};Database=d": "Driver={SQL Server};UID=u;PWD=***;Database=d",
            "Provider=p;Jet OLEDB:Database Password=s3cret": "Provider=p;Jet OLEDB:Database Password=***",
            'Provider=MSDASQL;Extended Properties="DSN=x;PWD=s3cret";Mode=Read': 'Provider=MSDASQL;Extended Properties="DSN=x;PWD=***";Mode=Read',
        }
        for connection_string, expected in cases.items():
            with self.subTest(connection_string=connection_string):
                self.assertEqual(
                    api.redact_connection_string(connection_string), expected
                )

    def testNoPasswordUnchanged(self):
        for connection_string in (
            "",
            "Provider=p;Data Source=d;Persist Security Info=False",
            "Driver={MySQL ODBC 8.0 Driver};Server=s;UID=u",
        ):
            self.assertEqual(
                api.redact_connection_string(connection_string), connection_string
            )

    def testFailedOpenMessage(self):
        class FailingConnector:
            def Open(self):
                raise api.DatabaseError("Open failed")

        conn = adodbapi.adodbapi.Connection()
        with self.assertRaises(api.DatabaseError) as cm:
            conn.connect(
                {"connection_string": "Provider=p;Password=s3cret"},
                connection_maker=FailingConnector,  # pyright: ignore[reportArgumentType]
            )
        self.assertNotIn("s3cret", str(cm.exception))
        self.assertIn("Password=***", str(cm.exception))
        # The connection itself keeps the real string
        self.assertEqual(conn.connection_string, "Provider=p;Password=s3cret")


class TestPythonDateTimeConverter(
    TimeConverterInterfaceTest[api.pythonDateTimeConverter]
):
    def setUp(self):
        self.tc = api.pythonDateTimeConverter()

    def testTimeOfDayIsoFormat(self):
        iso = self.tc.DateObjectToIsoFormatString
        self.assertEqual(iso(datetime.time(12, 34, 56)), "12:34:56")
        self.assertEqual(iso(datetime.time(12, 34, 56, 789012)), "12:34:56.789")
        tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        self.assertEqual(iso(datetime.time(12, 34, 56, tzinfo=tz)), "12:34:56+05:30")

    def testTimeOfDayCOMDate(self):
        self.assertEqual(self.tc.COMDate(datetime.time(12, 0)), 0.5)
        self.assertAlmostEqual(
            self.tc.COMDate(datetime.time(6, 0, 0, 500000)), 0.25 + 0.5 / 86400
        )

    def testCOMDate(self):
        t = datetime.datetime(2002, 6, 28, 18, 15, 1)
        # Fri, 28 Jun 2002 18:15:01 +0000
        cmd = self.tc.COMDate(t)
        self.assertAlmostEqual(
            cmd, 37435.7604282, delta=1.0 / 24, msg="more than an hour wrong"
        )

    def testDateObjectFromCOMDate(self):
        cmd = self.tc.DateObjectFromCOMDate(37435.7604282)
        t1 = datetime.datetime(2002, 6, 28, 18, 14, 1)
        t2 = datetime.datetime(2002, 6, 28, 18, 16, 1)
        self.assertGreater(cmd, t1)
        self.assertLess(cmd, t2)

        tx = datetime.datetime(
            2002, 6, 28, 18, 14, 1, 900000
        )  # testing that microseconds don't become milliseconds
        c1 = self.tc.DateObjectFromCOMDate(self.tc.COMDate(tx))
        self.assertGreater(c1, t1)
        self.assertLess(c1, t2)

    def testDate(self):
        t1 = datetime.date(2002, 6, 28)
        t2 = datetime.date(2002, 6, 30)
        obj = self.tc.Date(2002, 6, 29)
        self.assertGreater(obj, t1)
        self.assertLess(obj, t2)

    def testTime(self):
        self.assertEqual(self.tc.Time(18, 15, 2).isoformat()[:8], "18:15:02")

    def testTimestamp(self):
        t1 = datetime.datetime(2002, 6, 28, 18, 14, 1)
        t2 = datetime.datetime(2002, 6, 28, 18, 16, 1)
        obj = self.tc.Timestamp(2002, 6, 28, 18, 15, 2)
        self.assertGreater(obj, t1)
        self.assertLess(obj, t2)

    def testCOMDateBefore1900(self):
        # Before 1899-12-30 the time of day still counts forward
        self.assertAlmostEqual(
            self.tc.COMDate(datetime.datetime(1899, 12, 29, 6, 0)), -1.25
        )
        self.assertEqual(
            self.tc.DateObjectFromCOMDate(-1.25), datetime.datetime(1899, 12, 29, 6, 0)
        )
        value = datetime.datetime(1810, 12, 25, 13, 15, 22)
        back = self.tc.DateObjectFromCOMDate(self.tc.COMDate(value))
        self.assertLess(abs(back - value), datetime.timedelta(milliseconds=2))

    def testIsoFormatStringMilliseconds(self):
        # Providers reject six decimal places
        f = self.tc.DateObjectToIsoFormatString
        self.assertEqual(
            f(datetime.datetime(2014, 7, 10, 12, 34, 56, 789123)),
            "2014-07-10 12:34:56.789",
        )
        self.assertEqual(
            f(datetime.datetime(2014, 7, 10, 12, 34, 56)), "2014-07-10 12:34:56"
        )


suites = [unittest.defaultTestLoader.loadTestsFromTestCase(TestPythonDateTimeConverter)]
suites.append(
    unittest.defaultTestLoader.loadTestsFromTestCase(TestRedactConnectionString)
)
if config.doTimeTest:
    suites.append(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestPythonTimeConverter)
    )
if config.doAccessTest:
    suites.append(unittest.defaultTestLoader.loadTestsFromTestCase(TestADOwithAccessDB))
if config.doSqlServerTest:
    suites.append(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestADOwithSQLServer)
    )
if config.doMySqlTest:
    suites.append(unittest.defaultTestLoader.loadTestsFromTestCase(TestADOwithMySql))
if config.doPostgresTest:
    suites.append(unittest.defaultTestLoader.loadTestsFromTestCase(TestADOwithPostgres))


class cleanup_manager:
    def __enter__(self):
        pass

    def __exit__(self, exc_type, exc_val, exc_tb):
        setuptestframework.cleanup(config.testfolder, config.mdb_name)


suite = unittest.TestSuite(suites)


def run_suite() -> bool:
    """Run every test, in each of `config.threads` threads at once. Return whether they all passed."""
    if config.threads == 1:
        # Copied to work around a side effect of unittest.TextTestRunner
        return unittest.TextTestRunner().run(copy.deepcopy(suite)).wasSuccessful()

    # Start together, and make sure that each suite gets its own thread
    barrier = threading.Barrier(config.threads)

    def run_in_thread(thread_suite: unittest.TestSuite):
        barrier.wait()
        # Not written directly to stderr, where the threads' results would be mixed
        output = io.StringIO()
        result = unittest.TextTestRunner(output).run(thread_suite)
        return result.wasSuccessful(), output.getvalue()

    with ThreadPoolExecutor(config.threads) as executor:
        thread_suites = [copy.deepcopy(suite) for _ in range(config.threads)]
        results = list(executor.map(run_in_thread, thread_suites))
    for i, (_, output) in enumerate(results, 1):
        print(f"Thread {i} of {config.threads}:\n{output}", file=sys.stderr)
    return all(successful for successful, _ in results)


if __name__ == "__main__":
    with cleanup_manager():
        print(str(__doc__).split("\n")[0], "version", adodbapi.__version__)
        print("Default Date Converter is", adodbapi.dateconverter)
        results = [run_suite()]

        if config.doTimeTest:
            adodbapi.adodbapi.dateconverter = api.pythonTimeConverter()
            print("Changed dateconverter to ")
            print(adodbapi.adodbapi.dateconverter)
            results.append(run_suite())
    if not all(results):
        sys.exit(1)
