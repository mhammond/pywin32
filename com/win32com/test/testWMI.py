import copy
import unittest

import win32com.test.util
from win32com.client import DispatchBaseClass, GetObject
from win32com.client.gencache import EnsureDispatch


class Simple(win32com.test.util.TestCase):
    def testit(self):
        cses = GetObject("WinMgMts:").InstancesOf("Win32_Process")
        vals = []
        for cs in cses:
            val = cs.Properties_("Caption").Value
            vals.append(val)
        self.assertFalse(len(vals) < 5, "We only found %d processes!" % len(vals))


class TestMakepy(win32com.test.util.TestCase):
    """WMI objects have properties that their type library doesn't declare"""

    def setUp(self):
        self.services = EnsureDispatch(GetObject("WinMgMts:"))
        (self.item,) = self.services.InstancesOf("Win32_OperatingSystem")
        # Make sure we aren't testing a dynamic object
        self.assertIsInstance(self.item, DispatchBaseClass)

    def tearDown(self):
        # The test runner checks that no COM interface outlives the test
        del self.item, self.services

    def testGetUndeclaredProperty(self):
        caption = self.item.Properties_("Caption").Value
        self.assertTrue(caption)
        self.assertEqual(self.item.Caption, caption)

    def testSetUndeclaredProperty(self):
        # Only changes our local copy, it would need `Put_` to be saved
        startup = self.services.Get("Win32_ProcessStartup").SpawnInstance_()
        self.assertIsInstance(startup, DispatchBaseClass)
        startup.Title = "pywin32"
        self.assertEqual(startup.Title, "pywin32")
        self.assertEqual(startup.Properties_("Title").Value, "pywin32")

    def testUnknownAttribute(self):
        self.assertFalse(hasattr(self.item, "NotAProperty"))
        with self.assertRaises(AttributeError):
            self.item.NotAProperty = 1

    def testDeclaredNamesStayCaseSensitive(self):
        self.assertTrue(hasattr(self.item, "Properties_"))
        self.assertFalse(hasattr(self.item, "properties_"))

    def testCopy(self):
        self.assertEqual(copy.copy(self.item), self.item)


if __name__ == "__main__":
    unittest.main()
