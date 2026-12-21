"""Test win32job"""

import sys
import unittest

import win32con
import win32job
import win32process


class TestQueryInformationJobObject(unittest.TestCase):
    def create_suspended_process(self):
        # A suspended process can't exit or start a child, so the job's pids are stable.
        process, _thread, pid, _tid = win32process.CreateProcess(
            sys.executable,
            None,
            None,
            None,
            False,
            win32con.CREATE_SUSPENDED,
            None,
            None,
            win32process.STARTUPINFO(),
        )
        self.addCleanup(win32process.TerminateProcess, process, 0)
        return process, pid

    def test_basic_process_id_list(self) -> None:
        job = win32job.CreateJobObject(None, "")

        def query():
            return win32job.QueryInformationJobObject(
                job, win32job.JobObjectBasicProcessIdList
            )

        self.assertEqual(query(), ())

        expected = []
        for _ in range(3):
            process, pid = self.create_suspended_process()
            win32job.AssignProcessToJobObject(job, process)
            expected.append(pid)

        pids = query()
        self.assertIsInstance(pids, tuple)
        self.assertCountEqual(pids, expected)
        for pid in pids:
            self.assertIsInstance(pid, int)


if __name__ == "__main__":
    unittest.main()
