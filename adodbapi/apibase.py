"""adodbapi - A python DB API 2.0 (PEP 249) interface to Microsoft ADO

Copyright (C) 2002 Henrik Ekelund, version 2.1 by Vernon Cole
* https://sourceforge.net/projects/pywin32
* https://sourceforge.net/projects/adodbapi
"""

from __future__ import annotations

import datetime
import decimal
import numbers
import re
import sys
import time
from abc import abstractmethod
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    NoReturn,
    TypeVar,
    get_args,
    overload,
)

from . import ado_consts as adc

if TYPE_CHECKING:
    from typing_extensions import TypeAlias

    from .adodbapi import Connection, Cursor

_T = TypeVar("_T")
_R = TypeVar("_R")
_V = TypeVar("_V")

verbose = False  # debugging flag

ParamStyle: TypeAlias = Literal["qmark", "named", "format", "pyformat", "dynamic"]


# ------- Error handlers ------
def standardErrorHandler(
    connection: Connection,
    cursor: Cursor | None,
    errorclass: type[Error],
    errorvalue: object,
) -> NoReturn:
    err = (errorclass, errorvalue)
    try:
        connection.messages.append(err)
    except:
        pass
    if cursor is not None:
        try:
            cursor.messages.append(err)
        except:
            pass
    raise errorclass(errorvalue)


class Error(Exception):
    pass  # Exception that is the base class of all other error
    # exceptions. You can use this to catch all errors with one
    # single 'except' statement. Warnings are not considered
    # errors and thus should not use this class as base. It must
    # be a subclass of the Python StandardError (defined in the
    # module exceptions).


class Warning(Exception):
    pass


class InterfaceError(Error):
    pass


class DatabaseError(Error):
    pass


class InternalError(DatabaseError):
    pass


class OperationalError(DatabaseError):
    pass


class ProgrammingError(DatabaseError):
    pass


class IntegrityError(DatabaseError):
    pass


class DataError(DatabaseError):
    pass


class NotSupportedError(DatabaseError):
    pass


class FetchFailedError(OperationalError):
    """
    Error is used by RawStoredProcedureQuerySet to determine when a fetch
    failed due to a connection being closed or there is no record set
    returned. (Non-standard, added especially for django)
    """

    pass


# # # # # ----- Type Objects and Constructors ----- # # # # #
# Many databases need to have the input in a particular format for binding to an operation's input parameters.
# For example, if an input is destined for a DATE column, then it must be bound to the database in a particular
# string format. Similar problems exist for "Row ID" columns or large binary items (e.g. blobs or RAW columns).
# This presents problems for Python since the parameters to the executeXXX() method are untyped.
# When the database module sees a Python string object, it doesn't know if it should be bound as a simple CHAR
# column, as a raw BINARY item, or as a DATE.
#
# To overcome this problem, a module must provide the constructors defined below to create objects that can
# hold special values. When passed to the cursor methods, the module can then detect the proper type of
# the input parameter and bind it accordingly.

# A Cursor Object's description attribute returns information about each of the result columns of a query.
# The type_code must compare equal to one of Type Objects defined below. Type Objects may be equal to more than
# one type code (e.g. DATETIME could be equal to the type codes for date, time and timestamp columns;
# see the Implementation Hints below for details).

# SQL NULL values are represented by the Python None singleton on input and output.

# Note: Usage of Unix ticks for database interfacing can cause troubles because of the limited date range they cover.


# def Date(year, month, day):
#     """This function constructs an object holding a date value."""
#     return dateconverter.date(year, month, day)  # dateconverter.Date(...)
#
# def Time(hour, minute, second):
#     """This function constructs an object holding a time value."""
#     return dateconverter.time(hour, minute, second)  # dateconverter.Time(...)
#
# def Timestamp(year, month, day, hour, minute, second):
#     """This function constructs an object holding a time stamp value."""
#     return dateconverter.datetime(year, month, day, hour, minute, second)  # dateconverter.Timestamp(...)
#
# def DateFromTicks(ticks):
#     """This function constructs an object holding a date value from the given ticks value
#     (number of seconds since the epoch; see the documentation of the standard Python time module for details).
#     """
#     return Date(*time.gmtime(ticks)[:3])
#
# def TimeFromTicks(ticks):
#     """This function constructs an object holding a time value from the given ticks value
#     (number of seconds since the epoch; see the documentation of the standard Python time module for details).
#     """
#     return Time(*time.gmtime(ticks)[3:6])
#
# def TimestampFromTicks(ticks):
#     """This function constructs an object holding a time stamp value from the given
#     ticks value (number of seconds since the epoch;
#     see the documentation of the standard Python time module for details)."""
#     return Timestamp(*time.gmtime(ticks)[:6])
#
# def Binary(aString):
#     """This function constructs an object capable of holding a binary (long) string value."""
#     return bytes(aString)


# -----     Time converters ----------------------------------------------
class TimeConverter:  # this is a generic time converter skeleton
    def __init__(self) -> None:  # the details will be filled in by instances
        self._ordinal_1899_12_31 = datetime.date(1899, 12, 31).toordinal() - 1
        # Use cls.types to compare if an input parameter is a datetime
        self.types = {
            # Dynamically get the types as the methods may be overriden
            type(self.Date(2000, 1, 1)),
            type(self.Time(12, 1, 1)),
            type(self.Timestamp(2000, 1, 1, 12, 1, 1)),
            datetime.datetime,
            datetime.time,
            datetime.date,
        }

    def COMDate(self, obj) -> float:
        """Returns a ComDate from a date-time"""
        if isinstance(obj, datetime.time):
            # A time of day alone is the fraction of a day after COM's day zero
            seconds = obj.hour * 3600 + obj.minute * 60 + obj.second
            return (seconds * 1000000 + obj.microsecond) / 86400000000.0
        try:  # most likely a datetime
            tt = obj.timetuple()

            try:
                ms = obj.microsecond
            except:
                ms = 0
            return self.ComDateFromTuple(tt, ms)
        except:  # might be a tuple
            try:
                return self.ComDateFromTuple(obj)
            except:
                raise ValueError(f'Cannot convert "{obj!r}" to COMdate.')

    def ComDateFromTuple(self, t, microseconds=0) -> float:
        d = datetime.date(t[0], t[1], t[2])
        integerPart = d.toordinal() - self._ordinal_1899_12_31
        ms = (t[3] * 3600 + t[4] * 60 + t[5]) * 1000000 + microseconds
        fractPart = float(ms) / 86400000000.0
        if integerPart < 0:
            # COM dates before 1899-12-30 are negative, but the time of day is still
            # counted forward from midnight: 1899-12-29 06:00 is -1.25, not -0.75.
            return integerPart - fractPart
        return integerPart + fractPart

    @abstractmethod
    def DateObjectFromCOMDate(self, comDate) -> datetime.datetime | time.struct_time:
        """Returns an object of the wanted type from a ComDate"""
        raise NotImplementedError

    @abstractmethod
    def Date(self, year, month, day) -> datetime.date | time.struct_time:
        """This function constructs an object holding a date value."""
        raise NotImplementedError

    @abstractmethod
    def Time(self, hour, minute, second) -> datetime.time | time.struct_time:
        """This function constructs an object holding a time value."""
        raise NotImplementedError

    @abstractmethod
    def Timestamp(
        self, year, month, day, hour, minute, second
    ) -> datetime.datetime | time.struct_time:
        """This function constructs an object holding a time stamp value."""
        raise NotImplementedError

    # All purpose date to ISO format converter
    def DateObjectToIsoFormatString(self, obj) -> str:
        """This function should return a string in the format 'YYYY-MM-dd HH:MM:SS.mmm' (.mmm optional)
        A datetime.time gives just 'HH:MM:SS.mmm', with its UTC offset if it has one."""
        if isinstance(obj, datetime.time):
            # time.isoformat() takes no separator: its first argument is the precision
            return obj.isoformat(
                timespec="milliseconds" if obj.microsecond else "seconds"
            )
        try:  # most likely, a datetime.datetime
            s = obj.isoformat(" ")
            if isinstance(obj, datetime.datetime) and obj.microsecond:
                # Providers reject six decimal places, and ADO keeps only milliseconds.
                s = (
                    obj.replace(microsecond=0).isoformat(" ")
                    + f".{obj.microsecond // 1000:03d}"
                )
        except (TypeError, AttributeError):
            if isinstance(obj, datetime.date):
                s = obj.isoformat() + " 00:00:00"  # return exact midnight
            else:
                try:  # but may be time.struct_time
                    s = time.strftime("%Y-%m-%d %H:%M:%S", obj)
                except:
                    raise ValueError(f'Cannot convert "{obj!r}" to isoformat')
        return s


class pythonDateTimeConverter(TimeConverter):  # standard since Python 2.3
    def __init__(self) -> None:
        TimeConverter.__init__(self)

    def DateObjectFromCOMDate(self, comDate) -> datetime.datetime:
        if isinstance(comDate, datetime.datetime):
            odn = comDate.toordinal()
            tim = comDate.time()
            new = datetime.datetime.combine(datetime.datetime.fromordinal(odn), tim)
            return new
            # return comDate.replace(tzinfo=None) # make non aware
        else:
            fComDate = float(comDate)  # ComDate is number of days since 1899-12-31
        integerPart = int(fComDate)
        # Before 1899-12-30 the number is negative, but the time of day is still
        # counted forward from midnight, so use the size of the fraction.
        floatpart = abs(fComDate - integerPart)
        ##if floatpart == 0.0:
        ##    return datetime.date.fromordinal(integerPart + self._ordinal_1899_12_31)
        dte = datetime.datetime.fromordinal(
            integerPart + self._ordinal_1899_12_31
        ) + datetime.timedelta(milliseconds=floatpart * 86400000)
        # millisecondsperday=86400000 # 24*60*60*1000
        return dte

    def Date(self, year, month, day) -> datetime.date:
        return datetime.date(year, month, day)

    def Time(self, hour, minute, second) -> datetime.time:
        return datetime.time(hour, minute, second)

    def Timestamp(self, year, month, day, hour, minute, second) -> datetime.datetime:
        return datetime.datetime(year, month, day, hour, minute, second)


class pythonTimeConverter(TimeConverter):
    """The old, ?nix type date and time. Caution: this Class gets confused by timezones and DST"""

    def __init__(self) -> None:
        TimeConverter.__init__(self)
        self.types.add(time.struct_time)

    def DateObjectFromCOMDate(self, comDate) -> time.struct_time:
        """Returns ticks since 1970"""
        if isinstance(comDate, datetime.datetime):
            return comDate.timetuple()
        else:
            fcomDate = float(comDate)
        secondsperday = 86400  # 24*60*60
        # ComDate is number of days since 1899-12-31, gmtime epoch is 1970-1-1 = 25569 days
        return time.gmtime(secondsperday * (fcomDate - 25569.0))

    def Date(self, year, month, day) -> time.struct_time:
        return self.Timestamp(year, month, day, 0, 0, 0)

    def Time(self, hour, minute, second) -> time.struct_time:
        return time.gmtime((hour * 60 + minute) * 60 + second)

    def Timestamp(self, year, month, day, hour, minute, second) -> time.struct_time:
        return time.localtime(
            time.mktime((year, month, day, hour, minute, second, 0, 0, -1))
        )


base_dateconverter = pythonDateTimeConverter()

# ------ Hiding passwords in messages ---------------------------
_PASSWORD_VALUE = re.compile(
    r"""
    (?P<key>\b(?:password|pwd)\s*=\s*)  # Password=, PWD=, Jet OLEDB:Database Password=, ...
    (?P<value>
        "(?:[^"]|"")*"                 # "quoted", with "" for a quote
        |'(?:[^']|'')*'                # 'quoted', with '' for a quote
        |\{(?:[^}]|\}\})*\}             # {ODBC braces}, with }} for a brace
        |[^;"']*                       # plain, up to ; or a quote around a nested string
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


def redact_connection_string(connection_string: str) -> str:
    """Return the connection string with the value of every password key replaced by ``***``.

    For messages and logs. Covers ``Password``, ``PWD`` and keys that end in "password",
    in nested strings like ``Extended Properties="DSN=x;PWD=..."`` too.
    """
    return _PASSWORD_VALUE.sub(r"\g<key>***", connection_string)


# ------ DB API required module attributes ---------------------
# Not 2: COM objects are used without marshaling them between threads' apartments,
# and Connection doesn't lock its own state.
threadsafety = 1
"""Threads may share the module, but not connections. Open one connection per thread."""

apilevel = "2.0"  # String constant stating the supported DB API level.

paramstyle: ParamStyle = "qmark"  # the default parameter style

# ------ control for an extension which may become part of DB API 3.0 ---
accepted_paramstyles: tuple[ParamStyle, ...] = get_args(ParamStyle)

# ------------------------------------------------------------------------------------------
# define similar types for generic conversion routines
adoIntegerTypes = (
    adc.adInteger,
    adc.adSmallInt,
    adc.adTinyInt,
    adc.adUnsignedInt,
    adc.adUnsignedSmallInt,
    adc.adUnsignedTinyInt,
    adc.adBoolean,
    adc.adError,
)  # max 32 bits
adoRowIdTypes = (adc.adChapter,)  # v2.1 Rose
adoLongTypes = (adc.adBigInt, adc.adFileTime, adc.adUnsignedBigInt)
adoExactNumericTypes = (
    adc.adDecimal,
    adc.adNumeric,
    adc.adVarNumeric,
    adc.adCurrency,
)  # v2.3 Cole
adoApproximateNumericTypes = (adc.adDouble, adc.adSingle)  # v2.1 Cole
adoStringTypes = (
    adc.adBSTR,
    adc.adChar,
    adc.adLongVarChar,
    adc.adLongVarWChar,
    adc.adVarChar,
    adc.adVarWChar,
    adc.adWChar,
)
adoBinaryTypes = (adc.adBinary, adc.adLongVarBinary, adc.adVarBinary)
adoDateTimeTypes = (adc.adDBTime, adc.adDBTimeStamp, adc.adDate, adc.adDBDate)
adoRemainingTypes = (
    adc.adEmpty,
    adc.adIDispatch,
    adc.adIUnknown,
    adc.adPropVariant,
    adc.adArray,
    adc.adUserDefined,
    adc.adVariant,
    adc.adGUID,
)


# this class is a trick to determine whether a type is a member of a related group of types. see PEP notes
class DBAPITypeObject:
    def __init__(self, valuesTuple) -> None:
        self.values = frozenset(valuesTuple)

    def __eq__(self, other) -> bool:
        return other in self.values

    def __ne__(self, other) -> bool:
        return other not in self.values


# -----------------------------------------------------------
# type objects mandated by PEP 249: https://peps.python.org/pep-0249/#type-objects-and-constructors
STRING = DBAPITypeObject(adoStringTypes)
"""This type object is used to describe columns in a database that are string-based (e.g. CHAR). """
BINARY = DBAPITypeObject(adoBinaryTypes)
"""This type object is used to describe (long) binary columns in a database (e.g. LONG, RAW, BLOBs). """
NUMBER = DBAPITypeObject(
    adoIntegerTypes + adoLongTypes + adoExactNumericTypes + adoApproximateNumericTypes
)
"""This type object is used to describe numeric columns in a database. """
DATETIME = DBAPITypeObject(adoDateTimeTypes)
"""This type object is used to describe date/time columns in a database. """
ROWID = DBAPITypeObject(adoRowIdTypes)
"""This type object is used to describe the "Row ID" column in a database. """

OTHER = DBAPITypeObject(adoRemainingTypes)

# ------- utilities for translating python data types to ADO data types ---------------------------------
typeMap = {
    memoryview: adc.adVarBinary,
    float: adc.adDouble,
    type(None): adc.adEmpty,
    str: adc.adBSTR,
    bool: adc.adBoolean,  # v2.1 Cole
    decimal.Decimal: adc.adDecimal,
    int: adc.adBigInt,
    bytes: adc.adVarBinary,
}


def pyTypeToADOType(d) -> int:
    tp = type(d)
    try:
        return typeMap[tp]
    except KeyError:  #   The type was not defined in the pre-computed Type table
        from . import dateconverter

        # maybe it is one of our supported Date/Time types
        if tp in dateconverter.types:
            return adc.adDate
        #  otherwise, attempt to discern the type by probing the data object itself -- to handle duck typing
        if isinstance(d, str):
            return adc.adBSTR
        if isinstance(d, numbers.Integral):
            return adc.adBigInt
        if isinstance(d, numbers.Real):
            return adc.adDouble
        raise DataError(f'cannot convert "{d!r}" (type={tp}) to ADO')


# # # # # # # # # # # # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
# functions to convert database values to Python objects
# ------------------------------------------------------------------------


# variant type : function converting variant to Python value
def variantConvertDate(v) -> datetime.datetime | time.struct_time:
    # this function only called when adodbapi is running
    from . import dateconverter

    return dateconverter.DateObjectFromCOMDate(v)


cvtString = str  # use to get old action of adodbapi v1 if desired


def cvtDecimal(variant) -> decimal.Decimal | None:  # better name
    return _convertNumberWithCulture(variant, decimal.Decimal)


cvtNumeric = cvtDecimal  # older name - don't break old code


def cvtFloat(variant) -> float | None:
    return _convertNumberWithCulture(variant, float)


def _convertNumberWithCulture(variant: object, f: Callable[[Any], _R]) -> _R | None:
    try:
        return f(variant)
    except (ValueError, TypeError, decimal.InvalidOperation):
        try:
            europeVsUS = str(variant).replace(",", ".")
            return f(europeVsUS)
        except (ValueError, TypeError, decimal.InvalidOperation):
            return None


cvtInt = int
cvtLong = int  # only important in old versions where long and int differ
cvtBuffer = bytes
cvtUnicode = str


def identity(x: _T) -> _T:
    return x


def cvtUnusual(variant: _T) -> _T:
    if verbose > 1:
        sys.stderr.write(f"Conversion called for Unusual data={variant!r}\n")
    return variant  # cannot find conversion function -- just give the data to the user


@overload
def convert_to_python(variant: None, func: object) -> None: ...
@overload
def convert_to_python(variant: _T, func: Callable[[_T], _R]) -> _R: ...
def convert_to_python(variant, func):
    """
    Convert a DB value into a Python value.

    :param func: The conversion function appropriate for the value's ADO type. Not called when `variant` is `None`.
    :returns: `None` when `variant` is `None`, otherwise the result of `func(variant)`.
    """
    if variant is None:
        return None
    return func(variant)


class MultiMap(dict[int, _V]):
    """
    A dictionary of ado.type : value, but you can set multiple items by passing an iterable of keys.

    Built from a `{(iterable, of, keys): value}` mapping.
    Useful for defining conversion functions for groups of similar data types.
    """

    def __init__(self, aDict: Mapping[Iterable[int] | int, _V]) -> None:
        for k, v in aDict.items():
            self[k] = v  # we must call __setitem__

    def __setitem__(self, key_or_keys: Iterable[int] | int, value: _V) -> None:
        """Set a single item, or a whole iterable of items"""
        if isinstance(key_or_keys, Iterable):
            # user passed us an iterable, set them individually
            for key in key_or_keys:
                dict.__setitem__(self, key, value)
        else:
            dict.__setitem__(self, key_or_keys, value)


# initialize variantConversions dictionary used to convert SQL to Python
# this is the dictionary of default conversion functions, built by the class above.
# this becomes a class attribute for the Connection, and that attribute is used
# to build the list of column conversion functions for the Cursor
variantConversions = MultiMap[Callable[[Any], object]](
    {
        adoDateTimeTypes: variantConvertDate,
        adoApproximateNumericTypes: cvtFloat,
        adoExactNumericTypes: cvtDecimal,  # use to force decimal rather than unicode
        adoLongTypes: cvtLong,
        adoIntegerTypes: cvtInt,
        adoRowIdTypes: cvtInt,
        adoStringTypes: identity,
        adoBinaryTypes: cvtBuffer,
        adoRemainingTypes: cvtUnusual,
    }
)

# # # # # classes to emulate the result of cursor.fetchxxx() as a sequence of sequences # # # # #
# "an ENUM of how my low level records are laid out"
RS_WIN_32, RS_ARRAY, RS_REMOTE = list(range(1, 4))


class SQLrow:
    """A single database row. Class to emulate a sequence, so that a column may be retrieved by either number or name"""

    def __init__(self, rows: SQLrows, index: int) -> None:
        """
        :param rows: The `SQLrows` container this row belongs to.
        :param index: Which row of `rows` this is.
        """
        self.rows = rows  # parent 'fetch' container object
        self.index = index  # my row number within parent

    def __getattr__(self, name) -> Any | None:
        """Used for row.columnName type of value access"""
        try:
            return self._getValue(self.rows.columnNames[name.lower()])
        except KeyError:
            raise AttributeError(f'Unknown column name "{name}"')

    def _getValue(self, key: int):
        if self.rows.recordset_format == RS_ARRAY:
            # retrieve from two-dimensional array
            v = self.rows.ado_results[key, self.index]
        elif self.rows.recordset_format == RS_REMOTE:
            v = self.rows.ado_results[self.index][key]
        else:  # pywin32 - retrieve from tuple of tuples
            v = self.rows.ado_results[key][self.index]
        if self.rows.converters is NotImplemented:
            return v
        return convert_to_python(v, self.rows.converters[key])

    def __len__(self) -> int:
        return self.rows.numberOfColumns

    @overload
    def __getitem__(self, key: int | str) -> Any | None: ...
    @overload
    def __getitem__(self, key: slice) -> tuple[Any | None, ...]: ...
    def __getitem__(self, key: int | str | slice) -> Any | None:
        """Used for row[key] type of value access"""
        if isinstance(key, int):  # normal row[1] designation
            try:
                return self._getValue(key)
            except IndexError:
                raise
        if isinstance(key, slice):
            indices = key.indices(self.rows.numberOfColumns)
            vl = [self._getValue(i) for i in range(*indices)]
            return tuple(vl)
        try:
            # extension row[columnName] designation
            return self._getValue(self.rows.columnNames[key.lower()])
        except (KeyError, TypeError) as er:
            note = f'No such key as "{key!r}" in {self!r}'
            if sys.version_info >= (3, 11):
                er.add_note(note)
                raise
            else:
                raise type(er)(note) from er

    def __iter__(self) -> Iterator[Any | None]:
        return iter(self.__next__())

    def __next__(self) -> Generator[Any | None]:
        for n in range(self.rows.numberOfColumns):
            yield self._getValue(n)

    def __repr__(self) -> str:  # create a human readable representation
        taglist = sorted(self.rows.columnNames.items(), key=lambda x: x[1])
        s = "<SQLrow={"
        for name, i in taglist:
            s += f"{name}:{self._getValue(i)!r}, "
        return s[:-2] + "}>"

    def __str__(self) -> str:  # create a pretty human readable representation
        return str(
            tuple(str(self._getValue(i)) for i in range(self.rows.numberOfColumns))
        )

    # TO-DO implement pickling an SQLrow directly
    # def __getstate__(self): return self.__dict__
    # def __setstate__(self, d): self.__dict__.update(d)
    # which basically tell pickle to treat your class just like a normal one,
    # taking self.__dict__ as representing the whole of the instance state,
    #  despite the existence of the __getattr__.
    # # # #


class SQLrows:
    """Class to emulate a sequence for multiple rows using a container object"""

    def __init__(self, ado_results, numberOfRows: int, cursor: Cursor) -> None:
        self.ado_results = ado_results
        """Raw result of the SQL fetch. Its layout depends on `recordset_format`."""
        try:
            self.recordset_format = cursor.recordset_format
            self.numberOfColumns = cursor.numberOfColumns
            self.converters = cursor.converters
            self.columnNames = cursor.columnNames
        except AttributeError:
            self.recordset_format = RS_ARRAY
            self.numberOfColumns = 0
            self.converters = []
            self.columnNames = {}
        self.numberOfRows = numberOfRows

    def __len__(self) -> int:
        return self.numberOfRows

    @overload
    def __getitem__(self, item: int) -> SQLrow: ...
    @overload
    def __getitem__(self, item: slice) -> list[SQLrow]: ...
    @overload
    def __getitem__(self, item: tuple[int, int | str]) -> Any | None: ...
    def __getitem__(self, item: int | slice | tuple[int, int | str]) -> object:
        """Used for row or row,column access"""
        if not self.ado_results:
            return []
        if isinstance(item, slice):  # will return a list of row objects
            indices = item.indices(self.numberOfRows)
            return [SQLrow(self, k) for k in range(*indices)]
        elif isinstance(item, tuple) and len(item) == 2:
            # d = some_rowsObject[i,j] will return a datum from a two-dimension address
            i, j = item
            if not isinstance(j, int):
                try:
                    j = self.columnNames[j.lower()]  # convert named column to numeric
                except KeyError:
                    raise KeyError(f"adodbapi: no such column name as {j!r}")
            if self.recordset_format == RS_ARRAY:  # retrieve from two-dimensional array
                v = self.ado_results[j, i]
            elif self.recordset_format == RS_REMOTE:
                v = self.ado_results[i][j]
            else:  # pywin32 - retrieve from tuple of tuples
                v = self.ado_results[j][i]
            if self.converters is NotImplemented:
                return v
            return convert_to_python(v, self.converters[j])
        else:
            row = SQLrow(self, item)  # new row descriptor
            return row

    def __iter__(self) -> Iterator[SQLrow]:
        return iter(self.__next__())

    def __next__(self) -> Generator[SQLrow]:
        for n in range(self.numberOfRows):
            row = SQLrow(self, n)
            yield row
            # # # # #

    # # # # # functions to re-format SQL requests to other paramstyle requirements # # # # # # # # # #


def changeNamedToQmark(op: str) -> tuple[str, list[str]]:
    """Convert from 'named' paramstyle to ADO required '?'mark parameters"""
    outOp = ""
    outparms = []
    # quote all literals -- odd numbered list results are literals.
    chunks = op.split("'")
    inQuotes = False
    for chunk in chunks:
        if inQuotes:  # this is inside a quote
            if chunk == "":  # double apostrophe to quote one apostrophe
                outOp = outOp[:-1]  # so take one away
            else:
                outOp += "'" + chunk + "'"  # else pass the quoted string as is.
        else:  # is SQL code -- look for a :namedParameter
            while chunk:  # some SQL string remains
                sp = chunk.split(":", 1)
                outOp += sp[0]  # concat the part up to the :
                s = ""
                try:
                    chunk = sp[1]
                except IndexError:
                    chunk = ""
                if chunk:  # there was a parameter - parse it out
                    i = 0
                    c = chunk[0]
                    while c.isalnum() or c == "_":
                        i += 1
                        try:
                            c = chunk[i]
                        except IndexError:
                            break
                    s = chunk[:i]
                    chunk = chunk[i:]
                if s:
                    outparms.append(s)  # list the parameters in order
                    outOp += "?"  # put in the Qmark
        inQuotes = not inQuotes
    return outOp, outparms


def changeFormatToQmark(op: str) -> tuple[str, list[str]]:
    """Convert from 'format' paramstyle to ADO required '?'mark parameters"""
    outOp = ""
    outparams: list[str] = []
    # quote all literals -- odd numbered list results are literals.
    chunks = op.split("'")
    inQuotes = False
    for chunk in chunks:
        if inQuotes:
            if outOp != "" and chunk == "":
                # he used a double apostrophe to quote one apostrophe
                outOp = outOp[:-1]  # so take one away
            else:
                outOp += "'" + chunk + "'"  # else pass the quoted string as is.
        else:  # is SQL code -- look for a %s parameter
            if "%(" in chunk:  # ugh! pyformat!
                while chunk:  # some SQL string remains
                    sp = chunk.split("%(", 1)
                    outOp += sp[0]  # concat the part up to the %
                    if len(sp) > 1:
                        try:
                            s, chunk = sp[1].split(")s", 1)  # find the ')s'
                        except ValueError:
                            raise ProgrammingError(
                                f'Pyformat SQL has incorrect format near "{chunk}"'
                            )
                        outparams.append(s)
                        outOp += "?"  # put in the Qmark
                    else:
                        chunk = ""
            else:  # proper '%s' format
                sp = chunk.split("%s")  # make each %s
                outOp += "?".join(sp)  # into ?
        inQuotes = not inQuotes  # every other chunk is a quoted string
    return outOp, outparams
