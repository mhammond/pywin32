"""pytest configuration, to run the same tests as `pywin32_testall`"""

from __future__ import annotations

import os

import pytest
import win32com
from pywin32_testutil import get_skip_reason

# Test the win32com of the source tree, but with the installed compiled extensions.
# com/win32com/test/testall.py does the same, but must itself be imported from the source tree.
win32com.__path__[0] = os.path.join(os.path.dirname(__file__), "com", "win32com")

from win32com.test.testall import unittest_modules

# Level 3 tests need Office or other non-free software
level_3_tests = [
    f"com/win32com/test/{name.partition(':')[0].lstrip('.')}.py"
    for name in unittest_modules[2]
]

# Paths are relative to this file
collect_ignore = [
    # COM server used by testPyComTest.py, has no tests of its own
    "com/win32com/servers/test_pycomtest.py",
    # Not skipped: PyCOMTest and PippoTest in testall.py run these, each in its own process
    "com/win32com/test/testPippo.py",
    "com/win32com/test/testPyComTest.py",
    *level_3_tests,
    # Scripts to run by hand, not tests
    "com/win32com/test/testADOEvents.py",
    "com/win32com/test/testDCOM.py",
    "com/win32com/test/testDynamic.py",
    "com/win32com/test/testGIT.py",
    "com/win32com/test/testGatewayAddresses.py",
    "com/win32com/test/testPersist.py",
]


def pytest_configure(config: pytest.Config) -> None:
    # A plain "test*.py" would also import scripts that do their work on import, some of them in demos.
    for pattern in (
        "win32com/test/test*.py",
        "win32com/test/*Semantics.py",
        "win32comext/shell/test/testShellItem.py",
    ):
        config.addinivalue_line("python_files", pattern)

    # The default mode puts `com` in `sys.path`. Processes started by `multiprocessing` inherit it,
    # and then import win32com from the source tree, which has no compiled extensions.
    config.option.importmode = "importlib"


def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> None:
    """Skip the tests that pywin32_testutil's own runner skips"""
    if call.excinfo is None:
        return
    reason = get_skip_reason(call.excinfo.value)
    if reason is not None:
        skipped = pytest.CallInfo.from_call(lambda: pytest.skip(reason), call.when)
        call.excinfo = skipped.excinfo
