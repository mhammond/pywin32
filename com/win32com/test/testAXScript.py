# Test AXScripting the best we can in an automated fashion...
import os
import subprocess
import sys
import tempfile

import win32api
import win32com.axscript
import win32com.axscript.client
import win32com.test.util

verbose = "-v" in sys.argv

HTA = """\
<html><head><meta charset="utf-8"><script language="Python">
import io

def log(text):
    with io.open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(str(text) + "\\n")

def Named_OnClick():
    log("named")

def InForm_OnClick():
    log("form named")

def run():
    try:
        for name in "Named", "InForm", "Inline", "ScriptFor", "Cancelled":
            document.getElementById(name).click()
        # Only the handler which returned False prevented the default action.
        log(document.getElementById("Inline").checked and not document.getElementById("Cancelled").checked)
    finally:
        window.close()
</script></head><body language="Python" onload="run()">
<button id="Named"></button>
<form name="Form"><input type="button" name="InForm" id="InForm"></form>
<input type="checkbox" id="Inline" language="Python" onclick="log('inline')">
<button id="ScriptFor"></button>
<script for="ScriptFor" event="onclick" language="Python">
    log("script for")
</script>
<input type="checkbox" id="Cancelled" language="Python" onclick="log('cancelled'); return False">
</body></html>
"""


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
        with tempfile.TemporaryDirectory() as directory:
            log = os.path.join(directory, "log.txt")
            file = os.path.join(directory, "test.hta")
            with open(file, "w", encoding="utf-8") as f:
                f.write(HTA.replace("LOG_FILE", repr(log)))
            subprocess.run(["mshta.exe", file], timeout=60, check=True)
            with open(log, encoding="utf-8") as f:
                got = f.read().splitlines()
        self.assertEqual(
            got, ["named", "form named", "inline", "script for", "cancelled", "True"]
        )


if __name__ == "__main__":
    win32com.test.util.testmain()
