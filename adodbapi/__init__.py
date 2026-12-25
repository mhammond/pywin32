"""adodbapi - A python DB API 2.0 (PEP 249) interface to Microsoft ADO

Copyright (C) 2002 Henrik Ekelund, version 2.1 by Vernon Cole
* https://sourceforge.net/projects/adodbapi
"""

from __future__ import annotations

import datetime
import time

# Re-exports to keep backward compatibility with existing code
from .adodbapi import (
    Connection as Connection,
    Cursor as Cursor,
    __version__,
    connect as connect,
    dateconverter,
)
from .apibase import (
    BINARY as BINARY,
    DATETIME as DATETIME,
    NUMBER as NUMBER,
    ROWID as ROWID,
    STRING as STRING,
    DatabaseError as DatabaseError,
    DataError as DataError,
    Error as Error,
    FetchFailedError as FetchFailedError,
    IntegrityError as IntegrityError,
    InterfaceError as InterfaceError,
    InternalError as InternalError,
    NotSupportedError as NotSupportedError,
    OperationalError as OperationalError,
    ProgrammingError as ProgrammingError,
    Warning as Warning,
    apilevel as apilevel,
    paramstyle as paramstyle,
    threadsafety as threadsafety,
)

version = "adodbapi v" + __version__


# -----------------------------------------------------------
# conversion functions mandated by PEP 249: https://peps.python.org/pep-0249/#type-objects-and-constructors
def Date(year, month, day) -> datetime.date | time.struct_time:
    """This function constructs an object holding a date value."""
    return dateconverter.Date(year, month, day)


def Time(hour, minute, second) -> datetime.time | time.struct_time:
    """This function constructs an object holding a time value."""
    return dateconverter.Time(hour, minute, second)


def Timestamp(
    year, month, day, hour, minute, second
) -> datetime.datetime | time.struct_time:
    """This function constructs an object holding a time stamp value."""
    return dateconverter.Timestamp(year, month, day, hour, minute, second)


def DateFromTicks(ticks) -> datetime.date | time.struct_time:
    """This function constructs an object holding a date value from the given ticks value
    (number of seconds since the epoch; see the documentation of the standard Python time module for details).
    """
    return Date(*time.gmtime(ticks)[:3])


def TimeFromTicks(ticks) -> datetime.time | time.struct_time:
    """This function constructs an object holding a time value from the given ticks value
    (number of seconds since the epoch; see the documentation of the standard Python time module for details).
    """
    return Time(*time.gmtime(ticks)[3:6])


def TimestampFromTicks(ticks) -> datetime.datetime | time.struct_time:
    """This function constructs an object holding a time stamp value from the given
    ticks value (number of seconds since the epoch;
    see the documentation of the standard Python time module for details)."""
    return Timestamp(*time.gmtime(ticks)[:6])


def Binary(aString) -> bytes:
    """This function constructs an object capable of holding a binary (long) string value."""
    return bytes(aString)
