# tests for win32gui
import array
import operator
import sys
import unittest

import pywintypes
import win32api
import win32con
import win32gui


class TestPyGetString(unittest.TestCase):
    def test_get_string(self):
        # test invalid addresses cause a ValueError rather than crash!
        self.assertRaises(ValueError, win32gui.PyGetString, 0)
        self.assertRaises(ValueError, win32gui.PyGetString, 1)
        self.assertRaises(ValueError, win32gui.PyGetString, 1, 1)


class TestPyGetMemory(unittest.TestCase):
    def test_ob(self):
        # Check the PyGetMemory result and a bytes string can be compared
        test_data = b"\0\1\2\3\4\5\6"
        c = array.array("b", test_data)
        addr, buflen = c.buffer_info()
        got = win32gui.PyGetMemory(addr, buflen)
        self.assertEqual(len(got), len(test_data))
        self.assertEqual(bytes(got), test_data)

    def test_memory_index(self):
        # Check we can index into the buffer object returned by PyGetMemory
        test_data = b"\0\1\2\3\4\5\6"
        c = array.array("b", test_data)
        addr, buflen = c.buffer_info()
        got = win32gui.PyGetMemory(addr, buflen)
        self.assertEqual(got[0], 0)

    def test_memory_slice(self):
        # Check we can slice the buffer object returned by PyGetMemory
        test_data = b"\0\1\2\3\4\5\6"
        c = array.array("b", test_data)
        addr, buflen = c.buffer_info()
        got = win32gui.PyGetMemory(addr, buflen)
        self.assertEqual(list(got[0:3]), [0, 1, 2])

    def test_real_view(self):
        # Do the PyGetMemory, then change the original memory, then ensure
        # the initial object we fetched sees the new value.
        test_data = b"\0\1\2\3\4\5\6"
        c = array.array("b", test_data)
        addr, buflen = c.buffer_info()
        got = win32gui.PyGetMemory(addr, buflen)
        self.assertEqual(got[0], 0)
        c[0] = 1
        self.assertEqual(got[0], 1)

    def test_memory_not_writable(self):
        # Check the buffer object fetched by PyGetMemory isn't writable.
        test_data = b"\0\1\2\3\4\5\6"
        c = array.array("b", test_data)
        addr, buflen = c.buffer_info()
        got = win32gui.PyGetMemory(addr, buflen)
        self.assertRaises(TypeError, operator.setitem, got, 0, 1)


class TestEnumWindowsFamily(unittest.TestCase):
    @classmethod
    def enum_callback_sle(cls, handle, data):
        win32api.SetLastError(126)
        return data

    @classmethod
    def enum_callback_exc(cls, handle, data):
        raise ValueError

    @classmethod
    def enum_callback(cls, handle, data):
        return data

    def setUp(self):
        self.default_data_set = (None, -1, 0, 1, True, False)
        if sys.version_info >= (3, 10):
            self.type_data_set = ("", (), {}, 2.718282)
        else:
            self.type_data_set = ("", (), {})
        hwnd = win32gui.CreateWindow(
            "STATIC", "test_win32gui", 0, 0, 0, 10, 10, 0, 0, 0, None
        )
        self.addCleanup(win32gui.DestroyWindow, hwnd)

    def test_enumwindows(self):
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(win32gui.EnumWindows(self.enum_callback_sle, data))
        for data in (0, False):
            win32api.SetLastError(126)
            self.assertIsNone(win32gui.EnumWindows(self.enum_callback, data))
        seen = []

        def stop_early_with_last_error(handle, extra):
            win32api.SetLastError(126)
            seen.append(handle)
            return False

        self.assertIsNone(win32gui.EnumWindows(stop_early_with_last_error, None))
        self.assertEqual(len(seen), 1)
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(win32gui.EnumWindows(self.enum_callback, data))
        for data in self.default_data_set:
            self.assertRaises(
                ValueError, win32gui.EnumWindows, self.enum_callback_exc, data
            )
        for func in (self.enum_callback, self.enum_callback_sle):
            for data in self.type_data_set:
                self.assertRaises(TypeError, win32gui.EnumWindows, func, data)

    def test_enumthreadwindows(self):
        # EnumThreadWindows only sees windows of the given thread, and pytest-run-parallel
        # runs this method, but not setUp, in other threads. So create the window here.
        hwnd = win32gui.CreateWindow(
            "STATIC", "test_win32gui", 0, 0, 0, 10, 10, 0, 0, 0, None
        )
        try:
            self._check_enumthreadwindows(win32api.GetCurrentThreadId())
        finally:
            win32gui.DestroyWindow(hwnd)

    def _check_enumthreadwindows(self, tid):
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(
                win32gui.EnumThreadWindows(tid, self.enum_callback_sle, data)
            )
        for data in (0, False):
            win32api.SetLastError(126)
            self.assertIsNone(win32gui.EnumThreadWindows(tid, self.enum_callback, data))
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(win32gui.EnumThreadWindows(tid, self.enum_callback, data))
        for data in self.default_data_set:
            self.assertRaises(
                ValueError,
                win32gui.EnumThreadWindows,
                tid,
                self.enum_callback_exc,
                data,
            )
        for func in (self.enum_callback, self.enum_callback_sle):
            for data in self.type_data_set:
                self.assertRaises(
                    TypeError, win32gui.EnumThreadWindows, tid, func, data
                )

    def test_enumchildwindows(self):
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(win32gui.EnumChildWindows(None, self.enum_callback, data))
        for data in self.default_data_set:
            self.assertIsNone(
                win32gui.EnumChildWindows(None, self.enum_callback_sle, data)
            )
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertRaises(
                ValueError,
                win32gui.EnumChildWindows,
                None,
                self.enum_callback_exc,
                data,
            )
        for func in (self.enum_callback, self.enum_callback_sle):
            for data in self.type_data_set:
                self.assertRaises(
                    TypeError, win32gui.EnumChildWindows, None, func, data
                )

    def test_enumdesktopwindows(self):
        win32api.SetLastError(0)
        desktop = None
        for data in self.default_data_set:
            self.assertIsNone(
                win32gui.EnumDesktopWindows(desktop, self.enum_callback_sle, data)
            )
        for data in (0, False):
            win32api.SetLastError(126)
            self.assertIsNone(
                win32gui.EnumDesktopWindows(desktop, self.enum_callback, data)
            )
        win32api.SetLastError(0)
        for data in self.default_data_set:
            self.assertIsNone(
                win32gui.EnumDesktopWindows(desktop, self.enum_callback, data)
            )
        for data in self.default_data_set:
            self.assertRaises(
                ValueError,
                win32gui.EnumDesktopWindows,
                desktop,
                self.enum_callback_exc,
                data,
            )
        desktops = (0, None)
        for desktop in desktops:
            for data in self.default_data_set:
                self.assertRaises(
                    ValueError,
                    win32gui.EnumDesktopWindows,
                    desktop,
                    self.enum_callback_exc,
                    data,
                )
        for func in (self.enum_callback, self.enum_callback_sle):
            for data in self.type_data_set:
                self.assertRaises(TypeError, win32gui.EnumDesktopWindows, 0, func, data)
        # Invalid desktop handle must still raise a Win32 API error.
        self.assertRaises(
            pywintypes.error,
            win32gui.EnumDesktopWindows,
            1,
            self.enum_callback,
            True,
        )


class TestWindowProperties(unittest.TestCase):
    def setUp(self):
        self.class_functions = (
            win32gui.GetClassName,
            win32gui.RealGetWindowClass,
        )

    def test_classname(self):
        for func in self.class_functions:
            self.assertRaises(pywintypes.error, func, 0)
        wnd = win32gui.GetDesktopWindow()
        for func in self.class_functions:
            self.assertTrue(func(wnd))


class TestMessageFunctions(unittest.TestCase):
    # GetMessage and PeekMessage each return the API's status code alongside
    # the MSG tuple, not the MSG tuple on its own.

    def setUp(self):
        # Force this thread's message queue to exist so PostThreadMessage
        # can't fail with ERROR_INVALID_THREAD_ID, and start from empty.
        while win32gui.PeekMessage(0, 0, 0, win32con.PM_REMOVE)[0]:
            pass

    def test_peekmessage(self):
        win32api.PostThreadMessage(
            win32api.GetCurrentThreadId(), win32con.WM_USER, 1, 2
        )
        rc, msg = win32gui.PeekMessage(0, 0, 0, win32con.PM_REMOVE)
        self.assertEqual(rc, 1)
        self.assertEqual(msg[1:4], (win32con.WM_USER, 1, 2))

    def test_getmessage(self):
        win32api.PostThreadMessage(
            win32api.GetCurrentThreadId(), win32con.WM_USER, 3, 4
        )
        # Never block: only call GetMessage once something is queued.
        self.assertTrue(win32gui.PeekMessage(0, 0, 0, win32con.PM_NOREMOVE)[0])
        rc, msg = win32gui.GetMessage(0, 0, 0)
        self.assertEqual(rc, 1)
        self.assertEqual(msg[1:4], (win32con.WM_USER, 3, 4))


if __name__ == "__main__":
    unittest.main()
