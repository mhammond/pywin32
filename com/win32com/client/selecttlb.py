"""Utilities for selecting and enumerating the Type Libraries installed on the system"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pythoncom
import win32api
import win32con

if TYPE_CHECKING:
    from pywintypes import IIDType


def _ParseVersionNumber(value: str | int) -> int:
    """Parse one part of a type library version, as read from the registry.

    Registry version keys *should* be hex, see
    https://www.betaarchive.com/wiki/index.php?title=Microsoft_KB_Archive/816970
    Integers are returned unchanged, so already parsed values can go through here again.

    Raises ValueError when the value isn't hex (some type libraries register
    versions such as "CS2", see mhammond/pywin32#379).
    """
    if isinstance(value, int):
        return value
    return int(value, 16)


def ParseTypelibVersion(version: str) -> tuple[int, int]:
    """Parse a type library's "major.minor" registry key name into integers.

    A missing minor version is 0. Raises ValueError when either part isn't hex.
    """
    major, _, minor = version.partition(".")
    return _ParseVersionNumber(major), _ParseVersionNumber(minor or "0")


class TypelibSpec:
    def __init__(
        self,
        clsid: str | IIDType | None,
        lcid: int | str,
        major: str | int,
        minor: str | int,
        flags: int = 0,
    ):
        self.clsid = str(clsid)
        self.lcid = int(lcid)
        # We avoid assuming 'major' or 'minor' are integers - when
        # read from the registry there is some confusion about if
        # they are base 10 or base 16 (they *should* be base 16, but
        # how they are written is beyond our control.)
        # Use GetVersion() to get them as integers.
        self.major = major
        self.minor = minor
        self.dll: str | None = None
        self.desc: str | None = None
        self.ver_desc: str | None = None
        self.flags = flags

    # For the SelectList
    def __getitem__(self, item):
        if item == 0:
            return self.ver_desc
        raise IndexError("Can't index me!")

    def __lt__(self, other):
        me = (
            (self.ver_desc or "").lower(),
            (self.desc or "").lower(),
            self.major,
            self.minor,
        )
        them = (
            (other.ver_desc or "").lower(),
            (other.desc or "").lower(),
            other.major,
            other.minor,
        )
        return me < them

    def __eq__(self, other):
        return (
            (self.ver_desc or "").lower() == (other.ver_desc or "").lower()
            and (self.desc or "").lower() == (other.desc or "").lower()
            and self.major == other.major
            and self.minor == other.minor
        )

    def Resolve(self):
        if self.dll is None:
            return 0
        tlb = pythoncom.LoadTypeLib(self.dll)
        self.FromTypelib(tlb, None)
        return 1

    def GetVersion(self) -> tuple[int, int]:
        """Return the (major, minor) version as integers.

        Versions read from the registry are strings that should be hex. When they
        aren't, the version is read from the type library file itself (see Resolve()).
        Raises ValueError when neither works.
        """
        try:
            return _ParseVersionNumber(self.major), _ParseVersionNumber(self.minor)
        except ValueError:
            pass
        try:
            resolved = self.Resolve()
        except pythoncom.com_error:
            resolved = False
        if not resolved:
            raise ValueError(
                f"Can't determine the version of type library {self.clsid} "
                f"({self.ver_desc!r}): registered as {self.major!r}.{self.minor!r}"
            )
        # Resolve() read them from the type library itself, as integers
        return _ParseVersionNumber(self.major), _ParseVersionNumber(self.minor)

    def FromTypelib(self, typelib, dllName=None):
        la = typelib.GetLibAttr()
        self.clsid = str(la[0])
        self.lcid = la[1]
        self.major = la[3]
        self.minor = la[4]
        if dllName:
            self.dll = dllName


def EnumKeys(root):
    index = 0
    ret = []
    while 1:
        try:
            item = win32api.RegEnumKey(root, index)
        except win32api.error:
            break
        try:
            # Note this doesn't handle REG_EXPAND_SZ, but the implementation
            # here doesn't need to - that is handled as the data is read.
            val = win32api.RegQueryValue(root, item)
        except win32api.error:
            val = ""  # code using this assumes a string.

        ret.append((item, val))
        index += 1
    return ret


FLAG_RESTRICTED = 1
FLAG_CONTROL = 2
FLAG_HIDDEN = 4


def EnumTlbs(excludeFlags=0):
    """Return a list of TypelibSpec objects, one for each registered library."""
    key = win32api.RegOpenKey(win32con.HKEY_CLASSES_ROOT, "Typelib")
    iids = EnumKeys(key)
    results = []
    for iid, crap in iids:
        try:
            key2 = win32api.RegOpenKey(key, str(iid))
        except win32api.error:
            # A few good reasons for this, including "access denied".
            continue
        for version, tlbdesc in EnumKeys(key2):
            major_minor = version.split(".", 1)
            if len(major_minor) < 2:
                major_minor.append("0")
            # For some reason, this code used to assume the values were hex.
            # This seems to not be true - particularly for CDO 1.21
            # *sigh* - it appears there are no rules here at all, so when we need
            # to know the info, we must load the tlb by filename and request it.
            # The Resolve() method on the TypelibSpec does this.
            # For this reason, keep the version numbers as strings - that
            # way we can't be wrong!  Code that really needs an int should use
            # TypelibSpec.GetVersion().  FWIW, https://www.betaarchive.com/wiki/index.php?title=Microsoft_KB_Archive/816970
            # is pretty clear that they *should* be hex.
            major = major_minor[0]
            minor = major_minor[1]
            key3 = win32api.RegOpenKey(key2, str(version))
            try:
                # The "FLAGS" are at this point
                flags = int(win32api.RegQueryValue(key3, "FLAGS"))
            except (win32api.error, ValueError):
                flags = 0
            if flags & excludeFlags == 0:
                for lcid, crap in EnumKeys(key3):
                    try:
                        lcid = int(lcid)
                    except ValueError:  # not an LCID entry
                        continue
                    # Check for both "{lcid}\win32" and "{lcid}\win64" keys.
                    try:
                        key4 = win32api.RegOpenKey(key3, f"{lcid}\\win32")
                    except win32api.error:
                        try:
                            key4 = win32api.RegOpenKey(key3, f"{lcid}\\win64")
                        except win32api.error:
                            continue
                    try:
                        dll, typ = win32api.RegQueryValueEx(key4, None)
                        if typ == win32con.REG_EXPAND_SZ:
                            dll = win32api.ExpandEnvironmentStrings(dll)
                    except win32api.error:
                        dll = None
                    spec = TypelibSpec(iid, lcid, major, minor, flags)
                    spec.dll = dll
                    spec.desc = tlbdesc
                    spec.ver_desc = tlbdesc + " (" + version + ")"
                    results.append(spec)
    return results


def FindTlbsWithDescription(desc):
    """Find all installed type libraries with the specified description"""
    ret = []
    items = EnumTlbs()
    for item in items:
        if item.desc == desc:
            ret.append(item)
    return ret


def SelectTlb(title="Select Library", excludeFlags=0):
    """Display a list of all the type libraries, and select one.   Returns None if cancelled"""
    import pywin.dialogs.list

    items = []
    for item in EnumTlbs(excludeFlags):
        try:
            item.major, item.minor = item.GetVersion()
        except ValueError:
            # Neither a valid registered version nor a loadable file: makepy couldn't use it anyway.
            continue
        items.append(item)
    items.sort()
    rc = pywin.dialogs.list.SelectFromLists(title, items, ["Type Library"])
    if rc is None:
        return None
    return items[rc]


# Test code.
if __name__ == "__main__":
    print(SelectTlb().__dict__)
