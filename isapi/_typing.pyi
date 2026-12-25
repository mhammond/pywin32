"""Types of the objects `PyISAPI_loader.dll` passes to extensions and filters.

This module does not exist at runtime, only import it under `if TYPE_CHECKING:`.
The classes can't be imported from anywhere at runtime, nor instantiated from Python.
"""

# Keep in sync with src/PyExtensionObjects.cpp and src/PyFilterObjects.cpp

from collections.abc import Callable
from typing import (
    Any,
    Generic,
    Literal,
    NoReturn,
    TypeVar,
    final,
    overload,
    type_check_only,
)

from _typeshed import Unused
from typing_extensions import TypeAlias

_T = TypeVar("_T")
_FilterContextT = TypeVar("_FilterContextT")

# Any variable prefixed with "UNICODE_" is returned as str, all others as bytes.
# A prefix can't be expressed in the type system, so this lists known names.
_UnicodeServerVariable: TypeAlias = Literal[
    "UNICODE_APPL_MD_PATH",
    "UNICODE_APPL_PHYSICAL_PATH",
    "UNICODE_AUTH_USER",
    "UNICODE_LOGON_USER",
    "UNICODE_PATH_INFO",
    "UNICODE_PATH_TRANSLATED",
    "UNICODE_REMOTE_USER",
    "UNICODE_SCRIPT_NAME",
    "UNICODE_SERVER_NAME",
    "UNICODE_UNMAPPED_REMOTE_USER",
    "UNICODE_URL",
]

@final
@type_check_only
class HSE_VERSION_INFO:
    @property
    def ExtensionDesc(self) -> bytes: ...
    @ExtensionDesc.setter
    def ExtensionDesc(self, value: str | bytes, /) -> None: ...

@final
@type_check_only
class EXTENSION_CONTROL_BLOCK:
    @property
    def Version(self) -> int: ...
    @property
    def TotalBytes(self) -> int: ...
    @property
    def AvailableBytes(self) -> int: ...
    HttpStatusCode: int
    @property
    def Method(self) -> bytes: ...
    @property
    def ConnID(self) -> int: ...
    @property
    def QueryString(self) -> bytes: ...
    @property
    def PathInfo(self) -> bytes: ...
    @property
    def PathTranslated(self) -> bytes: ...
    @property
    def AvailableData(self) -> bytes: ...
    @property
    def ContentType(self) -> bytes: ...
    @property
    def LogData(self) -> NoReturn:
        """Can only be set, reading it raises `AttributeError`."""
    @LogData.setter
    def LogData(self, value: str | bytes, /) -> None: ...
    def WriteClient(self, data: str | bytes, reserved: int = 0, /) -> int: ...
    def write(self, data: str | bytes, reserved: int = 0, /) -> int: ...
    @overload
    def GetServerVariable(self, variable: _UnicodeServerVariable, /) -> str:
        """Get a server variable, as str if its name starts with "UNICODE_", otherwise as bytes.

        If the variable can't be fetched, returns `default` when given,
        otherwise raises `isapi.ExtensionError`.
        """
    @overload
    def GetServerVariable(
        self, variable: _UnicodeServerVariable, default: _T, /
    ) -> str | _T: ...
    # The `Any` is for "UNICODE_" variables not listed in _UnicodeServerVariable
    @overload
    def GetServerVariable(
        self, variable: str | _UnicodeServerVariable, /
    ) -> bytes | Any: ...
    @overload
    def GetServerVariable(
        self, variable: str | _UnicodeServerVariable, default: _T, /
    ) -> bytes | _T | Any: ...
    # The default is computed at runtime, it can't be written as a literal
    def ReadClient(self, nbytes: int = ..., /) -> bytes:
        """Read `nbytes` of the request's body.

        Defaults to `TotalBytes - AvailableBytes`: all that is not in `AvailableData`.
        """
    def SendResponseHeaders(
        self, reply: str | bytes, headers: str | bytes, keepAlive: int = False, /
    ) -> None: ...
    def SetFlushFlag(self, flag: int, /) -> None: ...
    def TransmitFile(
        self,
        callback: Callable[[EXTENSION_CONTROL_BLOCK, _T, int, int], Unused],
        param: _T,
        hFile: int,
        statusCode: str,
        BytesToWrite: int,
        Offset: int,
        head: str | bytes | None,
        tail: str | bytes | None,
        flags: int,
        /,
    ) -> None:
        """Send a file asynchronously.

        `callback` receives a control block, `param`, the number of bytes sent and an error code.
        """

    def MapURLToPath(self, url: str, /) -> bytes: ...
    def DoneWithSession(self, status: int = 1, /) -> None: ...
    def close(self, status: int = 1, /) -> None: ...
    def Redirect(self, url: str, /) -> None: ...
    def IsKeepAlive(self) -> int:
        """Only checks the HTTP_CONNECTION header for "keep-alive", prefer `IsKeepConn`."""
    def GetAnonymousToken(self, metabase_path: str | bytes, /) -> int: ...
    def GetImpersonationToken(self) -> int: ...
    def IsKeepConn(self) -> bool: ...
    def ExecURL(
        self,
        url: str | None,
        method: str | None,
        clientHeaders: str | None,
        info: None,
        entity: None,
        flags: int,
        /,
    ) -> None: ...
    def GetExecURLStatus(self) -> tuple[int, int, int]:
        """Get the HTTP status code, HTTP sub-status and Win32 error of the last `ExecURL`."""
    @overload
    def IOCompletion(
        self,
        func: Callable[[EXTENSION_CONTROL_BLOCK, None, int, int], Unused],
        arg: None = None,
        /,
    ) -> None:
        """Set the callback for asynchronous I/O operations, replacing any previous one.

        `func` receives a control block, `arg`, the number of bytes of the last I/O
        and an error code. If it raises, the session is ended with `HSE_STATUS_ERROR`.
        """
    @overload
    def IOCompletion(
        self,
        func: Callable[[EXTENSION_CONTROL_BLOCK, _T, int, int], Unused],
        arg: _T,
        /,
    ) -> None: ...
    def ReportUnhealthy(self, reason: str | None = None, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_VERSION:
    @property
    def ServerFilterVersion(self) -> int: ...
    FilterVersion: int
    Flags: int
    @property
    def FilterDesc(self) -> bytes: ...
    @FilterDesc.setter
    def FilterDesc(self, value: str | bytes, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_CONTEXT(Generic[_FilterContextT]):
    """The type argument is the type of `FilterContext`, include None as it is the initial value.

    For example `HTTP_FILTER_CONTEXT[int | None]`.
    """

    @property
    def Revision(self) -> int: ...
    @property
    def fIsSecurePort(self) -> int: ...
    @property
    def NotificationType(self) -> int: ...
    FilterContext: _FilterContextT
    """Any object you wish to associate with the connection, initially None."""
    # Not a union, because the classes don't exist at runtime to narrow it with isinstance
    def GetData(self) -> Any:
        """Get the data passed to `HttpFilterProc`.

        Annotate the result based on `NotificationType`:

        - `SF_NOTIFY_URL_MAP`: `HTTP_FILTER_URL_MAP`
        - `SF_NOTIFY_PREPROC_HEADERS`: `HTTP_FILTER_PREPROC_HEADERS`
        - `SF_NOTIFY_LOG`: `HTTP_FILTER_LOG`
        - `SF_NOTIFY_SEND_RAW_DATA`, `SF_NOTIFY_READ_RAW_DATA`: `HTTP_FILTER_RAW_DATA`
        - `SF_NOTIFY_AUTHENTICATION`: `HTTP_FILTER_AUTHENT`

        Raises `ValueError` for any other notification type.
        """
    # The `Any` is for "UNICODE_" variables not listed in _UnicodeServerVariable
    @overload
    def GetServerVariable(self, variable: _UnicodeServerVariable, /) -> str:
        """Get a server variable, as str if its name starts with "UNICODE_", otherwise as bytes.

        If the variable can't be fetched, returns `default` when given,
        otherwise raises `isapi.FilterError`.
        """
    @overload
    def GetServerVariable(
        self, variable: _UnicodeServerVariable, default: _T, /
    ) -> str | _T: ...
    @overload
    def GetServerVariable(self, variable: str, /) -> bytes | Any: ...
    @overload
    def GetServerVariable(self, variable: str, default: _T, /) -> bytes | _T | Any: ...
    def WriteClient(self, data: str | bytes, reserved: int = 0, /) -> None: ...
    def write(self, data: str | bytes, reserved: int = 0, /) -> None: ...
    def AddResponseHeaders(self, data: str, reserved: int = 0, /) -> None: ...
    def SendResponseHeader(self, status: str | None, header: str | None, /) -> None: ...
    def DisableNotifications(self, flags: int, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_URL_MAP:
    @property
    def URL(self) -> bytes: ...
    PhysicalPath: bytes

@final
@type_check_only
class HTTP_FILTER_PREPROC_HEADERS:
    @overload
    def GetHeader(self, header: str, /) -> bytes: ...
    @overload
    def GetHeader(self, header: str, default: _T, /) -> bytes | _T: ...
    def SetHeader(self, name: str, val: str, /) -> None: ...
    def AddHeader(self, name: str, val: str, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_RAW_DATA:
    @property
    def InData(self) -> bytes | None: ...
    @InData.setter
    def InData(self, value: bytes, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_AUTHENT:
    @property
    def User(self) -> bytes | None: ...
    @User.setter
    def User(self, value: bytes, /) -> None: ...
    @property
    def Password(self) -> bytes | None: ...
    @Password.setter
    def Password(self, value: bytes, /) -> None: ...

@final
@type_check_only
class HTTP_FILTER_LOG:
    ClientHostName: bytes
    ClientUserName: bytes
    ServerName: bytes
    Operation: bytes
    Target: bytes
    Parameters: bytes
    HttpStatus: int
    Win32Status: int
