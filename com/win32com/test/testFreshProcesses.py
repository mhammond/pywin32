"""Uses a COM client in fresh processes, as the crashes this guards against are intermittent.

Those crashes (exit code 0xC0000005 with no output) came from objects we allocate ourselves,
which PyPy doesn't support (pypy/pypy#5822, worked around in PyWinTypes.h).
The few fresh processes the other tests start could miss them.
"""

from __future__ import annotations

import collections
import faulthandler
import subprocess
import sys
import unittest

# Nothing from pywin32 is imported at module level: the child imports it as its first step.

RUNS = 30
STEPS = ("import", "Dispatch", "Add", "Item", "exit")
CHILD_ARG = "--child"


def step(name: str) -> None:
    print(name, file=sys.stderr, flush=True)


def use_com_client() -> None:
    faulthandler.enable()
    step("import")
    import win32com.client

    step("Dispatch")
    d = win32com.client.Dispatch("Scripting.Dictionary")
    step("Add")
    d.Add("key", "value")
    step("Item")
    assert d.Item("key") == "value"
    step("exit")


class FreshProcessesTest(unittest.TestCase):
    def testComClient(self) -> None:
        results = [
            subprocess.run(
                [sys.executable, __file__, CHILD_ARG], capture_output=True, text=True
            )
            for _ in range(RUNS)
        ]
        failures = [r for r in results if r.returncode]
        if not failures:
            return
        last_steps = collections.Counter(
            next(
                (line for line in reversed(r.stderr.splitlines()) if line in STEPS),
                None,
            )
            for r in failures
        )
        details = "".join(
            f"\n--- exit code 0x{r.returncode & 0xFFFFFFFF:08X}\n{r.stdout}{r.stderr}"
            for r in failures[:3]
        )
        self.fail(
            f"{len(failures)}/{len(results)} runs failed, "
            + f"by last step reached: {dict(last_steps)}{details}"
        )


if __name__ == "__main__":
    if sys.argv[1:] == [CHILD_ARG]:
        use_com_client()
    else:
        import win32com.test.util

        win32com.test.util.testmain()
