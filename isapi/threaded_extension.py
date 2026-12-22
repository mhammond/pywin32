"""An ISAPI extension base class implemented using a thread-pool."""

# $Id$
from __future__ import annotations

import sys
import threading
import time
import traceback
from typing import TYPE_CHECKING, Final, Literal

import isapi.simple
from isapi import ExtensionError, isapicon
from pywintypes import OVERLAPPED
from win32event import INFINITE
from win32file import (
    CloseHandle,
    CreateIoCompletionPort,
    GetQueuedCompletionStatus,
    PostQueuedCompletionStatus,
)
from win32security import SetThreadToken

if TYPE_CHECKING:
    from _typeshed import Unused
    from isapi._typing import EXTENSION_CONTROL_BLOCK, HSE_VERSION_INFO

ISAPI_REQUEST: Final = 1
ISAPI_SHUTDOWN: Final = 2


class WorkerThread(threading.Thread):
    def __init__(self, extension: ThreadPoolExtension, io_req_port: int) -> None:
        self.running = False
        self.io_req_port = io_req_port
        self.extension = extension
        threading.Thread.__init__(
            self,
            # We wait 15 seconds for a thread to terminate, but if it fails to,
            # we don't want the process to hang at exit waiting for it...
            daemon=True,
        )

    def run(self) -> None:
        self.running = True
        while self.running:
            errCode, bytes, key, overlapped = GetQueuedCompletionStatus(
                self.io_req_port, INFINITE
            )
            if key == ISAPI_SHUTDOWN and overlapped is None:
                break

            # Let the parent extension handle the command.
            dispatcher = self.extension.dispatch_map.get(key)
            if dispatcher is None:
                raise RuntimeError(f"Bad request '{key}'")

            dispatcher(errCode, bytes, key, overlapped)

    def call_handler(self, cblock: EXTENSION_CONTROL_BLOCK) -> None:
        self.extension.Dispatch(cblock)


class ThreadPoolExtension(isapi.simple.SimpleExtension):
    """Base class for an ISAPI extension based around a thread-pool, using IO Completion Ports.

    Sub-classes can override `Dispatch` to implement a simple extension, or
    may leverage the CompletionPort to queue their own requests, and implement a
    fully asynch extension.
    """

    max_workers = 20
    worker_shutdown_wait = 15000
    """How long to wait for workers to quit, in milliseconds."""

    def __init__(self) -> None:
        self.workers: list[WorkerThread] = []
        self.dispatch_map = {
            ISAPI_REQUEST: self.DispatchConnection,
        }
        """Extensible dispatch map of completion key to function, for sub-classes
        that need to post their own requests to the completion port.

        Each of these functions is called with the result of
        `GetQueuedCompletionStatus` for our port.
        """

    def GetExtensionVersion(self, vi: HSE_VERSION_INFO | None) -> None:
        isapi.simple.SimpleExtension.GetExtensionVersion(self, vi)
        # As per Q192800, the CompletionPort should be created with the number
        # of processors, even if the number of worker threads is much larger.
        # Passing 0 means the system picks the number.
        # TODO: types-pywin32 doesn't accept None for existing
        self.io_req_port = CreateIoCompletionPort(-1, None, 0, 0)  # pyright: ignore[reportArgumentType]
        # start up the workers
        self.workers = []
        for i in range(self.max_workers):
            worker = WorkerThread(self, self.io_req_port)
            worker.start()
            self.workers.append(worker)

    def HttpExtensionProc(
        self, control_block: EXTENSION_CONTROL_BLOCK, /
    ) -> Literal[3]:
        overlapped = OVERLAPPED()
        overlapped.object = control_block
        PostQueuedCompletionStatus(self.io_req_port, 0, ISAPI_REQUEST, overlapped)
        return isapicon.HSE_STATUS_PENDING

    def TerminateExtension(self, status) -> None:
        for worker in self.workers:
            worker.running = False
        for worker in self.workers:
            PostQueuedCompletionStatus(self.io_req_port, 0, ISAPI_SHUTDOWN, None)
        # wait for them to terminate - pity we aren't using 'native' threads
        # as then we could do a smart wait - but now we need to poll....
        end_time = time.time() + self.worker_shutdown_wait / 1000
        alive = self.workers
        while alive:
            if time.time() > end_time:
                # xxx - might be nice to log something here.
                break
            time.sleep(0.2)
            alive = [w for w in alive if w.is_alive()]
        self.dispatch_map = {}  # break circles
        CloseHandle(self.io_req_port)

    def DispatchConnection(self, errCode, bytes, key, overlapped) -> None:
        """This is the one operation the base class supports - a simple
        Connection request.  We setup the thread-token, and dispatch to the
        sub-class's `Dispatch` method.
        """
        control_block: EXTENSION_CONTROL_BLOCK = overlapped.object
        # setup the correct user for this request
        hRequestToken = control_block.GetImpersonationToken()
        # TODO: types-pywin32 doesn't accept None for either parameter of SetThreadToken
        SetThreadToken(None, hRequestToken)  # pyright: ignore[reportArgumentType]
        try:
            try:
                self.Dispatch(control_block)
            except:
                self.HandleDispatchError(control_block)
        finally:
            # reset the security context
            SetThreadToken(None, None)  # pyright: ignore[reportArgumentType]

    def Dispatch(self, ecb: EXTENSION_CONTROL_BLOCK) -> Unused:
        """Overridden by the sub-class to handle connection requests.

        This class creates a thread-pool using a Windows completion port,
        and dispatches requests via this port.  Sub-classes can generally
        implement each connection request using blocking reads and writes, and
        the thread-pool will still provide decent response to the end user.

        The sub-class can set a max_workers attribute (default is 20).  Note
        that this generally does *not* mean 20 threads will all be concurrently
        running, via the magic of Windows completion ports.

        The return value is ignored.

        There is no default implementation - sub-classes must implement this.
        """
        raise NotImplementedError("sub-classes should override Dispatch")

    def HandleDispatchError(self, ecb: EXTENSION_CONTROL_BLOCK) -> None:
        """Handles errors in the Dispatch method.

        When a Dispatch method call fails, this method is called to handle
        the exception.  The default implementation formats the traceback
        in the browser.
        """
        ecb.HttpStatusCode = isapicon.HSE_STATUS_ERROR
        # control_block.LogData = "we failed!"
        exc_typ, exc_val, exc_tb = sys.exc_info()
        limit = None
        try:
            try:
                import html

                ecb.SendResponseHeaders(
                    "200 OK", "Content-type: text/html\r\n\r\n", False
                )
                print(file=ecb)
                print("<H3>Traceback (most recent call last):</H3>", file=ecb)
                list = traceback.format_tb(
                    exc_tb, limit
                ) + traceback.format_exception_only(exc_typ, exc_val)
                bold = list.pop()
                print(
                    "<PRE>{}<B>{}</B></PRE>".format(
                        html.escape("".join(list)),
                        html.escape(bold),
                    ),
                    file=ecb,
                )
            except ExtensionError:
                # The client disconnected without reading the error body -
                # it's probably not a real browser at the other end, ignore it.
                pass
            except:
                print("FAILED to render the error message!")
                traceback.print_exc()
                print("ORIGINAL extension error:")
                traceback.print_exception(exc_typ, exc_val, exc_tb)
        finally:
            # holding tracebacks in a local of a frame that may itself be
            # part of a traceback used to be evil and cause leaks!
            exc_tb = None
            ecb.DoneWithSession()
