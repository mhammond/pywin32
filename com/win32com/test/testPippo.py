import ctypes
import os
import sys
import unittest
import uuid

import pythoncom
import pywintypes
from win32com.client import Dispatch, gencache
from win32com.client.gencache import EnsureDispatch


class PippoTester(unittest.TestCase):
    def setUp(self):
        from win32com.test import pippo_server
        from win32com.test.util import RegisterPythonServer

        RegisterPythonServer(pippo_server.__file__, "Python.Test.Pippo")
        # create it.
        self.object = Dispatch("Python.Test.Pippo")

    def testLeaks(self):
        try:
            gtrc = sys.gettotalrefcount
        except AttributeError:
            print("Please run this with python_d for leak tests")
            gtrc = lambda: 0
        # note creating self.object() should have consumed our "one time" leaks
        self.object.Method1()
        start = gtrc()
        for i in range(1000):
            object = Dispatch("Python.Test.Pippo")
            object.Method1()
        object = None
        end = gtrc()
        if end - start > 5:
            self.fail("We lost %d references!" % (end - start,))

    def testVTableOutInterface(self):
        # makepy used to write interface IIDs in vtable definitions as strings,
        # breaking interface [out] args of vtable calls to the universal gateway.
        from win32com.test.pippo_server import CPippo

        mod = gencache.EnsureModule(CPippo._typelib_guid_, 0, *CPippo._typelib_version_)
        iid = pywintypes.IID(mod.NamesToIIDMap["IPippo"])
        # Like universal.RegisterInterfaces, as bForDemand modules are packages
        iface_mod = gencache.GetModuleForCLSID(iid)
        assert iface_mod is not None
        self.assertEqual(iface_mod.IPippo_vtables_[0][2][2][0][3], iid)  # Method1's arg

        # ctypes, because pywin32 has no client for IPippo's vtable:
        # its calls go through IDispatch::Invoke, bypassing the universal gateway.
        Release = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
        # Vtable slot 7: after IUnknown's 3 and IDispatch's 4 methods
        Method1 = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(7, "Method1")
        pippo, result = ctypes.c_void_p(), ctypes.c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(
            uuid.UUID(CPippo._reg_clsid_).bytes_le,
            None,
            pythoncom.CLSCTX_INPROC_SERVER,
            uuid.UUID(str(iid)).bytes_le,
            ctypes.byref(pippo),
        )
        self.addCleanup(Release, pippo)
        Method1(pippo, ctypes.byref(result))
        self.addCleanup(Release, result)
        # IPippo is dual, so also an IDispatch
        disp = pythoncom.ObjectFromAddress(result.value, pythoncom.IID_IDispatch)
        self.assertEqual(Dispatch(disp).Method2(123, 111), (123, 222))

    def testResults(self):
        rc, out1 = self.object.Method2(123, 111)
        self.assertEqual(rc, 123)
        self.assertEqual(out1, 222)

    def testPythonArrays(self):
        self._testArray([-3, -2, -1, 0, 1, 2, 3])
        self._testArray([-3.14, -2, -0.1, 0.0, 1.1, 2.5, 3])

    def testNumpyArrays(self):
        try:
            import numpy
        except ImportError:
            if "CI" in os.environ:
                # No reason to not have numpy installed for testing on CI
                raise
            self.skipTest("numpy module failed to import")
        self._testArray(numpy.array([-3, -2, -1, 0, 1, 2, 3]))
        self._testArray(numpy.array([-3.14, -2, -0.1, 0.0, 1.1, 2.5, 3]))

    def testByteArrays(self):
        self._testArray(b"abcdef")
        self._testArray(bytearray(b"abcdef"))

    def _testArray(self, inArray):
        outArray = self.object.Method3(inArray)
        self.assertEqual(list(outArray), list(inArray))

    def testLeaksGencache(self):
        try:
            gtrc = sys.gettotalrefcount
        except AttributeError:
            print("Please run this with python_d for leak tests")
            gtrc = lambda: 0
        # note creating self.object() should have consumed our "one time" leaks
        object = EnsureDispatch("Python.Test.Pippo")
        start = gtrc()
        for i in range(1000):
            object = EnsureDispatch("Python.Test.Pippo")
            object.Method1()
        object = None
        end = gtrc()
        if end - start > 10:
            self.fail("We lost %d references!" % (end - start,))


if __name__ == "__main__":
    unittest.main()
