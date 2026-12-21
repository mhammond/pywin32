"""Pytest configuration for every test folder. Ignores specific to parallel runs are in `.github/workflows/main.yml`."""

from pathlib import Path

import pytest
import win32com
from pywin32_testutil import get_skip_reason

# Same as com/win32com/test/testall.py: test the source tree's win32com, not the installed one.
# It has to be imported first, for `win32com.__path__` to keep the installed win32comext and its compiled extensions.
win32com.__path__[0] = str(Path(__file__).parent / "com" / "win32com")

# Keep below win32com.__path__ mutation: importing the installed win32com.test first makes pytest reject the source tree's tests.
from win32com.test.testall import unittest_modules

collect_ignore = [
    # Test runners, not tests
    "com/win32com/test/testall.py",
    # Needs database servers, which adodbapi_test.yaml sets up.
    # It names this file explicitly, which bypasses collect_ignore.
    # adodbapi CI test also run with --noconftest anyway
    "adodbapi/test/test_adodbapi_dbapi20.py",
    # Hangs on a "No such file" message box: Pythonwin opens sys.argv[0], which isn't a real file for the pytest command
    "pythonwin/pywin/test/test_pywin.py",
    # Level 3 tests, which need Office or other non-free software
    *(
        f"com/win32com/test/{name.lstrip('.').partition(':')[0]}.py"
        for name in unittest_modules[2]
    ),
    ###
    # Everything below need to be gradually fixed on sequential pytest runs
    # before even being able to test parallel runs
    ###
    # TODO: Fix these tests doing their work on import, which pytest does during collection
    "com/win32com/test/testPyComTest.py",  # Registers a server, and raises without the PyCOMTest dll
    "com/win32comext/bits/test/test_bits.py",  # Downloads files
    "com/win32comext/shell/test/testSHFileOperation.py",  # Moves files, and its test functions take a parameter
    "com/win32comext/taskscheduler/test",  # Creates real scheduled tasks
    # TODO: Fix these test functions taking parameters, which pytest looks up as fixtures
    "com/win32com/test/testDCOM.py",
    "com/win32com/test/testGIT.py",
    # TODO: Fix these win32com tests. Until then, pywin32_testall.py covers them
    # Can hang: testEnsureModuleFromMultipleProcesses never returned from its multiprocessing pool on CI
    "com/win32com/test/testmakepy.py",
    # cscript can't find the Python script engine when it's registered from a virtual environment
    "com/win32com/test/testAXScript.py",
    "com/win32com/test/testxslt.py",  # Also expects to run from its own folder
    # RegisterPythonServer runs win32api.GetModuleFileName(0). In a virtual environment, that's the base installation's Python, without pywin32
    "com/win32com/test/testDictionary.py",
    "com/win32com/test/testMarshal.py",
    "com/win32com/test/testPippo.py",
    "com/win32com/test/testServers.py",
    # Not in pywin32_testall.py either. Fails on import: win32com.shell.knownfolders doesn't exist, FOLDERID_Desktop is in shellcon
    "com/win32comext/shell/test/testShellItem.py",
    # TODO: Fix these Pythonwin tests. Until then, pywin32_testall.py covers them
    # Times out in virtual environments: Pythonwin.exe doesn't look for the Python dll in their base installation
    "pythonwin/pywin/test/test_exe.py",
]


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):
    """Skip on the same exceptions as `pywin32_testutil.TestResult`, which pytest doesn't use."""
    report = yield
    if report.failed and call.excinfo is not None:
        skip_reason = get_skip_reason(call.excinfo.value)
        if skip_reason is not None:
            report.outcome = "skipped"
            report.longrepr = (str(item.path), (item.location[1] or 0) + 1, skip_reason)
    return report
