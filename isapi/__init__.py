"""The Python ISAPI package."""

from __future__ import annotations


class ISAPIError(Exception):
    """Base class of the exceptions thrown by the DLL framework."""

    def __init__(
        self, errno: int, strerror: str | None = None, funcname: str | None = None
    ) -> None:
        # named attributes match OSError etc.
        self.errno = errno
        self.strerror = strerror
        self.funcname = funcname
        Exception.__init__(self, errno, strerror, funcname)

    def __str__(self) -> str:
        if self.strerror is None:
            try:
                import win32api

                self.strerror = win32api.FormatMessage(self.errno).strip()
            except:
                self.strerror = "no error message is available"
        # str() looks like a win32api error.
        return str((self.errno, self.strerror, self.funcname))


class FilterError(ISAPIError):
    pass


class ExtensionError(ISAPIError):
    pass


class InternalReloadException(Exception):
    """A little development aid - a filter or extension callback function can
    raise one of these exceptions, and the handler module will be reloaded.

    This means you can change your code without restarting IIS.

    If your HttpFilterProc or HttpExtensionProc functions raises this exception,
    the framework will not treat it as an error but instead will terminate your
    filter/extension, reload its module, re-initialize the instance, and re-issue
    the request.  The GetFilterVersion/GetExtensionVersion function is called with
    None as the first arg.  The return code from the terminate function is ignored.

    The framework only reloads your module - if you have libraries you
    depend on and also want reloaded, you must arrange for this yourself.
    One way of doing this would be to special case the import of these
    modules.  Eg::

        import importlib

        try:
            # module already imported - reload it
            my_module = importlib.reload(my_module)
        except NameError:
            # first time around - import it.
            import my_module

    When your module is imported for the first time, the NameError will
    be raised, and the module imported.  When the ISAPI framework reloads
    your module, the existing module will avoid the NameError, and allow
    you to reload that module.

    See `samples/advanced.py` for an example of when to raise this exception.
    """
