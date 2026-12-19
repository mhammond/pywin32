#
# Tests launching Pythonwin.exe and running a few tests inside
# (Most tests are done in Python started app in test_pywin.py etc.)
#

import os
import subprocess
import sys
import tempfile
import traceback
import unittest

import win32ui

user_interaction = False

_indebugger = "pywin.debugger" in sys.modules
file_abs = os.path.abspath(__file__)
src_dir = os.path.dirname(file_abs)
pythonwinexe_path = os.path.dirname(win32ui.__file__) + "\\Pythonwin.exe"


class TestPythonwinExe(unittest.TestCase):
    """Starts up Pythonwin.exe and runs exetestscript.py inside for a few tests"""

    def setUp(self):
        import site
        import sysconfig

        fh, self.tfn = tempfile.mkstemp(suffix=".testout.txt", prefix="pywintest-")
        os.close(fh)
        scriptpath = src_dir + "\\_exetestscript.py"
        cmd = [pythonwinexe_path, "/new", "/run", scriptpath, self.tfn]
        ##wd = src_dir
        ##wd = os.path.dirname(pythonwinexe_path)
        # Not the directory of sys.executable: in a virtual environment it doesn't have the Python DLL
        wd = sys.base_exec_prefix
        in_venv = sys.prefix != sys.base_prefix
        env = None
        if in_venv:
            # How a virtual environment's python.exe tells the base Python which environment to use
            env = {**os.environ, "__PYVENV_LAUNCHER__": sys.executable}
        usersite = site.getusersitepackages()
        if in_venv or (
            usersite in pythonwinexe_path and sys.exec_prefix not in pythonwinexe_path
        ):
            # Workaround for Pythonwin.exe to find PythonNN.dll from user
            # install or virtual environment w symlink. This works only when cwd
            # is set to the dir of the base python.exe / exec_prefix.

            # XXX Pythonwin.exe / Win32uiHostGlue.h could be improved to search
            # the Python DLL itself via registry when local / relative search fails.
            t = "t" if sysconfig.get_config_var("Py_GIL_DISABLED") else ""

            pydll = f"Python{sys.version_info.major}{sys.version_info.minor}{t}.dll"  # same for 32bit
            src = wd + os.sep + pydll
            dst = os.path.dirname(pythonwinexe_path) + os.sep + pydll
            if not os.path.isfile(dst):
                try:
                    self.assertTrue(os.path.isfile(src))
                    print(f"-- symlink {dst!r} -> {src!r}", file=sys.stderr)
                    os.symlink(src, dst)
                except (OSError, AssertionError) as e:
                    print(f"-- cannot make symlink {dst!r}: {e!r}", file=sys.stderr)
        print(f"-- Starting: {cmd!r} in {wd!r}", file=sys.stderr)
        self.p = subprocess.Popen(cmd, cwd=wd, env=env)

    def test_exe(self):
        print("-- Waiting --", file=sys.stderr)
        try:
            rc = self.p.wait(20)
        except subprocess.TimeoutExpired:
            traceback.print_exc()
            rc = "TIMEOUT"
        with open(self.tfn) as f:
            outs = f.read()
        self.assertEqual(rc, 0, f"{outs=}")
        self.assertIn("Success!", outs)
        print("-- test_exe Ok! --", file=sys.stderr)

    def tearDown(self):
        os.remove(self.tfn)
        print("-- removed '%s' --" % self.tfn, file=sys.stderr)


if __name__ == "__main__":
    if _indebugger:
        t = TestPythonwinExe("test_exe")
        t.debug()
        sys.exit()
    unittest.main()
