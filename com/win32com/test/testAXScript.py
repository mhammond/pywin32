# Test AXScripting the best we can in an automated fashion...
import os
import subprocess
import sys
import tempfile

import win32api
import win32com.axscript.client
import win32com.test.util

verbose = "-v" in sys.argv


class AXScript(win32com.test.util.TestCase):
    def setUp(self):
        file = win32api.GetFullPathName(
            os.path.join(next(iter(win32com.axscript.client.__path__)), "pyscript.py")
        )

        self.verbose = verbose
        win32com.test.util.RegisterPythonServer(file, "python", verbose=self.verbose)

    def testHost(self):
        file = win32api.GetFullPathName(
            os.path.join(next(iter(win32com.axscript.__path__)), "test\\testHost.py")
        )
        cmd = f'{win32api.GetModuleFileName(0)} "{file}"'
        if verbose:
            print("Testing Python Scripting host")
        win32com.test.util.ExecuteShellCommand(cmd, self)

    def testCScript(self):
        file = win32api.GetFullPathName(
            os.path.join(
                next(iter(win32com.axscript.__path__)), "Demos\\Client\\wsh\\test.pys"
            )
        )
        cmd = 'cscript.exe "%s"' % (file)
        if verbose:
            print("Testing Windows Scripting host with Python script")
        win32com.test.util.ExecuteShellCommand(cmd, self)

    def testHTMLEvents(self):
        """Every way to handle the events of an HTML element, in an HTML Application"""
        file = os.path.join(os.path.dirname(__file__), "testHTMLEvents.hta")
        with tempfile.TemporaryDirectory() as directory:
            log = os.path.join(directory, "log.txt")
            # mshta's exit code isn't reliable, so we only look at what the page did.
            result = subprocess.run(
                ["mshta.exe", os.path.abspath(file)],
                env={**os.environ, "PYWIN32_TEST_LOG": log},
                timeout=60,
            )
            if not os.path.exists(log):
                self.skipTest(
                    f"mshta can't run HTML Applications (exit code {result.returncode})"
                )
            with open(log, encoding="utf-8") as f:
                got = f.read().splitlines()
        self.assertEqual(
            got,
            [
                "started",
                "named",
                "form named",
                "inline",
                "script for",
                "cancelled",
                "True",
            ],
        )


if __name__ == "__main__":
    win32com.test.util.testmain()
