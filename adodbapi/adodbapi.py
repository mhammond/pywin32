"""adodbapi - A python DB API 2.0 (PEP 249) interface to Microsoft ADO

Copyright (C) 2002 Henrik Ekelund, versions 2.1 and later by Vernon Cole
* https://sourceforge.net/projects/pywin32
* https://github.com/mhammond/pywin32
* https://sourceforge.net/projects/adodbapi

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

    django adaptations and refactoring by Adam Vandenberg

DB-API 2.0 specification: https://peps.python.org/pep-0249/

This module source should run correctly in CPython 3.9 or later.
"""

from __future__ import annotations

import copy
import datetime
import decimal
import os
import weakref
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal, Union

from . import ado_consts as adc, apibase as api, process_connect_string

if TYPE_CHECKING:
    from typing_extensions import Self, TypeAlias
    from win32com.client import DispatchBaseClass
    from win32com.client.dynamic import CDispatch

try:
    import pythoncom
    import pywintypes
    from win32com.client import Dispatch
except ImportError:
    import warnings

    warnings.warn("pywin32 package required for adodbapi.", ImportWarning, stacklevel=2)

ColumnDescription: TypeAlias = tuple[str, int, Union[int, None], int, int, int, bool]
"""
A DB-API 2 `cursor.description` item: `(name, type_code, display_size, internal_size, precision, scale, null_ok)`.

`type_code` is an ADO `DataTypeEnum` value (see `ado_consts`).
`display_size` is `None` when there is no current row.
"""

__version__ = "2.7.0"
version = "adodbapi v" + __version__

try:
    verbose = int(os.environ["ADODBAPI_VERBOSE"])
except:
    verbose = False
if verbose:
    print(version)


# -----------------  The .connect method -----------------
def make_COM_connecter() -> CDispatch | DispatchBaseClass:
    try:
        pythoncom.CoInitialize()  # v2.1 Paj
        # connect _after_ CoInitialize v2.1.1 adamvan
        c: CDispatch | DispatchBaseClass = Dispatch("ADODB.Connection")
    except:
        raise api.InterfaceError(
            "Windows COM Error: Dispatch('ADODB.Connection') failed."
        )
    return c


def connect(*args: object, **kwargs: object) -> Connection:
    """Connect to a database.

    call using:
    :connection_string -- An ADODB formatted connection string, see:
         * https://www.connectionstrings.com
         * https://www.codeguru.com/dotnet/whats-in-an-ado-connection-string/
         * https://learn.microsoft.com/en-us/dotnet/framework/data/adonet/connection-strings
    :timeout -- A command timeout value, in seconds (default 30 seconds)
    """
    co = Connection()  # make an empty connection object

    kwargs = process_connect_string.process(args, kwargs, True)

    try:  # connect to the database, using the connection information in kwargs
        co.connect(kwargs)
        return co
    except Exception as e:
        # Without the password: the message ends up in tracebacks and logs
        connection_string = api.redact_connection_string(co.connection_string)
        message = f'Error opening connection to "{connection_string}"'
        raise api.OperationalError(e, message)


# so you could use something like:
#   myConnection.paramstyle = 'named'
# The programmer may also change the default.
#   For example, if I were using django, I would say:
#     import adodbapi as Database
#     Database.adodbapi.paramstyle = 'format'

# ------- other module level defaults --------
defaultIsolationLevel = adc.adXactReadCommitted
#  Set defaultIsolationLevel on module level before creating the connection.
#   For example:
#   import adodbapi, ado_consts
#   adodbapi.adodbapi.defaultIsolationLevel=ado_consts.adXactBrowse"
#
#  Set defaultCursorLocation on module level before creating the connection.
# It may be one of the "adUse..." consts.
defaultCursorLocation = adc.adUseClient  # changed from adUseServer as of v 2.3.0

dateconverter: api.TimeConverter = api.pythonDateTimeConverter()  # default


def format_parameters(ADOparameters, show_value=False) -> str:
    """Format a collection of ADO Command Parameters.

    Used by error reporting in _execute_command.
    """
    try:
        if show_value:
            desc = [
                'Name: {}, Dir.: {}, Type: {}, Size: {}, Value: "{}", Precision: {}, NumericScale: {}'.format(
                    p.Name,
                    adc.directions[p.Direction],
                    adc.adTypeNames.get(p.Type, str(p.Type) + " (unknown type)"),
                    p.Size,
                    p.Value,
                    p.Precision,
                    p.NumericScale,
                )
                for p in ADOparameters
            ]
        else:
            desc = [
                "Name: {}, Dir.: {}, Type: {}, Size: {}, Precision: {}, NumericScale: {}".format(
                    p.Name,
                    adc.directions[p.Direction],
                    adc.adTypeNames.get(p.Type, str(p.Type) + " (unknown type)"),
                    p.Size,
                    p.Precision,
                    p.NumericScale,
                )
                for p in ADOparameters
            ]
        return "[" + "\n".join(desc) + "]"
    except:
        return "[]"


def _configure_parameter(
    p,
    value,
    adotype,
    settings_known,
    com_fractional_dates=False,
    offset_as_text=False,
    dates_as_text=False,
):
    """Configure the given ADO Parameter 'p' with the Python 'value'.

    com_fractional_dates: send datetimes that have a sub-second part as COM dates.
    Jet/ACE (Access) needs this; it keeps the milliseconds of a COM date but rejects
    text with a fractional part. Other providers round COM dates to whole seconds,
    so they get the text instead.
    offset_as_text: send a timezone-aware datetime as ISO 8601 text with its UTC offset,
    for SQL Server's datetimeoffset. ADO has no parameter type that keeps the offset;
    without this the offset is dropped and the clock time is sent.
    dates_as_text: send every date and datetime as text. ADO's ODBC bridge (MSDASQL)
    drops the time of day from an adDate parameter.
    """
    if adotype in api.adoBinaryTypes:
        p.Size = len(value)
        p.AppendChunk(value)

    elif isinstance(value, str):  # v2.1 Jevon
        length = len(value)
        if adotype in api.adoStringTypes:  # v2.2.1 Cole
            if settings_known:
                length = min(length, p.Size)  # v2.1 Cole limit data to defined size
            p.Value = value[:length]  # v2.1 Jevon & v2.1 Cole
        else:
            p.Value = value  # don't limit if db column is numeric
        if length > 0:  # v2.1 Cole something does not like p.Size as Zero
            p.Size = length  # v2.1 Jevon
        elif p.Type == adc.adBSTR:
            # ADO sends an empty adBSTR as a single space.
            # An adVarWChar of size 1 holding "" is sent as an empty string.
            p.Type = adc.adVarWChar
            p.Size = 1

    elif isinstance(value, decimal.Decimal):
        p.Value = value
        exponent = value.as_tuple().exponent
        digit_count = len(value.as_tuple().digits)
        p.Precision = digit_count
        assert isinstance(exponent, int)
        if exponent == 0:
            p.NumericScale = 0
        elif exponent < 0:
            p.NumericScale = -exponent
            if p.Precision < p.NumericScale:
                p.Precision = p.NumericScale
        else:  # exponent > 0:
            p.NumericScale = 0
            p.Precision = digit_count + exponent

    elif type(value) in dateconverter.types:
        if isinstance(value, datetime.datetime) and value.utcoffset() is not None:
            if offset_as_text:
                s = value.isoformat()
                p.Type = adc.adVarWChar
                p.Value = s
                p.Size = len(s)
                return
            # ADO cannot parse an offset in text for an adDate parameter
            value = value.replace(tzinfo=None)
        if settings_known and adotype in api.adoDateTimeTypes:
            p.Value = dateconverter.COMDate(value)
        else:  # probably a string
            # provide the date as a string in the format 'YYYY-MM-dd'
            s = dateconverter.DateObjectToIsoFormatString(value)
            if isinstance(value, datetime.time):
                # A time of day alone. Jet/ACE takes it as a COM date (a fraction of
                # a day); other providers get the text and let the server convert it.
                if com_fractional_dates and adotype in api.adoDateTimeTypes:
                    p.Value = dateconverter.COMDate(value)
                    return
                p.Type = adc.adVarWChar
            elif "." in s[19:]:  # has milliseconds
                if com_fractional_dates and adotype in api.adoDateTimeTypes:
                    p.Value = dateconverter.COMDate(value)
                    return
                # ADO cannot parse fractional seconds into an adDate parameter, so send
                # the text and let the server convert it.
                p.Type = adc.adVarWChar
            elif dates_as_text or (s[:10] < "1899-12-30" and not com_fractional_dates):
                # Text in an adDate parameter becomes a negative COM date for dates before
                # 1899-12-30, and the ODBC bridge (MSDASQL) then drops the time of day.
                # Send the text itself. Jet/ACE handles these dates.
                p.Type = adc.adVarWChar
            p.Value = s
            p.Size = len(s)

    elif adotype == adc.adEmpty:  # ADO will not let you specify a null column
        p.Type = (
            adc.adInteger
        )  # so we will fake it to be an integer (just to have something)
        p.Value = None  # and pass in a Null *value*

        # For any other type, set the value and let pythoncom do the right thing.
    else:
        p.Value = value


# # # # # ----- the Class that defines a connection ----- # # # # #
class Connection:
    # include connection attributes as class attributes required by api definition.
    Warning = api.Warning
    Error = api.Error
    InterfaceError = api.InterfaceError
    DataError = api.DataError
    DatabaseError = api.DatabaseError
    OperationalError = api.OperationalError
    IntegrityError = api.IntegrityError
    InternalError = api.InternalError
    NotSupportedError = api.NotSupportedError
    ProgrammingError = api.ProgrammingError
    FetchFailedError = api.FetchFailedError  # (special for django)
    # ...class attributes... (can be overridden by instance attributes)
    verbose = api.verbose

    @property
    def dbapi(self):  # noqa: ANN201 # Left unannotated so type checkers infer the precise module
        """Return a reference to the DBAPI module for this Connection. A proposed db-api version 3 extension."""
        return api

    def __init__(self) -> None:  # now define the instance attributes
        # Let it error if a connection is used before calling connect or after calling close
        self.connector: CDispatch | DispatchBaseClass = None  # type: ignore[assignment]
        self.paramstyle = api.paramstyle
        self.supportsTransactions = False
        self.connection_string = ""
        self.cursors = weakref.WeakValueDictionary[int, Cursor]()
        self.dbms_name = ""
        self.dbms_version = ""
        self.errorhandler: (
            Callable[[Connection, Cursor | None, type[api.Error], object], object]
            | None
        ) = None  # Use the standard error handler for this instance
        self.transaction_level = 0  # 0 == Not in a transaction, at the top level
        self._autocommit = False
        self.messages: list[tuple[type[api.Error], object]] = []

    def connect(
        self,
        kwargs,
        connection_maker: Callable[
            [], CDispatch | DispatchBaseClass
        ] = make_COM_connecter,
    ) -> None:
        if verbose > 9:
            print(f"{kwargs=}")
        try:
            # insert keyword arguments
            self.connection_string = kwargs["connection_string"] % kwargs
        except (KeyError, ValueError, TypeError) as e:
            self._raiseConnectionError(
                api.ProgrammingError(
                    f"Python string format error in connection string: {e!r}"
                )
            )
        self.timeout = kwargs.get("timeout", 30)
        self.mode = kwargs.get("mode", adc.adModeUnknown)
        self.kwargs = kwargs
        if verbose:
            print(
                f'{version} attempting: "{api.redact_connection_string(self.connection_string)}"'
            )
        self.connector = connection_maker()
        self.connector.ConnectionTimeout = self.timeout
        self.connector.ConnectionString = self.connection_string
        self.connector.Mode = self.mode

        try:
            self.connector.Open()  # Open the ADO connection
        except api.Error:
            self._raiseConnectionError(
                api.DatabaseError(
                    f"ADO error trying to Open={api.redact_connection_string(self.connection_string)}"
                )
            )

        try:  # Stefan Fuchs; support WINCCOLEDBProvider
            if self.connector.Properties("Transaction DDL").Value != 0:
                self.supportsTransactions = True
        except pywintypes.com_error:
            pass  # Stefan Fuchs
        self.dbms_name = self.connector.Properties("DBMS Name").Value
        try:  # Stefan Fuchs
            self.dbms_version = self.connector.Properties("DBMS Version").Value
        except pywintypes.com_error:
            pass  # Stefan Fuchs
        self.connector.CursorLocation = defaultCursorLocation  # v2.1 Rose
        if self.supportsTransactions:
            self.connector.IsolationLevel = defaultIsolationLevel
            self._autocommit = bool(kwargs.get("autocommit", False))
            if not self._autocommit:
                self.transaction_level = (
                    self.connector.BeginTrans()
                )  # Disables autocommit & inits transaction_level
        else:
            self._autocommit = True
        if "paramstyle" in kwargs:
            self.paramstyle = kwargs["paramstyle"]  # let setattr do the error checking
        self.messages = []
        if verbose:
            print(f"adodbapi New connection at {id(self):X}")

    def _raiseConnectionError(self, error: api.Error) -> None:
        # -> None because `self.errorhandler` may not throw,
        # and it can only be set after self.__init__, so we can't make it generic.
        eh = self.errorhandler or api.standardErrorHandler
        eh(self, None, type(error), error.args[0] if error.args else None)

    def _closeAdoConnection(self):  # all v2.1 Rose
        """close the underlying ADO Connection object,
        rolling it back first if it supports transactions."""
        if self.connector is None:
            return
        if not self._autocommit:
            if self.transaction_level:
                try:
                    self.connector.RollbackTrans()
                except:
                    pass
        self.connector.Close()
        if verbose:
            print(f"adodbapi Closed connection at {id(self):X}")

    def close(self) -> None:
        """Close the connection now (rather than whenever __del__ is called).

        The connection will be unusable from this point forward;
        an Error (or subclass) exception will be raised if any operation is attempted with the connection.
        The same applies to all cursor objects trying to use the connection.
        """
        # copy the list of cursors to avoid size changing during iteration, then close each one
        for crsr in list(self.cursors.values()):
            crsr.close(dont_tell_me=True)  # close without back-link clearing
        self.messages = []
        try:
            self._closeAdoConnection()  # v2.1 Rose
        except Exception as e:
            self._raiseConnectionError(api.InternalError(e))

        self.connector = None  # type: ignore[assignment] # v2.4.2.2 fix subtle timeout bug
        # per M.Hammond: "I expect the benefits of uninitializing are probably fairly small,
        #    so never uninitializing will probably not cause any problems."

    def commit(self) -> None:
        """Commit any pending transaction to the database.

        Note that if the database supports an auto-commit feature,
        this must be initially off. An interface method may be provided to turn it back on.
        Database modules that do not support transactions should implement this method with void functionality.
        """
        self.messages = []
        if not self.supportsTransactions:
            return

        try:
            self.transaction_level = self.connector.CommitTrans()
            if verbose > 1:
                print(f"commit done on connection at {id(self):X}")
            if not (
                self._autocommit
                or (self.connector.Attributes & adc.adXactAbortRetaining)
            ):
                # If attributes has adXactCommitRetaining it performs retaining commits that is,
                # calling CommitTrans automatically starts a new transaction. Not all providers support this.
                # If not, we will have to start a new transaction by this command:
                self.transaction_level = self.connector.BeginTrans()
        except Exception as e:
            self._raiseConnectionError(api.ProgrammingError(e))

    def _rollback(self):
        """In case a database does provide transactions this method causes the the database to roll back to
        the start of any pending transaction. Closing a connection without committing the changes first will
        cause an implicit rollback to be performed.

        If the database does not support the functionality required by the method, the interface should
        throw an exception in case the method is used.
        The preferred approach is to not implement the method and thus have Python generate
        an AttributeError in case the method is requested. This allows the programmer to check for database
        capabilities using the standard hasattr() function.

        For some dynamically configured interfaces it may not be appropriate to require dynamically making
        the method available. These interfaces should then raise a NotSupportedError to indicate the
        non-ability to perform the roll back when the method is invoked.
        """
        self.messages = []
        if (
            self.transaction_level
        ):  # trying to roll back with no open transaction causes an error
            try:
                self.transaction_level = self.connector.RollbackTrans()
                if verbose > 1:
                    print(f"rollback done on connection at {id(self):X}")
                if not self._autocommit and not (
                    self.connector.Attributes & adc.adXactAbortRetaining
                ):
                    # If attributes has adXactAbortRetaining it performs retaining aborts that is,
                    # calling RollbackTrans automatically starts a new transaction. Not all providers support this.
                    # If not, we will have to start a new transaction by this command:
                    if not self.transaction_level:
                        self.transaction_level = self.connector.BeginTrans()
            except Exception as e:
                self._raiseConnectionError(api.ProgrammingError(e))

    @property
    def paramstyle(self) -> api.ParamStyle:
        return self._paramstyle

    @paramstyle.setter
    def paramstyle(self, value: api.ParamStyle) -> None:
        if value not in api.accepted_paramstyles:
            self._raiseConnectionError(
                api.NotSupportedError(
                    f"paramstyle={value!r} not in: {api.accepted_paramstyles!r}"
                )
            )
        self._paramstyle: api.ParamStyle = value

    @property
    def variantConversions(self) -> Mapping[int, Callable[[Any], object]]:
        """Can be set to override api.variantConversions in Cursor.

        Raises AttributeError when unset, so Cursor falls back to the default.
        """
        return self._variantConversions

    @variantConversions.setter
    def variantConversions(self, value: Mapping[int, Callable[[Any], object]]) -> None:
        # make a new copy -- no changes in the default, please
        self._variantConversions = copy.copy(value)

    @variantConversions.deleter
    def variantConversions(self) -> None:
        del self._variantConversions

    @property
    def rollback(self) -> Callable[[], None]:
        """Gets the rollback method so the caller can execute it.

        The rollback method only appears if the database supports transactions
        """
        if self.supportsTransactions:
            return self._rollback
        else:
            raise AttributeError("this data provider does not support Rollback")

    @property
    def autocommit(self) -> bool:
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value: bool) -> None:
        """extension: allow user to turn autocommit on or off"""
        if not self.supportsTransactions:
            return
        # Coercion redundant, kept for backwards compatibility
        self._autocommit = bool(value)
        try:
            self._rollback()  # must clear any outstanding transactions
        except:
            pass
        if not self._autocommit and not self.transaction_level:
            # turning autocommit off must start a transaction
            self.transaction_level = self.connector.BeginTrans()

    def cursor(self) -> Cursor:
        """Return a new Cursor Object using the connection."""
        self.messages = []
        return Cursor(self)

    def _i_am_here(self, crsr):
        """message from a new cursor proclaiming its existence"""
        oid = id(crsr)
        self.cursors[oid] = crsr

    def _i_am_closing(self, crsr):
        """message from a cursor giving connection a chance to clean up"""
        try:
            del self.cursors[id(crsr)]
        except:
            pass

    def printADOerrors(self) -> None:
        j = self.connector.Errors.Count
        if j:
            print(f"ADO Errors: ({j})")
        for e in self.connector.Errors:
            print("Description:", e.Description)
            print("Error:", e.Number, adc.adoErrors.get(e.Number, "unknown"))
            if e.Number == adc.ado_error_TIMEOUT:
                print(
                    "Timeout Error: Try using adodbapi.connect(constr,timeout=Nseconds)"
                )
            print("Source:", e.Source)
            print("NativeError:", e.NativeError)
            print("SQL State:", e.SQLState)

    def _suggest_error_class(self):
        """Introspect the current ADO Errors and determine an appropriate error class.

        Error.SQLState is a SQL-defined error condition, per the SQL specification:
        https://www.contrib.andrew.cmu.edu/~shadow/sql/sql1992.txt

        The 23000 class of errors are integrity errors.
        Error 40002 is a transactional integrity error.
        """
        if self.connector is not None:
            for e in self.connector.Errors:
                state = str(e.SQLState)
                if state.startswith("23") or state == "40002":
                    return api.IntegrityError
        return api.DatabaseError

    def __del__(self) -> None:
        try:
            self._closeAdoConnection()  # v2.1 Rose
        except:
            pass
        self.connector = None  # type: ignore[assignment]

    def __enter__(self) -> Self:  # Connections are context managers
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type:
            self._rollback()  # automatic rollback on errors
        else:
            self.commit()

    def get_table_names(self) -> list[str]:
        schema = self.connector.OpenSchema(20)  # constant = adSchemaTables

        tables = []
        while not schema.EOF:
            name = schema.Fields("TABLE_NAME").Value
            tables.append(name)
            schema.MoveNext()
        del schema
        return tables


# # # # # ----- the Class that defines a cursor ----- # # # # #
class Cursor:
    ## ** api required attributes:
    ## description...
    ##    This read-only attribute is a sequence of 7-item sequences.
    ##    Each of these sequences contains information describing one result column:
    ##        (name, type_code, display_size, internal_size, precision, scale, null_ok).
    ##    This attribute will be None for operations that do not return rows or if the
    ##    cursor has not had an operation invoked via the executeXXX() method yet.
    ##    The type_code can be interpreted by comparing it to the Type Objects specified in the section below.
    ## rowcount...
    ##    This read-only attribute specifies the number of rows that the last executeXXX() produced
    ##    (for DQL statements like select) or affected (for DML statements like update or insert).
    ##    The attribute is -1 in case no executeXXX() has been performed on the cursor or
    ##    the rowcount of the last operation is not determinable by the interface.[7]
    ## arraysize...
    ##    This read/write attribute specifies the number of rows to fetch at a time with fetchmany().
    ##    It defaults to 1 meaning to fetch a single row at a time.
    ##    Implementations must observe this value with respect to the fetchmany() method,
    ##    but are free to interact with the database a single row at a time.
    ##    It may also be used in the implementation of executemany().
    ## ** extension attributes:
    ## paramstyle...
    ##   allows the programmer to override the connection's default paramstyle
    ## errorhandler...
    ##   allows the programmer to override the connection's default error handler

    def __init__(self, connection: Connection) -> None:
        self.command = None
        self._ado_prepared: bool | Literal["setup"] = False
        self.messages: list[tuple[type[api.Error], object]] = []
        self.connection: Connection = connection
        self.paramstyle = connection.paramstyle
        """Used for overriding the paramstyle"""
        self._parameter_names: list[str] = []
        self.recordset_is_remote = False
        self.rs = None
        """The ADO recordset for this cursor"""
        self.converters: list[Callable[[object], object]] = []
        """Conversion function for each column"""
        self.columnNames: dict[str, int] = {}
        """Names of columns {lowercase name : number,...}"""
        self.numberOfColumns = 0
        self._description = None
        self.rowcount = -1
        self.errorhandler = connection.errorhandler
        self.arraysize = 1
        connection._i_am_here(self)
        if verbose:
            print(
                f"{version} New cursor at {id(self):X} on conn {id(self.connection):X}"
            )

    def __iter__(self) -> Iterator[api.SQLrow]:  # [2.1 Zamarev]
        return iter(self.fetchone, None)  # [2.1 Zamarev]

    def prepare(self, operation) -> None:
        self.command = operation
        self._description = None
        self._ado_prepared = "setup"

    def __next__(self) -> api.SQLrow:
        r = self.fetchone()
        if r:
            return r
        raise StopIteration

    def __enter__(self) -> Self:
        """Allow database cursors to be used with context managers."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Allow database cursors to be used with context managers."""
        self.close()

    def _raiseCursorError(self, error: api.Error) -> None:
        # -> None because `self.errorhandler` may not throw,
        # and it can only be set after Connection.__init__, so we can't make it generic.
        eh = self.errorhandler or api.standardErrorHandler
        eh(self.connection, self, type(error), error.args[0] if error.args else None)

    def build_column_info(self, recordset) -> None:
        self.converters = []  # conversion function for each column
        self.columnNames = {}  # names of columns {lowercase name : number,...}
        self._description = None

        # if EOF and BOF are true at the same time, there are no records in the recordset
        if (recordset is None) or (recordset.State == adc.adStateClosed):
            self.rs = None
            self.numberOfColumns = 0
            return
        self.rs = recordset  # v2.1.1 bkline
        self.recordset_format = api.RS_WIN_32
        self.numberOfColumns = recordset.Fields.Count
        try:
            varCon = self.connection.variantConversions
        except AttributeError:
            varCon = api.variantConversions
        for i in range(self.numberOfColumns):
            f = self.rs.Fields(i)
            try:
                # conversion function for this column
                self.converters.append(varCon[f.Type])
            except KeyError:
                self._raiseCursorError(
                    api.InternalError(f"Data column of Unknown ADO type={f.Type}")
                )
            self.columnNames[f.Name.lower()] = i  # columnNames lookup

    def _makeDescriptionFromRS(self) -> None:
        # Abort if closed or no recordset.
        if self.rs is None:
            self._description = None
            return
        desc = []
        for i in range(self.numberOfColumns):
            f = self.rs.Fields(i)
            if self.rs.EOF or self.rs.BOF:
                display_size = None
            else:
                # Length of the current row's value, not a display size of the column.
                # PEP 249 suggests None when there is no meaningful value.
                # https://peps.python.org/pep-0249/#description
                # TODO: Decide whether to always use None, or keep this value for backwards compatibility
                display_size = f.ActualSize
            null_ok = bool(f.Attributes & adc.adFldMayBeNull)  # v2.1 Cole
            desc.append(
                (
                    f.Name,
                    f.Type,
                    display_size,
                    f.DefinedSize,
                    f.Precision,
                    f.NumericScale,
                    null_ok,
                )
            )
        self._description = desc

    def get_description(self) -> list[ColumnDescription] | None:
        if not self._description:
            self._makeDescriptionFromRS()
        return self._description

    @property
    def description(self) -> list[ColumnDescription] | None:
        return self.get_description()

    def format_description(self, d: int | ColumnDescription) -> str:
        """Format db_api description tuple for printing."""
        if self.description is None:
            self._makeDescriptionFromRS()
        if self.description is None:
            return "None"
        if isinstance(d, int):
            d = self.description[d]
        desc = "Name= {}, Type= {}, DispSize= {}, IntSize= {}, Precision= {}, Scale= {} NullOK={}".format(
            d[0],
            adc.adTypeNames.get(d[1], str(d[1]) + " (unknown type)"),
            d[2],
            d[3],
            d[4],
            d[5],
            d[6],
        )
        return desc

    def close(self, dont_tell_me=False) -> None:
        """Close the cursor now (rather than whenever __del__ is called).
        The cursor will be unusable from this point forward; an Error (or subclass)
        exception will be raised if any operation is attempted with the cursor.
        """
        if self.connection is None:
            return
        self.messages = []
        if (
            # rs exists and is open      #v2.1 Rose
            self.rs and self.rs.State != adc.adStateClosed
        ):
            self.rs.Close()  # v2.1 Rose
            self.rs = None  # let go of the recordset so ADO will let it be disposed #v2.1 Rose
        if not dont_tell_me:
            # take me off the connection's cursors list
            self.connection._i_am_closing(self)
        self.connection = None  # type: ignore[assignment]  # this will make all future method calls on me throw an exception
        if verbose:
            print(f"adodbapi Closed cursor at {id(self):X}")

    def __del__(self) -> None:
        try:
            self.close()
        except:
            pass

    def _new_command(self, command_type=adc.adCmdText):
        # In case this method returns early and self.errorhandler doesn't raise,
        # drop the previous cmd so any later use fails loudly.
        self.__dict__.pop("cmd", None)
        self.messages = []

        if self.connection is None:
            self._raiseCursorError(api.InterfaceError("Cursor has no connection"))
            return  # Still return in case a custom errorHandler doesn't raise
        try:
            self.cmd = Dispatch("ADODB.Command")
            self.cmd.ActiveConnection = self.connection.connector
            self.cmd.CommandTimeout = self.connection.timeout
            self.cmd.CommandType = command_type
            self.cmd.CommandText = self.commandText
            self.cmd.Prepared = bool(self._ado_prepared)
        except:
            self._raiseCursorError(
                api.DatabaseError(
                    f"Error creating new ADODB.Command object for {self.commandText!r}"
                ),
            )

    def _execute_command(self):
        # Stored procedures may have an integer return value
        self.return_value = None
        recordset = None
        count = -1  # default value
        if verbose:
            print(f'Executing command="{self.commandText}"')
        try:
            # ----- the actual SQL is executed here ---
            recordset, count = self.cmd.Execute()
            # ----- ------------------------------- ---
        except Exception as e:
            _message = ""
            if hasattr(e, "args"):
                _message += str(e.args) + "\n"
            _message += f"Command:\n{self.commandText}\nParameters:\n{format_parameters(self.cmd.Parameters, True)}"
            klass = self.connection._suggest_error_class()
            self._raiseCursorError(klass(_message))
        self.rowcount = count
        # recordset is None if self.errorhandler didn't raise
        if recordset is not None:
            try:
                self.rowcount = recordset.RecordCount
            except pywintypes.com_error:
                pass
        self.build_column_info(recordset)

        # The ADO documentation hints that obtaining the recordcount may be timeconsuming
        #   "If the Recordset object does not support approximate positioning, this property
        #    may be a significant drain on resources # [ekelund]
        # Therefore, COM will not return rowcount for server-side cursors. [Cole]
        # Client-side cursors (the default since v2.8) will force a static
        # cursor, and rowcount will then be set accurately [Cole]

    def get_rowcount(self) -> int:
        return self.rowcount

    def get_returned_parameters(self) -> list[object]:
        """with some providers, returned parameters and the .return_value are not available until
        after the last recordset has been read.  In that case, you must coll nextset() until it
        returns None, then call this method to get your returned information."""
        # store procedures may return altered parameters, including an added "return value" item
        retLst: list[object] = []
        for p in tuple(self.cmd.Parameters):
            if verbose > 2:
                print(
                    'Returned=Name: {}, Dir.: {}, Type: {}, Size: {}, Value: "{}",'
                    " Precision: {}, NumericScale: {}".format(
                        p.Name,
                        adc.directions[p.Direction],
                        adc.adTypeNames.get(p.Type, str(p.Type) + " (unknown type)"),
                        p.Size,
                        p.Value,
                        p.Precision,
                        p.NumericScale,
                    )
                )
            pyObject = api.convert_to_python(p.Value, api.variantConversions[p.Type])
            if p.Direction == adc.adParamReturnValue:
                # also load the undocumented attribute (Vernon's Error!)
                self.returnValue = pyObject
                self.return_value = pyObject
            else:
                retLst.append(pyObject)
        return retLst  # return the parameter list to the caller

    def callproc(self, procname, parameters=None) -> list[object]:
        """Call a stored database procedure with the given name.
        The sequence of parameters must contain one entry for each
        argument that the sproc expects. The result of the
        call is returned as modified copy of the input
        sequence.  Input parameters are left untouched, output and
        input/output parameters replaced with possibly new values.

        The sproc may also provide a result set as output,
        which is available through the standard .fetch*() methods.
        Extension: A "return_value" property may be set on the
        cursor if the sproc defines an integer return value.
        """
        self._parameter_names = []
        self.commandText = procname
        self._new_command(command_type=adc.adCmdStoredProc)
        self._buildADOparameterList(parameters, sproc=True)
        if verbose > 2:
            print(
                "Calling Stored Proc with Params=",
                format_parameters(self.cmd.Parameters, True),
            )
        self._execute_command()
        return self.get_returned_parameters()

    def _reformat_operation(self, operation, parameters):
        if self.paramstyle in ("format", "pyformat"):  # convert %s to ?
            operation, self._parameter_names = api.changeFormatToQmark(operation)
        elif self.paramstyle == "named" or (
            self.paramstyle == "dynamic" and isinstance(parameters, Mapping)
        ):
            # convert :name to ?
            operation, self._parameter_names = api.changeNamedToQmark(operation)
        return operation

    def _buildADOparameterList(
        self, parameters: Mapping[str, object] | Sequence[object] | None, sproc=False
    ):
        self.parameters = parameters
        dbms = (self.connection.dbms_name or "").lower()
        com_dates = (
            "jet" in dbms or "access" in dbms
        )  # Jet/ACE: see _configure_parameter
        offset_text = "sql server" in dbms  # datetimeoffset: see _configure_parameter
        try:
            provider = str(self.connection.connector.Provider).lower()
        except Exception:
            provider = ""
        dates_text = provider.startswith("msdasql")  # ODBC: see _configure_parameter
        if parameters is None:
            parameters = ()

        # Note: ADO does not preserve the parameter list, even if "Prepared" is True, so we must build every time.
        parameters_known = False
        if sproc:  # needed only if we are calling a stored procedure
            try:  # attempt to use ADO's parameter list
                self.cmd.Parameters.Refresh()
                if verbose > 2:
                    print(
                        "ADO detected Params=",
                        format_parameters(self.cmd.Parameters, True),
                    )
                    print(f"Program Parameters={parameters!r}")
                parameters_known = True
            except api.Error:
                if verbose:
                    print("ADO Parameter Refresh failed")
            else:
                if self.cmd.Parameters.Count == 0:
                    # Not even a return value: the procedure does not exist, or the user
                    # may not execute it. Build our own list and let the server report
                    # the real error.
                    parameters_known = False
                elif len(parameters) != self.cmd.Parameters.Count - 1:
                    raise api.ProgrammingError(
                        f"You must supply {self.cmd.Parameters.Count - 1} parameters for this stored procedure"
                    )
        if sproc or parameters:
            i = 0
            if parameters_known:  # use ado parameter list
                if self._parameter_names:  # named parameters
                    assert isinstance(parameters, Mapping)
                    for i, pm_name in enumerate(self._parameter_names):
                        p = self.cmd.Parameters(i)
                        try:
                            _configure_parameter(
                                p,
                                parameters[pm_name],
                                p.Type,
                                parameters_known,
                                com_dates,
                                offset_text,
                                dates_text,
                            )
                        except Exception as e:
                            _message = f"Error Converting Parameter {p.Name}: {adc.ado_type_name(p.Type)}, {p.Value} <- {parameters[pm_name]!r}\n"
                            self._raiseCursorError(
                                api.DataError(f"{_message}->{e.args!r}")
                            )
                else:  # regular sequence of parameters
                    for value in parameters:
                        p = self.cmd.Parameters(i)
                        if (
                            p.Direction == adc.adParamReturnValue
                        ):  # this is an extra parameter added by ADO
                            i += 1  # skip the extra
                            p = self.cmd.Parameters(i)
                        try:
                            _configure_parameter(
                                p,
                                value,
                                p.Type,
                                parameters_known,
                                com_dates,
                                offset_text,
                                dates_text,
                            )
                        except Exception as e:
                            _message = f"Error Converting Parameter {p.Name}: {adc.ado_type_name(p.Type)}, {p.Value} <- {value!r}\n"
                            self._raiseCursorError(
                                api.DataError(f"{_message}->{e.args!r}")
                            )
                        i += 1
            else:  # -- build own parameter list
                # we expect a dictionary of parameters, this is the list of expected names
                if self._parameter_names:
                    assert isinstance(parameters, Mapping)
                    for parm_name in self._parameter_names:
                        elem = parameters[parm_name]
                        adotype = api.pyTypeToADOType(elem)
                        p = self.cmd.CreateParameter(
                            parm_name, adotype, adc.adParamInput
                        )
                        _configure_parameter(
                            p,
                            elem,
                            adotype,
                            parameters_known,
                            com_dates,
                            offset_text,
                            dates_text,
                        )
                        try:
                            self.cmd.Parameters.Append(p)
                        except Exception as e:
                            _message = f"Error Building Parameter {p.Name}: {adc.ado_type_name(p.Type)}, {p.Value} <- {elem!r}\n"
                            self._raiseCursorError(
                                api.DataError(f"{_message}->{e.args!r}")
                            )
                else:  # expecting the usual sequence of parameters
                    if sproc:
                        p = self.cmd.CreateParameter(
                            "@RETURN_VALUE", adc.adInteger, adc.adParamReturnValue
                        )
                        self.cmd.Parameters.Append(p)

                    for elem in parameters:
                        name = f"p{i}"
                        adotype = api.pyTypeToADOType(elem)
                        p = self.cmd.CreateParameter(
                            name, adotype, adc.adParamInput
                        )  # Name, Type, Direction, Size, Value
                        _configure_parameter(
                            p,
                            elem,
                            adotype,
                            parameters_known,
                            com_dates,
                            offset_text,
                            dates_text,
                        )
                        try:
                            self.cmd.Parameters.Append(p)
                        except Exception as e:
                            _message = f"Error Building Parameter {p.Name}: {adc.ado_type_name(p.Type)}, {p.Value} <- {elem!r}\n"
                            self._raiseCursorError(
                                api.DataError(f"{_message}->{e.args!r}")
                            )
                        i += 1
                if self._ado_prepared == "setup":
                    # parameters will be "known" by ADO next loop
                    self._ado_prepared = True

    def execute(self, operation, parameters=None) -> None:
        """Prepare and execute a database operation (query or command).

        Parameters may be provided as sequence or mapping and will be bound to variables in the operation.
        Variables are specified in a database-specific notation
        (see the module's paramstyle attribute for details). [5]
        A reference to the operation will be retained by the cursor.
        If the same operation object is passed in again, then the cursor
        can optimize its behavior. This is most effective for algorithms
        where the same operation is used, but different parameters are bound to it (many times).

        For maximum efficiency when reusing an operation, it is best to use
        the setinputsizes() method to specify the parameter types and sizes ahead of time.
        It is legal for a parameter to not match the predefined information;
        the implementation should compensate, possibly with a loss of efficiency.

        The parameters may also be specified as list of tuples to e.g. insert multiple rows in
        a single operation, but this kind of usage is depreciated: executemany() should be used instead.

        Return value is not defined.

        [5] The module will use the __getitem__ method of the parameters object to map either positions
        (integers) or names (strings) to parameter values. This allows for both sequences and mappings
        to be used as input.
        The term "bound" refers to the process of binding an input value to a database execution buffer.
        In practical terms, this means that the input value is directly used as a value in the operation.
        The client should not be required to "escape" the value so that it can be used -- the value
        should be equal to the actual database value."""
        if (
            self.command is not operation
            or self._ado_prepared == "setup"
            or not hasattr(self, "commandText")
        ):
            if self.command is not operation:
                self._ado_prepared = False
                self.command = operation
            self._parameter_names = []
            self.commandText = (
                operation
                if (self.paramstyle == "qmark" or not parameters)
                else self._reformat_operation(operation, parameters)
            )
        self._new_command()
        self._buildADOparameterList(parameters)
        if verbose > 3:
            print("Params=", format_parameters(self.cmd.Parameters, True))
        self._execute_command()

    def executemany(self, operation, seq_of_parameters) -> None:
        """Prepare a database operation (query or command)
        and then execute it against all parameter sequences or mappings found in the sequence seq_of_parameters.

        Return values are not defined.
        """
        self.messages = []
        total_recordcount = 0

        self.prepare(operation)
        for params in seq_of_parameters:
            self.execute(self.command, params)
            if self.rowcount == -1:
                total_recordcount = -1
            if total_recordcount != -1:
                total_recordcount += self.rowcount
        self.rowcount = total_recordcount

    def _fetch(self, limit=None) -> list[api.SQLrow] | api.SQLrows:
        """Fetch rows from the current recordset.

        limit -- Number of rows to fetch, or None (default) to fetch all rows.
        """
        if self.connection is None or self.rs is None:
            self._raiseCursorError(
                api.FetchFailedError("fetch() on closed connection or empty query set")
            )
            return []  # Still return in case a custom errorHandler doesn't raise

        if self.rs.State == adc.adStateClosed or self.rs.BOF or self.rs.EOF:
            return []
        if limit:  # limit number of rows retrieved
            ado_results = self.rs.GetRows(limit)
        else:  # get all rows
            ado_results = self.rs.GetRows()
        if self.recordset_format == api.RS_ARRAY:
            # result of GetRows is a two-dimension array
            # length of first dimension
            length = len(ado_results) // self.numberOfColumns
        else:  # pywin32
            length = len(ado_results[0])  # result of GetRows is tuples in a tuple
        # new object to hold the results of the fetch
        return api.SQLrows(ado_results, length, self)

    def fetchone(self) -> api.SQLrow | None:
        """Fetch the next row of a query result set, returning a single sequence,
        or None when no more data is available.

        An Error (or subclass) exception is raised if the previous call to executeXXX()
        did not produce any result set or no call was issued yet.
        """
        self.messages = []
        result = self._fetch(1)
        if result:  # return record (not list of records)
            return result[0]
        return None

    def fetchmany(self, size=None) -> list[api.SQLrow] | api.SQLrows:
        """Fetch the next set of rows of a query result, returning a list of tuples. An empty sequence is returned when no more rows are available.

        The number of rows to fetch per call is specified by the parameter.
        If it is not given, the cursor's arraysize determines the number of rows to be fetched.
        The method should try to fetch as many rows as indicated by the size parameter.
        If this is not possible due to the specified number of rows not being available,
        fewer rows may be returned.

        An Error (or subclass) exception is raised if the previous call to executeXXX()
        did not produce any result set or no call was issued yet.

        Note there are performance considerations involved with the size parameter.
        For optimal performance, it is usually best to use the arraysize attribute.
        If the size parameter is used, then it is best for it to retain the same value from
        one fetchmany() call to the next.
        """
        self.messages = []
        if size is None:
            size = self.arraysize
        return self._fetch(size)

    def fetchall(self) -> list[api.SQLrow] | api.SQLrows:
        """Fetch all (remaining) rows of a query result, returning them as a sequence of sequences (e.g. a list of tuples).

        Note that the cursor's arraysize attribute
        can affect the performance of this operation.
        An Error (or subclass) exception is raised if the previous call to executeXXX()
        did not produce any result set or no call was issued yet.
        """
        self.messages = []
        return self._fetch()

    def nextset(self) -> bool | None:
        """Skip to the next available recordset, discarding any remaining rows from the current recordset.

        If there are no more sets, the method returns None. Otherwise, it returns a true
        value and subsequent calls to the fetch methods will return rows from the next result set.

        An Error (or subclass) exception is raised if the previous call to executeXXX()
        did not produce any result set or no call was issued yet.
        """
        self.messages = []
        if self.connection is None or self.rs is None:
            self._raiseCursorError(
                api.OperationalError(
                    "nextset() on closed connection or empty query set"
                ),
            )
            return None

        try:  # [begin 2.1 ekelund]
            rsTuple = self.rs.NextRecordset()  #
        except pywintypes.com_error as exc:  # return appropriate error
            self._raiseCursorError(api.NotSupportedError(exc.args))  # [end 2.1 ekelund]
        recordset = rsTuple[0]
        if recordset is None:
            return None
        self.build_column_info(recordset)
        return True

    def setinputsizes(self, sizes) -> None:
        pass

    def setoutputsize(self, size, column=None) -> None:
        pass

    def _last_query(self):  # let the programmer see what query we actually used
        try:
            if self.parameters is None:
                ret = self.commandText
            else:
                ret = f"{self.commandText},parameters={self.parameters!r}"
        except:
            ret = None
        return ret

    query = property(_last_query, None, None, "returns the last query executed")


if __name__ == "__main__":
    raise api.ProgrammingError(version + " cannot be run as a main program.")
