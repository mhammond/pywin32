import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pythoncom
import winerror
from win32com.client import Dispatch
from win32com.client.gencache import EnsureDispatch
from win32com.test import pippo_server


class UnregisterTypelibTester(unittest.TestCase):
    def setUp(self):
        def start(patcher):
            self.addCleanup(patcher.stop)
            return patcher.start()

        self.is_file = start(patch.object(Path, "is_file", return_value=False))
        self.load = start(patch.object(pythoncom, "LoadTypeLib"))
        self.unregister = start(patch.object(pythoncom, "UnRegisterTypeLib"))
        self.command = start(patch("win32com.server.register.UseCommandLine"))
        start(patch.object(pippo_server, "BuildTypelib", side_effect=AssertionError))

    def testSyskind(self):
        tlb = Path(pippo_server.__file__).absolute().with_name("pippo.tlb")
        k = pippo_server.CPippo
        for present, syskind in (
            (True, 3),
            (True, pythoncom.SYS_WIN32),
            (False, pythoncom.SYS_WIN32),
        ):
            with self.subTest(present=present, syskind=syskind):
                self.load.reset_mock()
                self.unregister.reset_mock()
                self.is_file.return_value = present
                self.load.return_value.GetLibAttr.return_value = (None, 0, syskind)
                pippo_server.UnregisterTypelib()
                if present:
                    self.load.assert_called_once_with(str(tlb))
                else:
                    self.load.assert_not_called()
                self.unregister.assert_called_once_with(
                    k._typelib_guid_, *k._typelib_version_, 0, syskind
                )

    def testRegistryAccess(self):
        self.unregister.side_effect = pythoncom.error(
            winerror.TYPE_E_REGISTRYACCESS, "", None, None
        )
        pippo_server.main(["--unregister"])
        self.unregister.assert_called_once()
        self.command.assert_called_once_with(pippo_server.CPippo)

    def testOtherError(self):
        error = pythoncom.error(winerror.E_FAIL, "", None, None)
        self.unregister.side_effect = error
        with self.assertRaises(pythoncom.error) as cm:
            pippo_server.UnregisterTypelib()
        self.assertIs(cm.exception, error)

    def testLoadError(self):
        self.is_file.return_value = True
        self.load.side_effect = pythoncom.error(
            winerror.TYPE_E_REGISTRYACCESS, "", None, None
        )
        with self.assertRaises(pythoncom.error):
            pippo_server.UnregisterTypelib()
        self.unregister.assert_not_called()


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
