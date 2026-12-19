import os
import tempfile
import time
import unittest

import pythoncom
import win32api
import win32event
from pywin32_testutil import testmain
from win32com.bits import bits
from win32com.server.util import wrap

POLL_INTERVAL = 200  # ms
TIMEOUT = 60  # seconds

FAVICON_URL = "https://www.python.org/favicon.ico"
MISSING_URL = "https://www.python.org/missing-favicon.ico"

job_name = "bits-pywin32-test"
states = {
    val: (name[13:])
    for name, val in vars(bits).items()
    if name.startswith("BG_JOB_STATE_")
}


def describe_error(err):
    ctx, hresult = err.GetError()
    try:
        hresult_msg = win32api.FormatMessage(hresult)
    except win32api.error:
        hresult_msg = ""
    return f"Context=0x{ctx:x}, hresult=0x{hresult:x} ({hresult_msg})"


class BackgroundJobCallback:
    _com_interfaces_ = [bits.IID_IBackgroundCopyCallback]
    _public_methods_ = ["JobTransferred", "JobError", "JobModification"]

    def __init__(self):
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)
        self.transferred = False
        self.failed_urls = []
        self.transient_error = None

    def JobTransferred(self, job):
        job.Complete()
        self.transferred = True
        win32event.SetEvent(self.stop_event)  # exit msg pump

    def JobError(self, job, error):
        f = error.GetFile()
        self.failed_urls.append(f.GetRemoteName())
        print("Job Error", f.GetRemoteName(), describe_error(error))
        if f.GetRemoteName() == MISSING_URL:
            # Change to point to the correct file
            f2 = f.QueryInterface(bits.IID_IBackgroundCopyFile2)
            f2.SetRemoteName(FAVICON_URL)
            job.Resume()
        else:
            win32event.SetEvent(self.stop_event)

    def JobModification(self, job, reserved):
        state = job.GetState()
        print("Job Modification", job.GetDisplayName(), states.get(state))
        # Need to catch TRANSIENT_ERROR here, as JobError doesn't get
        # called (apparently) when the error is transient.
        if state == bits.BG_JOB_STATE_TRANSIENT_ERROR:
            self.transient_error = describe_error(job.GetError())
            win32event.SetEvent(self.stop_event)


class TestDownload(unittest.TestCase):
    def wait_for(self, callback):
        """Pump messages, which deliver the notifications, until `callback` is done or `TIMEOUT`"""
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            rc = win32event.MsgWaitForMultipleObjects(
                (callback.stop_event,), 0, POLL_INTERVAL, win32event.QS_ALLEVENTS
            )
            if rc == win32event.WAIT_OBJECT_0:
                return
            if rc == win32event.WAIT_OBJECT_0 + 1 and pythoncom.PumpWaitingMessages():
                return  # wm_quit

    def test_fix_failing_file(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        callback = BackgroundJobCallback()

        bcm = pythoncom.CoCreateInstance(
            bits.CLSID_BackgroundCopyManager,
            None,
            pythoncom.CLSCTX_LOCAL_SERVER,
            bits.IID_IBackgroundCopyManager,
        )
        job = bcm.CreateJob(job_name, bits.BG_JOB_TYPE_DOWNLOAD)
        # Windows keeps unfinished jobs for months, and completed ones can't be cancelled
        self.addCleanup(lambda: callback.transferred or job.Cancel())

        job.SetNotifyInterface(wrap(callback))
        job.SetNotifyFlags(
            bits.BG_NOTIFY_JOB_TRANSFERRED
            | bits.BG_NOTIFY_JOB_ERROR
            | bits.BG_NOTIFY_JOB_MODIFICATION
        )

        # The idea here is to intentionally make one of the files fail to be
        # downloaded. Then the JobError notification will be triggered, where
        # we do fix the failing file by calling SetRemoteName to a valid URL
        # and call Resume() on the job, making the job finish successfully.
        #
        # Note to self: A domain that cannot be resolved will cause
        # TRANSIENT_ERROR instead of ERROR, and the JobError notification will
        # not be triggered! This can bite you during testing depending on how
        # your DNS is configured. For example, if you use OpenDNS.org's DNS
        # servers, an invalid hostname will *always* be resolved (they
        # redirect you to a search page), so be careful when testing.
        files = {
            FAVICON_URL: os.path.join(temp_dir.name, "bits-favicon.ico"),
            MISSING_URL: os.path.join(temp_dir.name, "bits-missing-favicon.ico"),
        }
        for url, path in files.items():
            job.AddFile(url, path)
        self.assertEqual(
            {f.GetRemoteName(): f.GetLocalName() for f in job.EnumFiles()}, files
        )

        job.Resume()
        self.wait_for(callback)

        if callback.transient_error:
            # BITS would only retry after several minutes
            self.skipTest(f"No usable network: {callback.transient_error}")
        self.assertTrue(
            callback.transferred, f"Job state: {states.get(job.GetState())}"
        )
        self.assertEqual(callback.failed_urls, [MISSING_URL])
        for path in files.values():
            self.assertGreater(os.path.getsize(path), 0)


if __name__ == "__main__":
    testmain()
