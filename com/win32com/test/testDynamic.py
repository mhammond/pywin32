# Test dynamic policy, and running object table.

import pythoncom
import pywintypes
import win32com.client.dynamic
import win32com.server.util
import win32com.test.util
import winerror
from win32com.server.exception import COMException

iid = pywintypes.IID("{b48969a0-784b-11d0-ae71-d23f56000000}")


class VeryPermissive:
    def _dynamic_(self, name, lcid, wFlags, args):
        if wFlags & pythoncom.DISPATCH_METHOD:
            return getattr(self, name)(*args)

        if wFlags & pythoncom.DISPATCH_PROPERTYGET:
            try:
                # to avoid problems with byref param handling, tuple results are converted to lists.
                ret = self.__dict__[name]
                if isinstance(ret, tuple):
                    ret = list(ret)
                return ret
            except KeyError:  # Probably a method request.
                raise COMException(scode=winerror.DISP_E_MEMBERNOTFOUND)

        if wFlags & (
            pythoncom.DISPATCH_PROPERTYPUT | pythoncom.DISPATCH_PROPERTYPUTREF
        ):
            setattr(self, name, args[0])
            return

        raise COMException(scode=winerror.E_INVALIDARG, desc="invalid wFlags")

    def write(self, *args):
        if len(args) == 0:
            raise COMException(
                scode=winerror.DISP_E_BADPARAMCOUNT
            )  # Probably call as PROPGET.

        for arg in args[:-1]:
            print(arg, end=" ")
        print(args[-1])


class NoMembers:
    _public_methods_ = []


class TestPropertyErrors(win32com.test.util.TestCase):
    def test_vardesc_read_error(self):
        # stdole's Font dispinterface declares its properties as VARDESC
        stdole = pythoncom.LoadRegTypeLib(
            "{00020430-0000-0000-C000-000000000046}", 2, 0, 0
        )
        typeinfo = stdole.GetTypeInfoOfGuid("{BEF6E003-A874-101A-8BBA-00AA00300CAB}")
        # The server implements none of them, so reads fail with DISP_E_MEMBERNOTFOUND
        client = win32com.client.dynamic.Dispatch(
            win32com.server.util.wrap(NoMembers()), typeinfo=typeinfo
        )
        # The second read checks that the first didn't cache "Name" as a method
        for _ in range(2):
            with self.assertRaises(pythoncom.com_error) as cm:
                client.Name
            self.assertEqual(cm.exception.hresult, winerror.DISP_E_MEMBERNOTFOUND)
        self.assertEqual(
            client._olerepr_.propMap["Name"].desc.desckind,
            pythoncom.DESCKIND_VARDESC,
        )


def Test():
    import win32com.server.policy
    import win32com.server.util

    #       import win32dbg;win32dbg.brk()
    ob = win32com.server.util.wrap(
        VeryPermissive(), usePolicy=win32com.server.policy.DynamicPolicy
    )
    try:
        handle = pythoncom.RegisterActiveObject(ob, iid, 0)
    except pythoncom.com_error as details:
        print("Warning - could not register the object in the ROT:", details)
        handle = None
    try:
        import win32com.client.dynamic

        client = win32com.client.dynamic.Dispatch(iid)
        client.ANewAttr = "Hello"
        assert client.ANewAttr == "Hello", "Could not set dynamic property"

        v = ["Hello", "From", "Python", 1.4]
        client.TestSequence = v
        assert v == list(client.TestSequence), (
            f"Dynamic sequences not working! {v!r}/{client.testSequence!r}"
        )

        client.write("This", "output", "has", "come", "via", "testDynamic.py")
        # Check our new "_FlagAsMethod" works (kinda!)
        client._FlagAsMethod("NotReallyAMethod")
        assert callable(client.NotReallyAMethod), "Method I flagged as callable isn't!"

        client = None
    finally:
        if handle is not None:
            pythoncom.RevokeActiveObject(handle)
    print("Test worked!")


if __name__ == "__main__":
    Test()
