"""One-off diagnostic: why does inserting 1 into a MariaDB BIT column fail?

For each ODBC driver named on the command line, tries several ways of putting
the value 1 into a BIT column and prints which ones work.
"""

import os
import sys
import traceback

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import adodbapi  # from this checkout
import win32com.client

DB = "adodbapitest"
USER = os.environ.get("MYSQL_USER", "runneradmin")


def connstr(driver):
    return (
        f"Provider=MSDASQL;Driver={{{driver}}};Server=localhost;Port=3306;"
        f"Database={DB};user={USER};password=;Option=3;"
    )


def attempt(label, fn):
    try:
        result = fn()
        print(
            f"  PASS  {label}"
            + (f"  -> read back {result!r}" if result is not None else "")
        )
    except Exception as e:
        msg = str(e).replace("\n", " ")
        print(f"  FAIL  {label}\n        {msg[:300]}")


def run(driver):
    print(
        f"\n=== Driver: {driver}   (Python {'64' if sys.maxsize > 2**32 else '32'}-bit)"
    )
    conn = adodbapi.connect(connstr(driver))
    print(f"  server: {conn.dbms_name} {conn.dbms_version}")
    crsr = conn.cursor()

    def fresh(coltype="bit"):
        crsr.execute("DROP TABLE IF EXISTS xx_bitdiag")
        crsr.execute(f"CREATE TABLE xx_bitdiag (fldId integer, fldData {coltype})")

    def readback():
        crsr.execute("SELECT fldData FROM xx_bitdiag")
        return crsr.fetchone()[0]

    def via_adodbapi(sql, params, coltype="bit"):
        def f():
            fresh(coltype)
            crsr.execute(sql, params)
            return readback()

        return f

    ins = "INSERT INTO xx_bitdiag (fldId, fldData) VALUES (?, ?)"
    # 1. What adodbapitest does: Python int -> adBigInt parameter.
    attempt(
        "adodbapi param int 1 (adBigInt), as in the test", via_adodbapi(ins, (1, 1))
    )
    # 2. Diagnostic 1: same insert with the value as a SQL literal.
    attempt(
        "adodbapi literal 1, no parameter",
        via_adodbapi("INSERT INTO xx_bitdiag (fldId, fldData) VALUES (?, 1)", (1,)),
    )
    # 3. Other Python types adodbapi maps differently.
    attempt("adodbapi param True (adBoolean)", via_adodbapi(ins, (1, True)))
    attempt("adodbapi param b'\\x01' (adBinary)", via_adodbapi(ins, (1, b"\x01")))
    # 4. Same int parameter into a wider column, to see what value arrives.
    attempt("adodbapi param int 1 into BIT(64)", via_adodbapi(ins, (1, 1), "bit(64)"))
    attempt("adodbapi param int 1 into BIGINT", via_adodbapi(ins, (1, 1), "bigint"))
    conn.close()

    # 5. Raw ADO without adodbapi: does the ADO parameter type matter?
    ado = win32com.client.Dispatch("ADODB.Connection")
    ado.Open(connstr(driver))
    for name, adtype in (
        ("adBigInt", 20),
        ("adInteger", 3),
        ("adSmallInt", 2),
        ("adTinyInt", 16),
        ("adBoolean", 11),
    ):

        def raw(adtype=adtype):
            ado.Execute("DROP TABLE IF EXISTS xx_bitdiag")
            ado.Execute("CREATE TABLE xx_bitdiag (fldId integer, fldData bit)")
            cmd = win32com.client.Dispatch("ADODB.Command")
            cmd.ActiveConnection = ado
            cmd.CommandText = "INSERT INTO xx_bitdiag (fldId, fldData) VALUES (1, ?)"
            cmd.Parameters.Append(cmd.CreateParameter("p", adtype, 1, 0, 1))
            cmd.Execute()
            rs, _ = ado.Execute("SELECT CAST(fldData AS UNSIGNED) FROM xx_bitdiag")
            return rs.Fields(0).Value

        attempt(f"raw ADO param 1 as {name}", raw)
    ado.Execute("DROP TABLE IF EXISTS xx_bitdiag")
    ado.Close()


if __name__ == "__main__":
    failed = False
    for drv in sys.argv[1:]:
        try:
            run(drv)
        except Exception:
            failed = True
            print(f"\n=== Driver: {drv}: could not run")
            traceback.print_exc()
    sys.exit(1 if failed or len(sys.argv) < 2 else 0)
