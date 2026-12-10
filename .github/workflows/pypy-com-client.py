"""Uses a COM client in fresh processes, as the crashes it guards against are intermittent.

Those crashes (exit code 0xC0000005 with no output) came from objects we allocate ourselves,
which PyPy doesn't support (pypy/pypy#5822, worked around in PyWinTypes.h).
"""

from __future__ import annotations

import collections
import faulthandler
import subprocess
import sys

RUNS = 30
STEPS = ("import", "Dispatch", "Add", "Item", "exit")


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


def main() -> int:
    results = [
        subprocess.run(
            [sys.executable, __file__, "--child"], capture_output=True, text=True
        )
        for _ in range(RUNS)
    ]
    failures = [r for r in results if r.returncode]
    last_steps = collections.Counter(
        next((line for line in reversed(r.stderr.splitlines()) if line in STEPS), None)
        for r in failures
    )
    print(
        f"{len(failures)}/{len(results)} runs failed, by last step reached: {dict(last_steps)}"
    )
    for r in failures[:3]:
        print(f"--- exit code 0x{r.returncode & 0xFFFFFFFF:08X}\n{r.stdout}{r.stderr}")
    return bool(failures)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        use_com_client()
    else:
        sys.exit(main())
