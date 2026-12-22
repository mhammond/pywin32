"""Simple base-classes for extensions and filters.

None of the filter and extension functions are considered 'optional' by the
framework.  These base-classes provide simple implementations for the
Initialize and Terminate functions, allowing you to omit them,

It is not necessary to use these base-classes - but if you don't, you
must ensure each of the required methods are implemented.
"""

from __future__ import annotations

from abc import abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from isapi._typing import (
        EXTENSION_CONTROL_BLOCK,
        HSE_VERSION_INFO,
        HTTP_FILTER_CONTEXT,
        HTTP_FILTER_VERSION,
    )


class SimpleExtension:
    """Base class for a simple ISAPI extension"""

    def GetExtensionVersion(self, vi: HSE_VERSION_INFO | None) -> None:
        """Called by the ISAPI framework to get the extension version

        The default implementation uses the classes docstring to
        set the extension description.

        `vi` is None when we are reloaded, see `isapi.InternalReloadException`.
        """
        if vi is not None:
            vi.ExtensionDesc = self.__doc__ or ""

    @abstractmethod
    def HttpExtensionProc(self, control_block: EXTENSION_CONTROL_BLOCK, /) -> int:
        """Called by the ISAPI framework for each extension request.

        sub-classes must provide an implementation for this method.
        """
        raise NotImplementedError("sub-classes should override HttpExtensionProc")

    def TerminateExtension(self, status: int) -> None:
        """Called by the ISAPI framework as the extension terminates."""
        pass


class SimpleFilter:
    """Base class for a a simple ISAPI filter"""

    filter_flags: int | None = None

    def GetFilterVersion(self, fv: HTTP_FILTER_VERSION | None) -> None:
        """Called by the ISAPI framework to get the extension version

        The default implementation uses the classes docstring to
        set the extension description, and uses the classes
        filter_flags attribute to set the ISAPI filter flags - you
        must specify filter_flags in your class.

        `fv` is None when we are reloaded, see `isapi.InternalReloadException`.
        """
        if self.filter_flags is None:
            raise RuntimeError("You must specify the filter flags")
        if fv is not None:
            fv.Flags = self.filter_flags
            fv.FilterDesc = self.__doc__ or ""

    @abstractmethod
    def HttpFilterProc(self, fc: HTTP_FILTER_CONTEXT[Any]) -> int | None:
        """Called by the ISAPI framework for each filter request.

        sub-classes must provide an implementation for this method.
        """
        raise NotImplementedError("sub-classes should override HttpExtensionProc")

    def TerminateFilter(self, status: int) -> None:
        """Called by the ISAPI framework as the filter terminates."""
        pass
