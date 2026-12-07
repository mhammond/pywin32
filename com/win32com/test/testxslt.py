import os
import sys
import tempfile
import unittest

import win32api
import win32com.axscript.client
import win32com.test.util

expected_output = "The jscript test worked.\nThe Python test worked"


@unittest.skipIf(
    sys.implementation.name == "pypy",
    "The Python scripting engine runs in-process, where pywin32 doesn't embed PyPy",
)
class XSLT(win32com.test.util.TestCase):
    def setUp(self):
        # testxslt.xsl calls a Python function through the Python scripting engine
        file = win32api.GetFullPathName(
            os.path.join(next(iter(win32com.axscript.client.__path__)), "pyscript.py")
        )
        win32com.test.util.RegisterPythonServer(file, "python")

    def testAll(self):
        output_name = tempfile.mktemp("-pycom-test")
        cmd = (
            "cscript //nologo testxslt.js doesnt_matter.xml testxslt.xsl " + output_name
        )
        win32com.test.util.ExecuteShellCommand(cmd, self)
        try:
            with open(output_name) as f:
                got = f.read()
        finally:
            try:
                os.unlink(output_name)
            except OSError:
                pass
        self.assertEqual(got, expected_output)


if __name__ == "__main__":
    unittest.main()
